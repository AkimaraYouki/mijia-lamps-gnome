# Mijia Lamps GNOME

책상 위 샤오미 미지아 램프 3대와 직접 만든 모니터 하단 라이트를 우분투 상단 바에서 한꺼번에, 또는 하나씩 조절하는 GNOME 확장입니다. 클라우드를 거치지 않고 램프와 직접 통신합니다.

GNOME top-bar control for Xiaomi Mijia lamps and a DIY ESP32-C3 light over the local network, with presets, schedules and timers.

![GNOME Shell 42](https://img.shields.io/badge/GNOME%20Shell-42-4A86CF?logo=gnome&logoColor=white)
![Ubuntu 22.04](https://img.shields.io/badge/Ubuntu-22.04-E95420?logo=ubuntu&logoColor=white)
![Python 3.10](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)

<p align="center">
  <img src="docs/media/popup.png" width="44%" alt="조명 팝업">
  <img src="docs/media/schedule.png" width="44%" alt="예약과 타이머">
</p>
<p align="center"><sub>왼쪽은 조명 화면, 오른쪽은 예약 화면입니다. 화면 구성은 미지아 앱의 조명 그룹 화면을 참고했습니다.</sub></p>

<p align="center"><a href="#개요">개요</a> · <a href="#기능">기능</a> · <a href="#구조">구조</a> · <a href="#설치">설치</a> · <a href="#하단-라이트">하단 라이트</a> · <a href="#램프용-공유기">램프용 공유기</a> · <a href="#시행착오">시행착오</a> · <a href="#시험-결과">시험 결과</a></p>

## 개요

책상 양쪽 램프와 모니터 조명을 바꾸려면 매번 휴대폰을 꺼내 미지아 앱을 열어야 했고, 직접 만든 하단 라이트는 따로 웹페이지를 열어야 했습니다. 이 프로젝트는 네 개를 우분투 상단 바에 모은 것입니다.

| 자리 | 제품 | 모델 | 색온도 |
|---|---|---|---|
| 가운데 위 | 미지아 모니터 조명 1S (MJGJD02YL) | yeelink.light.lamp22 | 2700~6500K |
| 왼쪽, 오른쪽 | 미지아 책상 램프 1S 중국 내수용 | yeelink.light.lamp28 | 2600~5100K |
| 가운데 아래 | 직접 만든 모니터 하단 라이트 | ESP32-C3, HTTP | 2700~6500K로 환산 |

위 네 개, 중국 서버 계정, 우분투 22.04(X11)에서만 확인했습니다. 다른 모델은 색온도 범위와 자리 지정을 고쳐야 합니다.

## 기능

- 전체, 왼쪽, 가운데 위와 아래, 오른쪽 전원 스위치. 이름을 누르면 아래 슬라이더가 그 램프만 조절합니다.
- 프리셋 저장. 램프마다 다른 켜짐, 밝기, 색온도를 한 번에 저장하고 불러옵니다.
- 시각과 요일 예약, 서서히 어두워지는 끄기 타이머, 해 질 때부터 천천히 따뜻해지는 저녁 색온도
- 화면을 잠그면 끄고, 풀면 켜져 있던 램프만 다시 켭니다.
- 키보드의 화면 밝기 키로 조명 밝기 조절, Super+Alt+L로 전체 켜기와 끄기

예약은 컴퓨터가 켜져 있을 때만 실행됩니다. 5분 넘게 늦으면 건너뛰고, 램프가 명령을 놓치면 세 번까지 다시 보냅니다.

## 구조

```mermaid
flowchart LR
  EXT["GNOME 확장<br/>팝업, 단축키"] <-->|유닉스 소켓 JSON| D["lampd.py<br/>램프마다 스레드 하나"]
  AUTO["auto.py<br/>예약, 타이머, 저녁 색온도"] --> D
  LOCK["logind<br/>화면 잠금 신호"] --> D
  D <-->|miIO UDP 54321| L["왼쪽"]
  D <-->|miIO UDP 54321| C["모니터 조명"]
  D <-->|miIO UDP 54321| R["오른쪽"]
  D <-->|HTTP| B["하단 라이트<br/>ESP32-C3"]
```

램프는 UDP 54321에서 miIO 프로토콜로 응답합니다. hello 패킷으로 기기 번호와 시각을 받은 뒤, 토큰으로 만든 키로 JSON 명령을 암호화해 보냅니다.

| 항목 | 값 |
|---|---|
| 암호화 | AES-128-CBC, key = md5(token), iv = md5(key + token) |
| 체크섬 | md5(헤더 16바이트 + token + 암호문) |
| MIoT 속성 | siid 2의 piid 1 전원, 2 밝기, 3 색온도 |

슬라이더를 빠르게 움직이면 램프마다 마지막 값만 보냅니다. 팝업이 닫혀 있으면 상태 확인을 1분에 한 번으로 줄입니다.

| 파일 | 역할 |
|---|---|
| `gnome-extension/` | 팝업과 단축키 |
| `lampd.py` | 램프 통신 서비스 |
| `bottom.py` | 하단 라이트 통신 |
| `auto.py` | 예약, 타이머, 저녁 색온도. 조절할 값은 맨 위 TUNE |
| `lamp.py` | miIO 구현과 명령줄 도구 |
| `get_tokens.py` | QR 로그인으로 토큰 받기 |
| `lamp_ap.sh` | 램프용 공유기 (선택) |
| `esp32_lamp/` | ESP32 컨트롤러 펌웨어. 컴파일만 했고 보드에서는 돌려 보지 않았습니다. |

## 설치

램프는 미지아 앱에 등록돼 있고 컴퓨터와 같은 네트워크에 있어야 합니다. 앱에서 양쪽 램프 이름을 `left`, `right`로 바꿔 둡니다. 모니터 조명은 모델로 찾습니다.

```bash
git clone https://github.com/AkimaraYouki/mijia-lamps-gnome.git
cd mijia-lamps-gnome
git switch bottom-light
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python get_tokens.py     # 뜨는 QR을 미지아 앱으로 스캔
.venv/bin/python lamp.py status    # 램프가 응답하는지 확인
./install.sh
gnome-extensions enable mijia-lamps@parksuho
```

마지막 명령에서 확장을 찾지 못하면 셸을 다시 시작한 뒤(Alt+F2, r) 한 번 더 실행합니다.

`install.sh`는 화면 밝기 키를 조명에 쓰도록 GNOME의 기본 할당을 비웁니다. 노트북이라면 그 줄을 지우고 설치하세요. 되돌리려면 아래를 실행합니다.

```bash
gsettings reset org.gnome.settings-daemon.plugins.media-keys screen-brightness-up-static
gsettings reset org.gnome.settings-daemon.plugins.media-keys screen-brightness-down-static
```

> [!IMPORTANT]
> `devices.json`에는 램프 토큰이 들어 있습니다. 공유하지 마세요. 앱에서 램프를 초기화하고 다시 등록하면 토큰이 바뀝니다.

명령줄에서도 쓸 수 있습니다.

```bash
.venv/bin/python lamp.py off
.venv/bin/python lamp.py bright 40 -d left
.venv/bin/python lamp.py ct 4000 -d lamp22
```

## 하단 라이트

모니터 아래에 단 LED 라이트입니다. ESP32-C3가 따뜻한 LED와 차가운 LED 두 줄을 PWM으로 섞고, 웹 서버로 명령을 받습니다. `bottom.py`가 이 명령을 미지아 램프와 같은 모양으로 맞춰서 전체 제어, 프리셋, 예약에 함께 들어갑니다.

| 요청 | 동작 |
|---|---|
| `GET /status` | `{"on": true, "brightness": 0.5, "temperature": 0.5}` |
| `GET /set?brightness=0~100` | 밝기. 0보다 크면 켜집니다 |
| `GET /set?temp=0~100` | 두 LED의 비율 |
| `GET /toggle` | 켜기와 끄기 |

`local.conf`의 `BOTTOM_MAC`에 라이트의 MAC 주소를 적으면 켜집니다. 색온도 값은 비율을 2700~6500K로 늘어놓은 것이고 실제로 잰 값은 아닙니다. LED 두 줄을 반대로 납땜해서 `SWAPPED = True`로 방향을 뒤집어 두었습니다.

## 램프용 공유기

집 공유기에 램프가 붙어 있다면 필요 없습니다. 휴대폰 핫스팟으로 램프를 등록했는데 휴대폰 없이 쓰고 싶을 때, 와이파이 동글을 같은 이름과 비밀번호의 공유기로 만들어 램프를 다시 등록하지 않고 옮겨 옵니다.

```bash
cp local.example.conf local.conf   # 연결 이름과 동글 이름을 채웁니다
sudo ./lamp_ap.sh install
```

hostapd, dnsmasq, iptables가 필요합니다. 램프에는 고정 IP를 주고 유선 인터넷을 나눠 줍니다. 부팅은 이 서비스를 기다리지 않고, `sudo ./lamp_ap.sh uninstall`로 되돌립니다. RTL8723BU 동글(커널 내장 rtl8xxxu)로 확인했습니다.

## 시행착오

- 우분투 핫스팟에는 램프가 붙지 않았습니다. 이름, 비밀번호, 채널, BSSID를 모두 휴대폰과 같게 해도 접속 시도조차 없었습니다. 비콘을 비교해 보니 NetworkManager가 인증 목록에 PSK/SHA-256을 같이 넣고 있었습니다. WPA2-PSK 하나만 알리도록 hostapd로 바꾸자 세 대가 모두 붙었습니다. WPS와 국가 정보도 함께 달라졌기 때문에 원인을 하나로 확정한 것은 아닙니다.
- Yeelight LAN 제어 포트(55443)는 세 대 모두 닫혀 있어 miIO로 바꿨습니다.
- 꺼진 램프는 밝기와 색온도 명령에 성공이라고 답하고 무시합니다. 끄기 타이머로 어두워진 램프는 다시 켜지는 것을 확인한 뒤 원래 밝기로 되돌립니다.
- 이 동글은 브로드캐스트를 자주 놓쳤습니다. 램프를 고정 IP로 직접 찾도록 바꾼 뒤에는 바로 찾습니다.

## 시험 결과

조명 상태를 0.1초 간격으로 계속 읽은 결과입니다.

| 상황 | 성공 | 재전송 | 응답 중간값 | 최대 |
|---|---|---|---|---|
| 평상시 30초 | 506/506 | 0 | 27~105ms | 213ms |
| CPU 전 코어 부하 14초 | 242/242 | 0 | 26~104ms | 218ms |

팝업을 닫아 둔 상태에서 서비스의 CPU 사용은 20초 동안 0ms로 측정됐고, 메모리는 약 21MB입니다.

```bash
.venv/bin/python tests/test_auto.py      # 예약과 타이머. 가짜 시계라 조명은 바뀌지 않습니다
.venv/bin/python tests/test_lamp.py      # 암호화와 재전송. 가상 램프
.venv/bin/python tests/test_bottom.py    # 하단 라이트. 가상 서버
.venv/bin/python tests/test_lampd.py     # 실제 램프. 끝나면 원래 상태로 되돌립니다
.venv/bin/python tests/soak_test.py 30   # 실제 램프 읽기 반복
```

## 브랜치

- `main`: 샤오미 램프 3대
- `bottom-light`: 직접 만든 모니터 하단 라이트(ESP32-C3)까지

## 라이선스

[MIT](LICENSE). 토큰을 받는 부분은 [Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor)(MIT, `vendor/`)를 사용합니다.
샤오미, 미지아, Yeelight와 관계없는 개인 프로젝트입니다.
