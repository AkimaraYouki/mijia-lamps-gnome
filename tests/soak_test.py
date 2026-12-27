"""신뢰성 시험 (상태 읽기만, 조명은 안 바뀜): 램프별 성공률과 지연. 사용법: soak_test.py [초] [제목]"""
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json, socket, struct, sys, threading, time
from lamp import load
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 30
res = {}
def run(l):
    l.sock.settimeout(1.0); ok = lost = 0; t = []; end = time.time() + dur
    real = l.sock.sendto; sent = [0]
    class S:                                   # 재전송까지 세기 위해 보낸 패킷 수를 기록
        def __getattr__(s, k): return getattr(sock, k)
        def sendto(s, *a): sent[0] += 1; return real(*a)
    sock = l.sock; l.sock = S(); l.hello(); sent[0] = 0
    while time.time() < end:
        a = time.time()
        try: l.get((2, 1), (2, 2), (2, 3)); ok += 1; t.append((time.time() - a) * 1000)
        except Exception as e: lost += 1; print(l.name, repr(e))
        time.sleep(0.1)
    t.sort(); res[l.name] = f"성공 {ok}/{ok+lost}, 재전송 {sent[0]-ok-lost}, 중간값 {t[len(t)//2]:.0f} ms, 99% {t[int(len(t)*.99)]:.0f} ms, 최대 {t[-1]:.0f} ms"
th = [threading.Thread(target=run, args=(l,)) for l in load()]
[x.start() for x in th]; [x.join() for x in th]
for k, v in sorted(res.items()): print(f"[{sys.argv[2] if len(sys.argv) > 2 else ''}] {k}: {v}")
