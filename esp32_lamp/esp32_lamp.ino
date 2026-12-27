// 미지아 램프 와이파이 컨트롤러 (ESP32 / C3 / S3). 클라우드 없이 핫스팟 안에서 직접 제어.
// 입력 3가지: BOOT 버튼(짧게 = 전체 켜기/끄기), 로터리 엔코더(선택), 웹 http://lamp.local/
// 엔코더: 돌리기 = 밝기, 누르고 돌리기 = 색온도, 짧게 누르기 = 켜기/끄기
#include <WiFi.h>
#include <NetworkUdp.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <mbedtls/md5.h>
#include <mbedtls/aes.h>
#include "miio_codec.h"
#include "secrets.h"

// ===== TUNE =====
#if CONFIG_IDF_TARGET_ESP32
const int PIN_BTN = 0;
#else
const int PIN_BTN = 9;           // C3 BOOT (S3 는 0)
#endif
const int PIN_A = -1, PIN_B = -1, PIN_SW = -1;   // 엔코더를 달면 핀 번호를 적는다
const int STEP_BRIGHT = 5, STEP_CT = 200;
// ================

void md5(const uint8_t *in, size_t n, uint8_t out[16]) { mbedtls_md5(in, n, out); }
void aesCbc(bool enc, const uint8_t key[16], const uint8_t iv[16], const uint8_t *in, uint8_t *out, size_t n) {
  mbedtls_aes_context c; mbedtls_aes_init(&c); uint8_t v[16]; memcpy(v, iv, 16);
  if (enc) mbedtls_aes_setkey_enc(&c, key, 128); else mbedtls_aes_setkey_dec(&c, key, 128);
  mbedtls_aes_crypt_cbc(&c, enc ? MBEDTLS_AES_ENCRYPT : MBEDTLS_AES_DECRYPT, n, v, in, out);
  mbedtls_aes_free(&c);
}

const int N = sizeof(LAMPS) / sizeof(LAMPS[0]);
struct Lamp { MiioKeys k; IPAddress ip; uint32_t stamp = 0, at = 0; bool found = false; } lamp[N];
struct { bool on = true; int bright = 50, ct = 4000; } st;
NetworkUDP udp; WebServer web(80);
int msgId = 1;

void putDid(uint64_t d, uint8_t o[8]) { for (int i = 0; i < 8; i++) o[i] = d >> (56 - 8 * i); }

// hello 를 뿌려 did 로 램프를 찾는다. IP 가 바뀌어도 된다.
void hello(uint32_t ms) {
  uint8_t h[32]; memset(h, 0xff, 32); h[0] = 0x21; h[1] = 0x31; h[2] = 0; h[3] = 32;
  udp.beginPacket(WiFi.broadcastIP(), 54321); udp.write(h, 32); udp.endPacket();
  for (uint32_t t = millis(); millis() - t < ms; delay(5)) {
    if (udp.parsePacket() <= 0) continue;
    uint8_t b[64]; if (udp.read(b, 64) != 32) continue;
    for (int i = 0; i < N; i++) {
      uint8_t d[8]; putDid(LAMPS[i].did, d);
      if (memcmp(b + 4, d, 8)) continue;
      lamp[i].ip = udp.remoteIP(); lamp[i].at = millis(); lamp[i].found = true;
      lamp[i].stamp = b[12] << 24 | b[13] << 16 | b[14] << 8 | b[15];
    }
  }
}

bool call(int i, const String &method, const String &params, std::string &res) {
  for (int tries = 0; tries < 3; tries++) {
    if (!lamp[i].found) { hello(500); if (!lamp[i].found) continue; }
    msgId = msgId % 9999 + 1;
    String js = "{\"id\":" + String(msgId) + ",\"method\":\"" + method + "\",\"params\":" + params + "}";
    uint8_t d[8]; putDid(LAMPS[i].did, d);
    std::string p = lamp[i].k.pack(d, lamp[i].stamp + (millis() - lamp[i].at) / 1000, js.c_str());
    udp.beginPacket(lamp[i].ip, 54321); udp.write((const uint8_t *)p.data(), p.size()); udp.endPacket();
    String want = "\"id\":" + String(msgId);
    for (uint32_t t = millis(); millis() - t < 700; delay(2)) {
      int n = udp.parsePacket(); if (n <= 0) continue;
      std::string r(n, '\0'); udp.read((uint8_t *)&r[0], n);
      if (udp.remoteIP() == lamp[i].ip && lamp[i].k.unpack(r, res) && res.find(want.c_str()) != std::string::npos)
        return res.find("\"error\"") == std::string::npos;
    }
    lamp[i].found = false;       // 응답이 없으면 다시 찾는다
  }
  return false;
}

String prop(int s, int p, const String &v) {
  return "[{\"did\":\"" + String(s) + "-" + String(p) + "\",\"siid\":" + String(s) + ",\"piid\":" + String(p) + (v.length() ? ",\"value\":" + v : String()) + "}]";
}
void setAll(int piid, const String &v) {
  std::string r;
  for (int i = 0; i < N; i++) {
    String x = piid == 3 ? String(constrain((int)v.toInt(), LAMPS[i].ctMin, LAMPS[i].ctMax)) : v;
    bool ok = call(i, "set_properties", prop(2, piid, x), r) && r.find("\"code\":0") != std::string::npos;
    Serial.printf("%s 2.%d=%s %s\n", LAMPS[i].name, piid, x.c_str(), ok ? "OK" : "실패");
  }
}
void power(bool on) { st.on = on; setAll(1, on ? "true" : "false"); }
void bright(int v) { st.bright = constrain(v, 1, 100); setAll(2, String(st.bright)); }
void ct(int v) { st.ct = constrain(v, 2600, 6500); setAll(3, String(st.ct)); }

long readProp(int piid, long def) {        // 첫 번째 램프의 현재 값
  std::string r; if (!call(0, "get_properties", prop(2, piid, ""), r)) return def;
  size_t p = r.find("\"value\":"); if (p == std::string::npos) return def;
  const char *c = r.c_str() + p + 8; while (*c == ' ') c++;
  return *c == 't' ? 1 : *c == 'f' ? 0 : atol(c);
}

volatile int turns = 0;
void IRAM_ATTR onEnc() { turns += digitalRead(PIN_B) ? 1 : -1; }

const char PAGE[] PROGMEM = R"HTML(<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>램프</title>
<style>body{font:18px sans-serif;max-width:420px;margin:32px auto;padding:0 16px}input{width:100%;margin:8px 0 24px}button{font-size:18px;padding:12px 24px}</style>
<button onclick="s('on',1)">켜기</button> <button onclick="s('on',0)">끄기</button>
<p>밝기<input type=range min=1 max=100 id=b onchange="s('b',value)"><p>색온도<input type=range min=2600 max=6500 step=100 id=c onchange="s('c',value)">
<script>s=(k,v)=>fetch('/set?'+k+'='+v,{method:'POST'});fetch('/state').then(r=>r.json()).then(j=>{b.value=j.b;c.value=j.c})</script>)HTML";

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BTN, INPUT_PULLUP);
  if (PIN_SW >= 0) pinMode(PIN_SW, INPUT_PULLUP);
  if (PIN_A >= 0) { pinMode(PIN_A, INPUT_PULLUP); pinMode(PIN_B, INPUT_PULLUP); attachInterrupt(digitalPinToInterrupt(PIN_A), onEnc, FALLING); }
  for (int i = 0; i < N; i++) lamp[i].k.begin(LAMPS[i].token);
  WiFi.mode(WIFI_STA); WiFi.setSleep(false); WiFi.setAutoReconnect(true); WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.println(WiFi.localIP());
  udp.begin(54322); MDNS.begin("lamp");
  hello(800); st.on = readProp(1, 1); st.bright = readProp(2, 50); st.ct = readProp(3, 4000);
  web.on("/", [] { web.send_P(200, "text/html; charset=utf-8", PAGE); });
  web.on("/state", [] { web.send(200, "application/json", "{\"on\":" + String(st.on) + ",\"b\":" + String(st.bright) + ",\"c\":" + String(st.ct) + "}"); });
  web.on("/set", HTTP_POST, [] {
    if (web.hasArg("on")) power(web.arg("on").toInt());
    if (web.hasArg("b")) bright(web.arg("b").toInt());
    if (web.hasArg("c")) ct(web.arg("c").toInt());
    web.send(204);
  });
  web.begin();
}

void loop() {
  web.handleClient();
  static bool was = false, turned = false;
  bool sw = PIN_SW >= 0 && !digitalRead(PIN_SW), now = sw || !digitalRead(PIN_BTN);
  noInterrupts(); int t = turns; turns = 0; interrupts();
  if (t) { if (sw) { turned = true; ct(st.ct + t * STEP_CT); } else bright(st.bright + t * STEP_BRIGHT); }
  if (was && !now) { if (!turned) power(!st.on); turned = false; }
  was = now;
  if (Serial.available()) {                 // 시리얼: on / off / b 50 / c 4000
    String s = Serial.readStringUntil('\n'); s.trim();
    if (s == "on") power(true); else if (s == "off") power(false);
    else if (s.startsWith("b ")) bright(s.substring(2).toInt()); else if (s.startsWith("c ")) ct(s.substring(2).toInt());
  }
  delay(20);
}
