"""샤오미 계정 QR 로그인 → 램프 토큰을 devices.json(600)에 저장. 토큰은 화면에 찍지 않는다."""
import json, os, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.argv = sys.argv[:1]
sys.path.insert(0, str(HERE / "vendor"))
import token_extractor as te

QR = HERE / "qr.png"
viewer = None
conn = None
end = time.time() + 40 * 60
while time.time() < end:
    c = te.QrCodeXiaomiCloudConnector()
    if not c.login_step_1():
        print("QR 발급 실패", flush=True); time.sleep(10); continue
    QR.write_bytes(c._session.get(c._qr_image_url, timeout=15).content)
    print(f"QR 준비됨 (유효 {c._timeout}초)", flush=True)
    if viewer is None:
        viewer = subprocess.Popen(["eog", str(QR)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ok = c.login_step_3() and c.login_step_4()
    except Exception as e:                       # 만료되면 새 QR 로 다시
        print("QR 만료/오류:", type(e).__name__, flush=True); ok = False
    if ok:
        conn = c; break
    time.sleep(2)
if viewer: viewer.terminate()
QR.unlink(missing_ok=True)
if conn is None: sys.exit("로그인 안 됨")
print("로그인 성공", flush=True)

found = {}
for region in ("cn", "sg", "de", "us"):
    homes = []
    r = conn.get_homes(region)
    if r and r.get("result"): homes += [(h["id"], conn.userId) for h in r["result"].get("homelist") or []]
    r = conn.get_dev_cnt(region)
    if r and r.get("result"):
        homes += [(h["home_id"], h["home_owner"]) for h in (r["result"].get("share") or {}).get("share_family") or []]
    for hid, owner in homes:
        d = conn.get_devices(region, hid, owner)
        for x in ((d or {}).get("result") or {}).get("device_info") or []:
            found[str(x["did"])] = {"region": region, **{k: x.get(k) for k in ("did", "name", "model", "mac", "localip", "token")}}
    if any("light" in (v["model"] or "") for v in found.values()): break
out = HERE / "devices.json"
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f: json.dump(list(found.values()), f, ensure_ascii=False, indent=2)
for v in found.values():
    print(v["region"], v["did"], v["model"], v["name"], v["localip"], "토큰", "있음" if v["token"] else "없음")
