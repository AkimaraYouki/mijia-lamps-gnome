"""가상 램프(127.0.0.1:54321)로 lamp.py 의 암호화·체크섬·명령을 검증. 토큰은 시험용 임의값."""
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json, os, socket, struct, threading
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from lamp import Lamp, md5
tok = os.urandom(16); key = md5(tok); iv = md5(key + tok); did = (12345).to_bytes(8, "big")
state = {(2,1): False, (2,2): 50, (2,3): 4000}; drops = [2]
srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); srv.bind(("127.0.0.1", 54321))
def serve():
    while True:
        d, a = srv.recvfrom(4096)
        if len(d) == 32: srv.sendto(d[:4] + did + struct.pack(">I", 777) + b"\xff"*16, a); continue
        assert md5(d[:16] + tok + d[32:]) == d[16:32] and struct.unpack(">I", d[12:16])[0] in (776, 777, 778, 779, 780, 781)
        if drops[0]: drops[0] -= 1; continue          # 패킷 유실 흉내
        q = json.loads(unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(d[32:]), 16).rstrip(b"\0")); r = []
        for p in q["params"]:
            k = (p["siid"], p["piid"])
            if q["method"] == "set_properties": state[k] = p["value"]
            r.append({**p, "code": 0, "value": state[k]})
        b = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(json.dumps({"id": q["id"], "result": r}).encode(), 16))
        h = struct.pack(">HH", 0x2131, 32+len(b)) + did + struct.pack(">I", 777); srv.sendto(h + md5(h + tok + b) + b, a)
threading.Thread(target=serve, daemon=True).start()
l = Lamp("127.0.0.1", tok.hex()); l.set(2,1,True); l.set(2,2,73); l.set(2,3,2700)
assert l.get((2,1),(2,2),(2,3)) == [True, 73, 2700]; print("통과: on/bright/ct, 유실 재전송")
