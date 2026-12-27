// tools: make_secrets.py 가 secrets.h 를 만든다. secrets.h 는 공유 금지.
#pragma once
#define WIFI_SSID "SSID"
#define WIFI_PASS "PASSWORD"
struct LampCfg { const char *name; uint64_t did; const char *token; int ctMin, ctMax; };
static const LampCfg LAMPS[] = {
  {"monitor", 1ULL, "00000000000000000000000000000000", 2700, 6500},
};
