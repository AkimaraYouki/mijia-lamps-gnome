#!/usr/bin/env python3
"""미지아 램프 로컬 제어 (miIO UDP 54321 + MIoT). 클라우드를 거치지 않는다.
  lamp.py find | list | info | status | on | off | toggle | bright N | ct K | mode N | raw METHOD JSON   [-d 이름/IP/모델/all]"""
import argparse, hashlib, json, random, socket, struct, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

HERE = Path(__file__).resolve().parent
HELLO = bytes.fromhex("21310020" + "ff" * 28)
md5 = lambda b: hashlib.md5(b).digest()

class Lamp:
    def __init__(self, ip, token, model="", name="", **_):
        self.ip, self.token, self.model, self.name = ip, bytes.fromhex(token), model, name
        self.key = md5(self.token); self.iv = md5(self.key + self.token)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.sock.settimeout(1.0)
        self.id = random.randrange(1, 9000); self.did = None

    def hello(self):
        for _ in range(4):
            self.sock.sendto(HELLO, (self.ip, 54321))
            try: d, a = self.sock.recvfrom(4096)
            except socket.timeout: continue
            if a[0] == self.ip and len(d) == 32:
                self.did = d[4:12]; self.off = struct.unpack(">I", d[12:16])[0] - time.monotonic(); return
        raise TimeoutError(f"{self.ip} 응답 없음")

    def call(self, method, params):
        for _ in range(4):
            if self.did is None: self.hello()
            self.id = self.id % 9999 + 1
            body = AES.new(self.key, AES.MODE_CBC, self.iv).encrypt(
                pad(json.dumps({"id": self.id, "method": method, "params": params}, separators=(",", ":")).encode() + b"\0", 16))
            head = struct.pack(">HH", 0x2131, 32 + len(body)) + self.did + struct.pack(">I", int(time.monotonic() + self.off))
            self.sock.sendto(head + md5(head + self.token + body) + body, (self.ip, 54321))
            try:
                while True:
                    d, a = self.sock.recvfrom(4096)
                    if a[0] != self.ip or len(d) <= 32: continue
                    if md5(d[:16] + self.token + d[32:]) != d[16:32]: raise ValueError("체크섬 불일치 (토큰이 틀림)")
                    r = json.loads(unpad(AES.new(self.key, AES.MODE_CBC, self.iv).decrypt(d[32:]), 16).rstrip(b"\0"))
                    if r.get("id") != self.id: continue
                    if "error" in r: raise RuntimeError(r["error"])
                    return r["result"]
            except socket.timeout: self.did = None
        raise TimeoutError(f"{self.ip} 명령 응답 없음")

    def get(self, *pairs):
        r = self.call("get_properties", [{"did": f"{s}-{p}", "siid": s, "piid": p} for s, p in pairs])
        return [x.get("value") if x.get("code") == 0 else f"오류{x.get('code')}" for x in r]
    def set(self, s, p, v):
        r = self.call("set_properties", [{"did": f"{s}-{p}", "siid": s, "piid": p, "value": v}])
        if r[0].get("code") != 0: raise RuntimeError(r)
        return r[0]["code"]

def positions():
    """devices.json 의 램프를 자리로 나눈다. 가운데 = 모니터 조명(lamp22), 왼쪽·오른쪽 = 앱에서 left / right 로 이름 지은 램프"""
    try: ds = [d for d in json.loads((HERE / "devices.json").read_text()) if (d["model"] or "").startswith("yeelink.light.")]
    except FileNotFoundError: return {}
    pick = {"left": lambda d: d["name"].lower() == "left", "center": lambda d: d["model"].endswith("lamp22"), "right": lambda d: d["name"].lower() == "right"}
    return {p: d for p, ok in pick.items() for d in [next((d for d in ds if ok(d)), None)] if d}

# lamp_ap.sh 가 주는 고정 IP. 브로드캐스트는 동글이 자주 놓쳐서 직접도 물어본다
IPS = {"left": "10.42.77.11", "center": "10.42.77.12", "right": "10.42.77.13"}
FIXED = {str(d["did"]): IPS[p] for p, d in positions().items()}

def neighbors():
    out = subprocess.run(["ip", "-4", "neigh"], capture_output=True, text=True).stdout.splitlines()
    return [ln.split()[0] for ln in out if " dev wl" in ln and "FAILED" not in ln][:40]

def discover(wait=1.5):
    """핫스팟을 껐다 켜면 IP 대역이 바뀌므로 did 로 현재 IP 를 찾는다. {did: ip}"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    dsts = [ln.split(" brd ")[1].split()[0] for ln in subprocess.run(["ip", "-4", "-o", "a"], capture_output=True, text=True).stdout.splitlines() if " brd " in ln and " wl" in ln and int(ln.split(" inet ")[1].split()[0].split("/")[1]) >= 22]   # 학교망(/18) 같은 큰 망에는 뿌리지 않는다
    found, end, nxt = {}, time.monotonic() + wait, 0
    while time.monotonic() < end:
        if time.monotonic() >= nxt:
            for b in {*dsts, *FIXED.values(), *neighbors()} if dsts else ():
                try: s.sendto(HELLO, (b, 54321))
                except OSError: pass
            nxt = time.monotonic() + 0.5
        s.settimeout(0.1)
        try: d, a = s.recvfrom(1024)
        except socket.timeout: continue
        if len(d) == 32 and d[:2] == b"\x21\x31": found[str(int.from_bytes(d[4:12], "big"))] = a[0]
        if FIXED and FIXED.keys() <= found.keys(): break
    return found

def load(sel="all"):
    out = []
    if not (HERE / "devices.json").exists(): sys.exit("devices.json 이 없습니다. 먼저 get_tokens.py 를 실행하세요")
    now = discover()
    for d in json.loads((HERE / "devices.json").read_text()):
        if not (d["model"] or "").startswith("yeelink.light."): continue
        d["localip"] = now.get(str(d["did"]), d["localip"])
        if sel == "all" or sel in (d["localip"], str(d["did"])) or sel in d["model"] or sel in d["name"]:
            out.append(Lamp(d["localip"], d["token"], d["model"], d["name"]))
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd"); ap.add_argument("arg", nargs="*"); ap.add_argument("-d", default="all")
    a = ap.parse_args()
    if a.cmd == "find":
        for k, v in discover(3).items(): print("did", k, "ip", v)
        sys.exit()
    def run(l):
        try:
            c = a.cmd
            if c == "list": return l.model
            if c == "info": 
                r = l.call("miIO.info", []); return {k: r.get(k) for k in ("model", "fw_ver", "mcu_fw_ver", "hw_ver")}
            if c == "status": return dict(zip(("on", "bright", "ct"), l.get((2, 1), (2, 2), (2, 3))))
            if c in ("on", "off"): return l.set(2, 1, c == "on")
            if c == "toggle": return l.set(2, 1, not l.get((2, 1))[0])
            if c == "bright": return l.set(2, 2, int(a.arg[0]))
            if c == "ct": return l.set(2, 3, int(a.arg[0]))
            if c == "mode": return l.set(2, 5, int(a.arg[0]))
            if c == "raw": return l.call(a.arg[0], json.loads(a.arg[1]))
            sys.exit(__doc__)
        except (OSError, RuntimeError, ValueError) as e: return f"실패: {e!r}"
    ls = load(a.d)
    if not ls: sys.exit("해당 램프 없음")
    with ThreadPoolExecutor(len(ls)) as ex:
        for l, r in zip(ls, ex.map(run, ls)): print(f"{l.name} ({l.ip}): {r}")
