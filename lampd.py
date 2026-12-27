#!/usr/bin/env python3
"""램프 데몬. 팝업(나중엔 리모컨도)과 유닉스 소켓으로 JSON 한 줄씩 주고받는다.
받기: {"target":"all|left|center|right|bottom","set":{"on":true,"bright":50,"ct":4000}}  /  {"watch":true}
      {"settings":{"lock_off":true,"warm":true}} / {"timer":30} (분, 0 = 취소)
      {"schedule_add":{"time":"09:00","days":[0,1],"action":"on|off|preset:이름"}} / {"schedule_del":id} / {"schedule_on":[id,true]}
보내기: {"lamps":{"left":{"online":true,"on":true,"bright":50,"ct":4000}, ...}, "settings":{...}, "timer":끝나는 시각, ...}"""
import json, os, re, shlex, socketserver, subprocess, sys, threading, time
from pathlib import Path
from lamp import Lamp, discover, positions
from auto import Auto
from bottom import BottomLight, CT_MIN, CT_MAX, MAC

SOCK = Path(os.environ.get("LAMPD_SOCK") or Path(os.environ["XDG_RUNTIME_DIR"]) / "mijia-lamps.sock")
PROP = {"on": (2, 1), "bright": (2, 2), "ct": (2, 3)}
RANGE = {"yeelink.light.lamp28": (2600, 5100), "yeelink.light.lamp22": (2700, 6500)}
POLL_OPEN, POLL_DIM, POLL_IDLE = 2.5, 10, 60          # 팝업이 닫혀 있으면 1분에 한 번만 확인
RETRY_MAX = 60                            # 램프가 없을 때 재시도 간격은 3초에서 1분까지 늘어난다

CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mijia-lamps"
workers, auto = {}, None

clients, clock = {}, threading.Lock()      # {핸들러: 팝업이 열려 있는가}

class Worker(threading.Thread):
    """램프마다 스레드 하나. 슬라이더를 빨리 움직이면 마지막 값만 보낸다."""
    def __init__(self, pos, lamp, did, ct_range):
        super().__init__(daemon=True)
        self.pos, self.lamp, self.did = pos, lamp, did
        self.lo, self.hi = ct_range
        self.state = {"online": False, "on": False, "bright": 0, "ct": 0}
        self.pending, self.cv, self.wake = {}, threading.Condition(), False
    def post(self, new):
        with self.cv: self.pending.update(new); self.wake = True; self.cv.notify()
    def command(self, new):
        """범위를 맞춰 보낸다. 꺼진 램프는 밝기·색온도 명령을 받고도 무시하므로 켜는 명령이 있을 때만 보낸다"""
        if not new.get("on", self.state["on"]): new = {k: v for k, v in new.items() if k == "on"}
        if "ct" in new: new = {**new, "ct": max(self.lo, min(self.hi, new["ct"]))}
        if new.get("on") and "bright" not in new and self.pos in auto.st["dim"]: new = {**new, "bright": auto.undim(self.pos)}
        if new: self.post(new)
    def update(self, **kw):
        new = {**self.state, **kw}
        if new != self.state: self.state = new; broadcast()
    def run(self):
        nxt, retry = 0, 3
        while True:
            with self.cv:
                if not self.wake: self.cv.wait(max(0, nxt - time.monotonic()))
                if self.wake: nxt = 0; self.wake = False      # 명령이 왔거나 팝업이 열렸다
                todo, self.pending = self.pending, {}
            try:
                for k in ("on", "bright", "ct"):
                    if k in todo and (k == "on" or self.state["on"]): self.lamp.set(*PROP[k], todo[k]); self.update(online=True, **{k: todo[k]})
                retry = 3
                if todo: nxt = time.monotonic() + 1
                elif time.monotonic() >= nxt:
                    on, b, c = self.lamp.get(*PROP.values())
                    if not (type(on) is bool and type(b) is int and type(c) is int): raise ValueError((on, b, c))
                    if not self.pending: self.update(online=True, on=on, bright=b, ct=c)
                    nxt = time.monotonic() + (POLL_OPEN if any(clients.values()) else POLL_DIM if self.pos in auto.st["dim"] else POLL_IDLE)
            except (OSError, RuntimeError, ValueError) as e:
                print(self.pos, "실패:", repr(e), flush=True)
                self.update(online=False); self.lamp.did = None
                try:
                    if self.did: self.lamp.ip = discover().get(self.did, self.lamp.ip)
                    else: self.lamp.locate()
                except OSError: pass
                nxt = time.monotonic() + (3 if any(clients.values()) else retry); retry = min(retry * 2, RETRY_MAX)

def snapshot(): return (json.dumps({"lamps": {w.pos: w.state for w in workers.values()}, **auto.public()}, ensure_ascii=False) + "\n").encode()
def broadcast():
    with clock:
        for c in list(clients):
            try: c.wfile.write(snapshot())
            except OSError: clients.pop(c, None)

class LockWatch(threading.Thread):
    """logind 의 LockedHint 신호를 기다린다. 신호가 올 때만 깨어나므로 평소 부담이 없다."""
    CMD = shlex.split(os.environ.get("LAMPD_LOCK_CMD") or "/usr/bin/gdbus monitor --system --dest org.freedesktop.login1")
    def __init__(self): super().__init__(daemon=True); self.locked, self.saved = False, []
    def fresh(self):                         # 닫혀 있던 동안의 변화를 반영하려고 한 번 새로 읽는다
        for w in workers.values(): w.post({})
        time.sleep(0.8)
    def change(self, locked):
        if locked == self.locked: return
        self.locked = locked
        if locked:
            self.saved = []
            if not auto.set["lock_off"]: return
            self.fresh()
            self.saved = [w for w in workers.values() if w.state["online"] and w.state["on"]]
            for w in self.saved: w.post({"on": False})
        else:
            for w in self.saved: w.command({"on": True})
            self.saved = []
        print("화면", "잠금" if locked else "풀림", flush=True)
    def run(self):
        while True:
            try:
                p = subprocess.Popen(self.CMD, stdout=subprocess.PIPE, text=True)
                for line in p.stdout:
                    m = re.search(r"'LockedHint': <(true|false)>", line)
                    if m: self.change(m[1] == "true")
            except OSError as e: print("잠금 감시 실패:", repr(e), flush=True)
            time.sleep(30)

def handle(m):
    t, s = m["target"], m["set"]
    new = {}
    if "on" in s: new["on"] = bool(s["on"])
    if "bright" in s: new["bright"] = max(1, min(100, int(s["bright"])))
    if "ct" in s: new["ct"] = int(s["ct"])
    ids = list(workers) if t == "all" else [t]
    if not new or t != "all" and t not in workers: raise ValueError(m)
    auto.manual(ids, new)
    for p in ids: workers[p].command(new)

class H(socketserver.StreamRequestHandler):
    timeout = None
    def handle(self):
        with clock: clients[self] = False; self.wfile.write(snapshot())
        try:
            for line in self.rfile:
                try:
                    m = json.loads(line)
                    if "watch" in m:
                        clients[self] = bool(m["watch"])
                        if m["watch"]:
                            for w in workers.values(): w.post({})
                    elif "target" not in m: auto.configure(m)
                    else: handle(m)
                except (ValueError, KeyError, TypeError) as e: print("잘못된 명령:", repr(e), flush=True)
        except OSError: pass
        finally:
            with clock: clients.pop(self, None)
class Server(socketserver.ThreadingUnixStreamServer): daemon_threads = True

if __name__ == "__main__":
    now = discover()                           # devices.json 의 IP 는 등록 때 것이라 먼저 지금 주소를 찾는다
    for pos, d in positions().items():
        workers[pos] = Worker(pos, Lamp(now.get(str(d["did"]), d["localip"]), d["token"], d["model"], d["name"]), str(d["did"]), RANGE[d["model"]])
    if not workers: sys.exit("devices.json 에 left / right / lamp22 램프가 없음 (README 의 설치 순서 참고)")
    if MAC: workers["bottom"] = Worker("bottom", BottomLight(), None, (CT_MIN, CT_MAX))
    SOCK.unlink(missing_ok=True); os.umask(0o077)
    srv = Server(str(SOCK), H)
    auto = Auto(workers, CONF, broadcast)
    for w in workers.values(): w.start()
    LockWatch().start(); auto.start()
    print("준비됨", SOCK, list(workers), flush=True); srv.serve_forever(poll_interval=3600)
