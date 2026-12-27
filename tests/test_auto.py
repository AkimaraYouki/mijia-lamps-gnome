"""예약·저녁 색온도·타이머를 가짜 램프와 가짜 시계로 시험. 실제 조명은 안 바뀐다."""
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json, os, tempfile
from datetime import datetime, timedelta
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
import auto, lampd
D = Path(os.environ["XDG_CONFIG_HOME"]) / "mijia-lamps"
class W:                                        # 실제 Worker.command 를 그대로 쓰고 전송만 즉시 반영
    command = lampd.Worker.command
    def __init__(s, pos, lo, hi): s.pos, s.lo, s.hi, s.pending, s.dead, s.q = pos, lo, hi, {}, False, []; s.state = {"online": True, "on": True, "bright": 80, "ct": 5000}
    def post(s, n):
        if not s.dead: s.q.append(n)            # 실제처럼 명령은 나중에 반영된다
    def flush(s):
        for n in s.q:
            if "on" in n: s.state["on"] = n["on"]
            if s.state["on"]: s.state.update({k: v for k, v in n.items() if k != "on"})
        s.q = []
def flush():
    for x in w.values(): x.flush()
def new(keep=False):
    global A, w
    if not keep:
        for f in D.glob("*.json"): f.unlink()
        D.mkdir(exist_ok=True); (D / "presets.json").write_text(json.dumps([{"name": "컴퓨터", "all": {"bright": 60, "ct": 4500}}, {"name": "공부", "lamps": {"left": {"on": False, "bright": 1, "ct": 3000}, "center": {"on": True, "bright": 90, "ct": 6500}}}]))
        w = {"left": W("left", 2600, 5100), "center": W("center", 2700, 6500), "right": W("right", 2600, 5100)}
    A = lampd.auto = auto.Auto(w, D, lambda: None); lampd.workers = w
def go(a, b, step=20):
    flush()
    while a < b: A.tick(a); flush(); a += timedelta(seconds=step)
def T(s): return datetime.strptime("2026-" + s, "%Y-%m-%d %H:%M")
def user(t, **k): flush(); lampd.handle({"target": t, "set": k}); flush()
S = lambda k: (flush(), [w[p].state[k] for p in w])[1]
def sched(**k): s = auto.clean_schedule(k); s["id"] = str(len(A.set["schedules"])); A.set["schedules"].append(s); return s
def ok(c, name): print(("통과 " if c else "실패 ") + name, "" if c else (w["left"].state, w["center"].state, A.st, A.timer)); bad.append(name) if not c else None
bad = []

new(); print("해 지는 시각:", *[(d, auto.sunset(T(d + " 00:00"), 37.55, 126.97).strftime("%H:%M")) for d in ("06-21", "09-23", "12-27")])
sched(time="9:00", days=[0, 1, 2, 3, 4], action="preset:컴퓨터"); sched(time="01:00", days=[], action="off")
go(T("12-25 08:50"), T("12-25 09:02")); ok(S("bright") == [60] * 3 and S("ct") == [4500] * 3, "금요일 예약 실행")
user("all", bright=30); go(T("12-25 09:02"), T("12-25 09:10")); ok(S("bright") == [30] * 3, "직접 바꾼 값을 다시 덮지 않음")
go(T("12-26 00:55"), T("12-26 01:05")); ok(S("on") == [False] * 3 and not A.set["schedules"][1]["on"], "한 번만 예약은 실행 뒤 꺼짐")
go(T("12-26 08:55"), T("12-26 09:10")); go(T("12-27 08:55"), T("12-27 09:10")); ok(S("on") == [False] * 3, "주말은 쉼")
go(T("12-28 09:03"), T("12-28 09:04")); ok(S("on") == [True] * 3, "3분 늦게 깨어나도 실행")
user("all", on=False); go(T("12-29 09:06"), T("12-29 09:20")); ok(S("on") == [False] * 3, "6분 늦으면 건너뜀")
new(); s = sched(time="09:00", days=[], action="on"); user("all", on=False); w["right"].dead = True; go(T("12-28 09:00"), T("12-28 09:00") + timedelta(seconds=15)); w["right"].dead = False
go(T("12-28 09:00") + timedelta(seconds=15), T("12-28 09:01")); ok(S("on") == [True] * 3, "명령을 놓친 램프에 다시 보냄")
new(); sched(time="09:00", days=[], action="preset:공부"); go(T("12-28 09:00"), T("12-28 09:01")); ok(S("on") == [False, True, True] and w["center"].state["bright"] == 90, "램프별로 저장한 프리셋")
new(); sched(time="09:00", days=[], action="preset:없는것"); go(T("12-28 09:00"), T("12-28 09:01")); ok(S("bright") == [80] * 3, "지워진 프리셋은 무시")

new(); A.set["warm"] = True; go(T("12-27 16:00"), T("12-27 17:00")); ok(S("ct") == [5000] * 3, "해 지기 전엔 그대로")
go(T("12-27 17:00"), T("12-27 20:00")); mid = S("ct"); ok(3500 < mid[0] < 4200, f"저녁 8시 중간색 {mid}")
go(T("12-27 20:00"), T("12-27 23:00")); ok(S("ct") == [2700] * 3, "밤 2700 K"); w["left"].post({"on": False}); new(True); A.set["warm"] = True
go(T("12-28 03:50"), T("12-28 04:10")); ok(S("ct") == [2700, 5000, 5000], "재시작 뒤에도 새벽 4시에 복원 (꺼진 램프는 대기)")
w["left"].post({"on": True}); go(T("12-28 08:00"), T("12-28 08:01")); ok(S("ct") == [5000] * 3, "아침에 켜지면 복원")
go(T("12-28 17:00"), T("12-28 19:00")); user("all", ct=4800); go(T("12-28 19:00"), T("12-28 23:30")); ok(S("ct") == [4800] * 3, "직접 바꾸면 그날은 멈춤")
go(T("12-29 03:00"), T("12-29 20:00"), 60); ok(S("ct")[0] < 4300, "다음 날 다시 시작"); w["center"].state["ct"] = 5500; go(T("12-29 20:00"), T("12-29 22:00")); ok(w["center"].state["ct"] == 5500, "노브로 바꿔도 멈춤")

t0 = T("12-27 21:00"); new(); A.start_timer(30, t0.timestamp()); go(t0, t0 + timedelta(minutes=24)); ok(S("bright") == [80] * 3, "타이머 전반 그대로")
go(t0 + timedelta(minutes=24), t0 + timedelta(minutes=29), 5); b = S("bright")[0]; ok(10 < b < 40, f"마지막에 어두워짐 {b}")
go(t0 + timedelta(minutes=29), t0 + timedelta(minutes=31), 5); ok(S("on") == [False] * 3 and A.timer is None, "시간 되면 꺼짐"); new(True)
user("left", on=True); ok(w["left"].state["bright"] == 80, "팝업으로 켜면 원래 밝기"); w["right"].post({"on": True}); go(T("12-28 08:00"), T("12-28 08:01")); ok(w["right"].state["bright"] == 80, "노브로 켜도 원래 밝기")
new(); A.start_timer(30, t0.timestamp()); go(t0, t0 + timedelta(minutes=28), 5); user("left", bright=70); ok(S("bright") == [70, 80, 80] and A.timer is None, "어두워지는 중 조절하면 취소"); go(t0 + timedelta(minutes=28), t0 + timedelta(minutes=40)); ok(S("on") == [True] * 3, "취소 뒤 안 꺼짐")
new(); A.start_timer(30, t0.timestamp()); go(t0, t0 + timedelta(minutes=28), 5); A.start_timer(0, 0); ok(S("bright") == [80] * 3, "취소 버튼이 밝기 되돌림")
for x in ("25:00", "9:7", "abc", ""):
    try: auto.clean_schedule({"time": x, "days": [], "action": "on"}); bad.append(x)
    except ValueError: pass
print("모두 통과" if not bad else f"실패 {bad}"); sys.exit(bool(bad))
