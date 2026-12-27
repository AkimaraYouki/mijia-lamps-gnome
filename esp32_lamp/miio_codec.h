// miIO 패킷 만들기/풀기. md5(), aesCbc() 는 플랫폼이 제공한다 (ESP32: mbedtls, PC 시험: OpenSSL).
#pragma once
#include <stdint.h>
#include <string.h>
#include <string>
void md5(const uint8_t *in, size_t n, uint8_t out[16]);
void aesCbc(bool enc, const uint8_t key[16], const uint8_t iv[16], const uint8_t *in, uint8_t *out, size_t n);

struct MiioKeys {
  uint8_t token[16], key[16], iv[16];
  void begin(const char *hex) {
    auto h = [](char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; };
    for (int i = 0; i < 16; i++) token[i] = h(hex[2 * i]) << 4 | h(hex[2 * i + 1]);
    md5(token, 16, key);
    uint8_t t[32]; memcpy(t, key, 16); memcpy(t + 16, token, 16); md5(t, 32, iv);
  }
  std::string sum(const std::string &p) const {   // 헤더 16 + 토큰 + 본문
    std::string s = p.substr(0, 16) + std::string((const char *)token, 16) + p.substr(32);
    uint8_t o[16]; md5((const uint8_t *)s.data(), s.size(), o); return std::string((char *)o, 16);
  }
  std::string pack(const uint8_t did[8], uint32_t stamp, std::string js) const {
    js.push_back('\0');
    size_t n = 16 - js.size() % 16; js.append(n, (char)n);
    std::string p(32 + js.size(), '\0'); uint16_t L = p.size();
    p[0] = 0x21; p[1] = 0x31; p[2] = L >> 8; p[3] = L & 255;
    memcpy(&p[4], did, 8);
    for (int i = 0; i < 4; i++) p[12 + i] = stamp >> (24 - 8 * i);
    aesCbc(true, key, iv, (const uint8_t *)js.data(), (uint8_t *)&p[32], js.size());
    p.replace(16, 16, sum(p)); return p;
  }
  bool unpack(const std::string &p, std::string &js) const {
    if (p.size() <= 32 || p.size() % 16 || sum(p) != p.substr(16, 16)) return false;
    js.assign(p.size() - 32, '\0');
    aesCbc(false, key, iv, (const uint8_t *)p.data() + 32, (uint8_t *)&js[0], js.size());
    uint8_t n = js.back(); if (n < 1 || n > 16) return false;
    js.resize(js.size() - n); while (!js.empty() && !js.back()) js.pop_back();
    return true;
  }
};
