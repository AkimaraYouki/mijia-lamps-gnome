"""실제 조명을 데몬으로 시험: 전체 동시 변경, 개별 변경, 빠른 슬라이더, 복원"""
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json, os, socket, threading, time
s = socket.socket(socket.AF_UNIX); s.connect(os.environ["XDG_RUNTIME_DIR"] + "/mijia-lamps.sock"); st = {}
def rd():
    for l in s.makefile(): st.update(json.loads(l)["lamps"])
threading.Thread(target=rd, daemon=True).start()
send = lambda t, **k: s.sendall((json.dumps({"target": t, "set": k}) + "\n").encode())
def wait(f, what, lim=5):
    t = time.time()
    while time.time() - t < lim:
        if f(): print(f"OK {what} {round((time.time()-t)*1000)} ms"); return
        time.sleep(.005)
    print("실패", what, st)
s.sendall(b'{"watch":true}\n'); wait(lambda: len(st) >= 3 and all(l["online"] for l in st.values()), "모두 연결", 12)
o = json.loads(json.dumps(st)); print(o)
every = lambda k, v: lambda: all(l[k] == v for l in st.values())
try:
    send("all", bright=50); wait(every("bright", 50), "전체 밝기 50"); time.sleep(.6)
    for b in range(50, 101, 2): send("all", bright=b); time.sleep(.03)
    wait(every("bright", 100), "슬라이더 빠르게 26번"); time.sleep(.6)
    for p in list(o): send(p, on=False); wait(lambda: not st[p]["on"], p + " 끄기"); time.sleep(.5); send(p, on=True); wait(lambda: st[p]["on"], p + " 켜기")
    send("all", ct=6500); wait(lambda: all(st[p]["ct"] == 6500 for p in st if p in ("center", "bottom")) and st["left"]["ct"] == st["right"]["ct"] == 5100, "전체 6500K (책상 5100 제한)"); time.sleep(.6)
finally:
    for p, l in o.items(): send(p, on=True, bright=l["bright"], ct=l["ct"]); 
    for p, l in o.items():
        if not l["on"]: send(p, on=False)
    time.sleep(3.5); print("복원", "OK" if st == o else st)
