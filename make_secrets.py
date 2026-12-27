"""devices.json + 와이파이 비밀번호(직접 입력) → esp32_lamp/secrets.h (600)"""
import getpass, json, os
from pathlib import Path
H = Path(__file__).resolve().parent
RANGE = {"yeelink.light.lamp28": (2600, 5100), "yeelink.light.lamp22": (2700, 6500)}
ds = [d for d in json.loads((H/"devices.json").read_text()) if (d["model"] or "").startswith("yeelink.light.")]
ds.sort(key=lambda d: "lamp22" not in d["model"])          # 모니터 조명을 맨 앞에
q = json.dumps
ssid = input("와이파이 이름: ")
rows = "".join(f'  {{{q(d["model"])}, {int(d["did"])}ULL, {q(d["token"])}, {RANGE.get(d["model"],(2700,5000))[0]}, {RANGE.get(d["model"],(2700,5000))[1]}}},\n' for d in ds)
t = f'''#pragma once
#define WIFI_SSID {q(ssid, ensure_ascii=False)}
#define WIFI_PASS {q(getpass.getpass("와이파이 비밀번호: "), ensure_ascii=False)}
struct LampCfg {{ const char *name; uint64_t did; const char *token; int ctMin, ctMax; }};
static const LampCfg LAMPS[] = {{
{rows}}};
'''
with os.fdopen(os.open(H/"esp32_lamp/secrets.h", os.O_WRONLY|os.O_CREAT|os.O_TRUNC, 0o600), "w") as f: f.write(t)
print("저장:", H/"esp32_lamp/secrets.h", len(ds), "대")
