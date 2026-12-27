#!/bin/bash
# 팝업과 램프 서비스 설치 (sudo 불필요). 공유기는 따로: sudo ./lamp_ap.sh install
set -e
D=$(cd "$(dirname "$0")" && pwd); U=mijia-lamps@parksuho; X=~/.local/share/gnome-shell/extensions/$U
[ -d "$D/.venv" ] || { python3 -m venv "$D/.venv"; "$D/.venv/bin/pip" -q install -r "$D/requirements.txt"; }
[ -d "$D/gnome-extension/$U/schemas" ] && /usr/bin/glib-compile-schemas "$D/gnome-extension/$U/schemas"
mkdir -p "$(dirname "$X")" ~/.config/systemd/user; ln -sfn "$D/gnome-extension/$U" "$X"
cat > ~/.config/systemd/user/mijia-lamps.service <<S
[Unit]
Description=미지아 램프 로컬 제어 (팝업용)
[Service]
Environment=PYTHONUNBUFFERED=1
ExecStart="$D/.venv/bin/python" "$D/lampd.py"
Restart=always
RestartSec=5
# 학습 등 다른 작업에 항상 양보
Nice=15
IOSchedulingClass=idle
CPUQuota=20%
MemoryMax=100M
[Install]
WantedBy=default.target
S
# 화면 밝기 키를 조명에 쓴다. 데스크톱은 백라이트가 없어 GNOME 이 잡아도 하는 일이 없다
for k in up down; do /usr/bin/gsettings set org.gnome.settings-daemon.plugins.media-keys screen-brightness-$k-static "[]"; done
systemctl --user daemon-reload; systemctl --user enable -q mijia-lamps; systemctl --user restart mijia-lamps
echo "설치 완료. 확장을 고쳤다면 Alt+F2 → r → Enter 로 셸을 다시 시작하세요."
