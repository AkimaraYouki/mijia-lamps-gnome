"""모니터 하단 라이트 (직접 만든 ESP32-C3, HTTP). lampd 의 Worker 가 쓰는 Lamp 와 같은 모양으로 맞춘다.
GET /status → {"on","brightness" 0~1,"temperature" 0~1}, /set?brightness=0~100, /set?temp=0~100, /toggle"""
import http.client, json, re, subprocess
from pathlib import Path

try: MAC = (re.findall(r"^BOTTOM_MAC=(\S+)", (Path(__file__).resolve().parent / "local.conf").read_text(), re.M) or [""])[0].lower()
except FileNotFoundError: MAC = ""
FIXED_IP = "10.42.77.14"           # lamp_ap.sh 가 준다
CT_MIN, CT_MAX = 2700, 6500       # 라이트는 K 를 모르고 temp 0~100 % 만 안다
# 펌웨어에는 temp 100 = Warm 이지만 LED 두 줄이 반대로 납땜돼 실제로는 100 = 차가움이다. 다시 납땜하면 False
SWAPPED = True

class BottomLight:
    def __init__(self, ip=FIXED_IP): self.ip, self.did = ip, None
    def locate(self):
        out = subprocess.run(["ip", "-4", "neigh"], capture_output=True, text=True).stdout.splitlines()
        self.ip = next((ln.split()[0] for ln in out if MAC and MAC in ln.lower() and "FAILED" not in ln), FIXED_IP)
    def ask(self, path):
        c = http.client.HTTPConnection(self.ip, 80, timeout=2)
        try:
            c.request("GET", path); r = c.getresponse(); body = r.read()
        except http.client.HTTPException as e: raise OSError(repr(e)) from e
        finally: c.close()
        if r.status != 200: raise RuntimeError(f"HTTP {r.status}")
        return body
    def status(self):
        d = json.loads(self.ask("/status"))
        try: return {(2, 1): bool(d["on"]), (2, 2): round(d["brightness"] * 100), (2, 3): round(CT_MIN + (d["temperature"] if SWAPPED else 1 - d["temperature"]) * (CT_MAX - CT_MIN))}
        except (KeyError, TypeError) as e: raise ValueError(d) from e
    def get(self, *props): s = self.status(); return [s[p] for p in props]
    def set(self, s, p, v):
        if (s, p) == (2, 1):                       # 켜기/끄기 명령이 따로 없어 상태를 보고 다를 때만 토글한다
            if self.status()[(2, 1)] != v: self.ask("/toggle")
        elif (s, p) == (2, 2):                     # 꺼진 라이트는 밝기를 받으면 켜진다. 노브로 껐을 때 되살리지 않는다
            if self.status()[(2, 1)]: self.ask(f"/set?brightness={max(2, v)}")     # 1 % 는 감마 보정에서 0 이 된다
        else:
            cold = round((v - CT_MIN) / (CT_MAX - CT_MIN) * 100)
            self.ask(f"/set?temp={cold if SWAPPED else 100 - cold}")
