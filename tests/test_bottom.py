"""가짜 하단 라이트(monitorlamp.ino 와 같은 규칙)로 BottomLight 확인"""
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
import bottom
st = {"on": True, "brightness": .5, "temperature": .5}
class H(BaseHTTPRequestHandler):
    def do_GET(s):
        u = urlparse(s.path); q = parse_qs(u.query)
        if u.path == "/toggle": st["on"] = not st["on"]
        if "brightness" in q: st["brightness"] = int(q["brightness"][0]) / 100; st["on"] = st["on"] or st["brightness"] > 0
        if "temp" in q: st["temperature"] = int(q["temp"][0]) / 100
        b = json.dumps(st).encode(); s.send_response(200); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
real = bottom.http.client.HTTPConnection
bottom.http.client.HTTPConnection = lambda ip, port, timeout: real("127.0.0.1", srv.server_port, timeout=timeout)
l = bottom.BottomLight(); P = ((2, 1), (2, 2), (2, 3))
assert l.get(*P) == [True, 50, 4600]
l.set(2, 1, True); assert st["on"]; l.set(2, 1, False); l.set(2, 1, False); assert not st["on"]; l.set(2, 1, True); assert st["on"]
l.set(2, 2, 80); l.set(2, 3, 2700); assert l.get(*P) == [True, 80, 2700]; assert st["temperature"] == 0        # 배선이 반대라 0 이 따뜻한 쪽
l.set(2, 3, 6500); assert st["temperature"] == 1; bottom.SWAPPED = False; l.set(2, 3, 6500); assert st["temperature"] == 0 and l.get((2, 3)) == [6500]; bottom.SWAPPED = True
l.set(2, 1, False); l.set(2, 2, 40); assert not st["on"]; l.set(2, 1, True)
for k in range(2700, 6501, 50): l.set(2, 3, k); assert abs(l.get((2, 3))[0] - k) <= 19
print("통과")
