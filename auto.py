"""예약, 저녁 색온도, 끄기 타이머. lampd 안에서 스레드 하나로 돈다.
시각 판단은 모두 tick(now) 하나로 모아 시험에서 시간을 마음대로 돌릴 수 있게 했다."""
import json, math, re, threading, time
from datetime import datetime, timedelta
from pathlib import Path

# ===== TUNE =====
WARM_TO, WARM_END, WARM_HOLD = 2700, (22, 30), 4   # 해 질 때부터 22:30 까지 2700 K 로, 새벽 4시에 원래 색으로
LATE = 300                      # 예약 시각에 컴퓨터가 자고 있었다면 5분까지는 늦게라도 실행
FADE, FADE_FLOOR = 300, 10      # 타이머 마지막 5분 동안 10 % 까지 서서히 어둡게 (30분 이하면 시간의 1/6)
VERIFY = (8, 20, 45)            # 예약 뒤 이 시각(초)마다 확인하고 안 됐으면 다시 보낸다
TICK = 20
# ================

def coords():
    """시간대 대표 도시의 위도·경도 (tzdata). 예: Asia/Seoul"""
    try:
        tz = Path("/etc/timezone").read_text().strip()
        for ln in Path("/usr/share/zoneinfo/zone.tab").read_text().splitlines():
            f = ln.split("\t")
            if len(f) > 2 and f[2] == tz:
                a = re.fullmatch(r"([+-]\d+)([+-]\d+)", f[1])
                def deg(s): v = s[1:]; n = len(v); k = 3 if n in (5, 7) else 2; d = int(v[:k]) + int(v[k:k+2]) / 60 + (int(v[k+2:]) / 3600 if n > k + 2 else 0); return -d if s[0] == "-" else d
                return deg(a[1]), deg(a[2])
    except OSError: pass
    return 37.55, 126.97

def sunset(day, lat, lon):
    n = day.timetuple().tm_yday; b = 2 * math.pi * (n - 81) / 364
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    dec = math.radians(23.45) * math.sin(2 * math.pi * (284 + n) / 365); la = math.radians(lat)
    c = (math.sin(math.radians(-0.833)) - math.sin(la) * math.sin(dec)) / (math.cos(la) * math.cos(dec))
    h = math.degrees(math.acos(max(-1, min(1, c)))) / 15
    midnight = datetime(day.year, day.month, day.day)
    tz = midnight.astimezone().utcoffset().total_seconds() / 3600
    return midnight + timedelta(hours=min(20.5, max(16, 12 - eot / 60 - lon / 15 + tz + h)))

def clean_schedule(s):
    """팝업에서 온 예약을 검사해 정돈한다. 잘못되면 ValueError"""
    m = re.fullmatch(r"([01]?\d|2[0-3]):?([0-5]\d)", str(s["time"]).strip())
    if not m: raise ValueError("시각은 09:00 처럼")
    act = s["action"]
    if act not in ("on", "off") and not (isinstance(act, str) and act.startswith("preset:")): raise ValueError("동작")
    return {"time": f"{int(m[1]):02d}:{m[2]}", "days": sorted({int(d) for d in s["days"] if 0 <= int(d) <= 6}), "action": act, "on": bool(s.get("on", True))}

class Auto(threading.Thread):
    def __init__(self, workers, conf_dir, changed):
        super().__init__(daemon=True)
        self.w, self.dir, self.changed = workers, Path(conf_dir), changed
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.set = {"lock_off": True, "warm": False, "schedules": []}
        self.st = {"last": {}, "dim": {}, "warm": None}      # 재시작해도 이어지게 저장
        self.timer, self.checks, self.lat, self.lon = None, [], *coords()
        for name, d in (("settings.json", self.set), ("state.json", self.st)):
            try: d.update({k: v for k, v in json.loads((self.dir / name).read_text()).items() if k in d and (d[k] is None or type(v) is type(d[k]))})
            except FileNotFoundError: pass
            except (ValueError, AttributeError) as e: print(name, "무시:", repr(e), flush=True)
        self.was_off = set(self.st["dim"])        # 타이머로 꺼진 것을 확인한 램프. 확인 전에 밝기를 되돌리면 램프가 무시한다
    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        for name, d in (("settings.json", self.set), ("state.json", self.st)):
            t = self.dir / (name + ".tmp"); t.write_text(json.dumps(d, ensure_ascii=False, indent=1)); t.replace(self.dir / name)
    def public(self):
        return {"settings": self.set, "timer": self.timer and self.timer["end"], "sunset": sunset(datetime.now(), self.lat, self.lon).strftime("%H:%M"),
                "warm_paused": bool(self.st["warm"] and self.st["warm"]["paused"])}

    # ---- 팝업에서 오는 명령
    def configure(self, m):
        now = datetime.now()
        with self.lock:
            for k in ("lock_off", "warm"):
                if k in m.get("settings", {}): self.set[k] = bool(m["settings"][k])
            if "warm" in m.get("settings", {}):
                if self.set["warm"]: self.st["warm"] = None       # 다시 켜면 오늘 멈춤도 풀린다
                else: self.warm_restore()
            if "timer" in m: self.start_timer(int(m["timer"]), time.time())
            if "schedule_add" in m:
                s = clean_schedule(m["schedule_add"]); s["id"] = str(time.time_ns()); self.set["schedules"].append(s)
                self.set["schedules"].sort(key=lambda x: x["time"]); self.skip_past(s, now)
            if "schedule_del" in m: self.set["schedules"] = [s for s in self.set["schedules"] if s["id"] != m["schedule_del"]]; self.st["last"].pop(m["schedule_del"], None)
            if "schedule_on" in m:
                for s in self.set["schedules"]:
                    if s["id"] == m["schedule_on"][0]: s["on"] = bool(m["schedule_on"][1]); self.skip_past(s, now)
            self.save()
        self.changed(); self.wake.set()
    def skip_past(self, s, now):                    # 방금 만든 09:00 예약이 09:01 에 바로 실행되지 않게
        if s["time"] <= now.strftime("%H:%M"): self.st["last"][s["id"]] = now.strftime("%F")
    def manual(self, ids, new):
        """사용자가 직접 바꿨다. 자동 기능이 덮어쓰지 않게 물러난다"""
        with self.lock:
            self.checks = []
            if self.timer and self.timer["sent"] and ({"on", "bright"} & new.keys()): self.cancel_timer()
            if "bright" in new:
                for p in ids: self.st["dim"].pop(p, None)
            w = self.st["warm"]
            if "ct" in new and w and not w["paused"]: w["paused"] = True; w["base"] = {}; self.save()

    # ---- 끄기 타이머
    def start_timer(self, minutes, now):
        self.cancel_timer()
        if minutes > 0:
            sec = min(minutes, 720) * 60; self.timer = {"end": now + sec, "fade": min(FADE, sec / 6), "base": None, "sent": False}
    def cancel_timer(self):
        t, self.timer = self.timer, None
        if t and t["sent"]:
            for p, b in t["base"].items():
                self.st["dim"].pop(p, None)
                if self.w[p].state["on"]: self.w[p].post({"bright": b})
    def tick_timer(self, now):
        t = self.timer
        if not t: return
        left = t["end"] - now
        if left <= 0:
            self.timer = None
            for w in self.w.values():
                if w.state["on"]: w.post({"on": False})
            self.checks = [(now + v, {p: {"on": False} for p in self.w}) for v in VERIFY]; self.save(); self.changed(); return
        if left > t["fade"]: return
        if t["base"] is None: t["base"] = {p: w.state["bright"] for p, w in self.w.items() if w.state["on"]}
        for p, b in t["base"].items():
            goal = round(min(b, FADE_FLOOR) + (b - min(b, FADE_FLOOR)) * left / t["fade"])
            if self.w[p].state["on"] and goal < self.w[p].state["bright"]:
                if p not in self.st["dim"]: self.st["dim"][p] = b; self.was_off.discard(p); self.save()
                self.w[p].post({"bright": goal}); t["sent"] = True
    def tick_dim(self):                             # 타이머로 어두워진 채 꺼진 램프가 다시 켜지면 원래 밝기로
        if self.timer and self.timer["sent"]: return
        for p, b in list(self.st["dim"].items()):
            if p not in self.w or not self.w[p].state["online"]: continue
            if not self.w[p].state["on"]: self.was_off.add(p)
            elif p in self.was_off:
                self.w[p].post({"bright": b}); del self.st["dim"][p]; self.save()

    def undim(self, p):
        b = self.st["dim"].pop(p, None)
        if b is not None: self.save()
        return b

    # ---- 저녁 색온도
    def warm_window(self, now):
        day = now - timedelta(hours=WARM_HOLD); s = sunset(day, self.lat, self.lon)
        end = s.replace(hour=WARM_END[0], minute=WARM_END[1]); stop = datetime(day.year, day.month, day.day, WARM_HOLD) + timedelta(days=1)
        return day.strftime("%F"), s, end, stop
    def warm_restore(self):
        w = self.st["warm"]; before = json.dumps(w)
        for p, c in list((w or {}).get("base", {}).items()):
            if p not in self.w: del w["base"][p]
            elif self.w[p].state["online"] and self.w[p].state["on"]: self.w[p].post({"ct": c}); del w["base"][p]
        if not (w or {}).get("base"): self.st["warm"] = None
        if json.dumps(self.st["warm"]) != before: self.save()
    def tick_warm(self, now):
        day, s, end, stop = self.warm_window(now); w = self.st["warm"]
        if not self.set["warm"] or not s <= now < stop or (w and w["day"] != day):
            if w: self.warm_restore()       # 꺼져 있는 램프는 다음에 켜질 때 되돌린다
            return
        if not w: w = self.st["warm"] = {"day": day, "paused": False, "base": {}, "sent": {}}; self.save(); self.changed()
        if w["paused"]: return
        k = min(1, (now - s) / (end - s))
        for p, l in self.w.items():
            if not (l.state["online"] and l.state["on"]) or l.pending: continue
            cur = l.state["ct"]
            if p in w["sent"] and abs(cur - w["sent"][p]) > 60:       # 노브나 앱으로 바꿨다
                w.update(paused=True, base={}); self.save(); self.changed(); return
            base = w["base"].setdefault(p, cur); goal = max(l.lo, round(base + (min(base, WARM_TO) - base) * k))
            if cur - goal >= 25 or (k >= 1 and cur > goal and w["sent"].get(p) != goal): l.post({"ct": goal}); w["sent"][p] = goal; self.save()

    # ---- 예약
    def goals(self, action):
        if action in ("on", "off"): return {p: {"on": action == "on"} for p in self.w}
        name = action.split(":", 1)[1]
        try: pr = next(p for p in json.loads((self.dir / "presets.json").read_text()) if p["name"] == name)
        except (OSError, ValueError, StopIteration): print("예약: 프리셋 없음", name, flush=True); return {}
        out = {p: pr["lamps"][p] if "lamps" in pr else {"on": True, **pr["all"]} for p in self.w if "lamps" not in pr or p in pr["lamps"]}
        return {p: g if g["on"] else {"on": False} for p, g in out.items()}
    def tick_schedules(self, now):
        for s in self.set["schedules"]:
            t = now.replace(hour=int(s["time"][:2]), minute=int(s["time"][3:]), second=0, microsecond=0); today = now.strftime("%F")
            if not s["on"] or (s["days"] and now.weekday() not in s["days"]) or not 0 <= (now - t).total_seconds() < LATE or self.st["last"].get(s["id"]) == today: continue
            self.st["last"][s["id"]] = today
            if not s["days"]: s["on"] = False           # 요일이 없으면 한 번만
            goals = self.goals(s["action"]); print("예약 실행", s["time"], s["action"], flush=True)
            if goals: self.manual(goals, {k: 1 for g in goals.values() for k in g})
            for p, g in goals.items(): self.w[p].command(g)
            self.checks = [(now.timestamp() + v, goals) for v in VERIFY]; self.save(); self.changed()
    def tick_checks(self, now):
        due = [c for c in self.checks if c[0] <= now]; self.checks = [c for c in self.checks if c[0] > now]
        if not due: return
        for p, g in due[-1][1].items():
            st = self.w[p].state
            if not st["online"] or st["on"] != g["on"] or (g["on"] and "bright" in g and abs(st["bright"] - g["bright"]) > 2): self.w[p].command(g)

    def tick(self, now):
        with self.lock:
            self.tick_schedules(now); self.tick_checks(now.timestamp()); self.tick_timer(now.timestamp()); self.tick_dim(); self.tick_warm(now)
    def nap(self):
        n = time.time(); near = [c[0] - n for c in self.checks]
        if self.timer: near.append(self.timer["end"] - n); near.append(max(self.timer["end"] - self.timer["fade"] - n, 5))
        return max(0.2, min([TICK, *near]))
    def run(self):
        while True:
            try: self.tick(datetime.now())
            except Exception as e: print("자동 기능 오류:", repr(e), flush=True)
            self.wake.wait(self.nap()); self.wake.clear()
