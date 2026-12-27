#!/bin/bash
# 램프용 공유기. AP 모드를 지원하는 와이파이 동글을 hostapd 로 돌린다. 설정은 local.conf
# NetworkManager 공유기는 PSK/SHA-256 인증을 끼워 넣어 램프가 접속을 건너뛴다. 여기서는 WPA2-PSK 하나만 알린다.
#   sudo lamp_ap.sh install     설치 + 지금 켜기 + 동글이 꽂힐 때마다 자동 실행
#   sudo lamp_ap.sh uninstall   끄고 설치한 것 모두 제거
#   systemctl status lamp-ap    상태
# 드라이버·커널·GRUB 은 건드리지 않는다. 부팅은 이 서비스를 기다리지 않는다.
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
CONF=${LAMP_CONF:-/etc/lamp-ap.conf}; NET=10.42.77; R=${LAMP_RUN:-/run/lamp-ap}; BIN=/usr/local/sbin/lamp-ap; UNIT=/etc/systemd/system/lamp-ap.service
load(){ # install 이 만든 설정 (root 소유): IF, PROFILE, COUNTRY, MACS
  [ -f "$CONF" ] || { echo "$CONF 없음. 먼저 install 하세요"; exit 1; }
  # shellcheck disable=SC1090
  . "$CONF"; FIX=(); local i=11 m; for m in "${MACS[@]}"; do [ "$m" != - ] && FIX+=(--dhcp-host="$m,$NET.$i"); i=$((i+1)); done
  NAT=(POSTROUTING -s $NET.0/24 ! -d $NET.0/24 -m comment --comment lamp-ap -j MASQUERADE)
  F1=(FORWARD -i $IF -m comment --comment lamp-ap -j ACCEPT)
  F2=(FORWARD -o $IF -m conntrack --ctstate RELATED,ESTABLISHED -m comment --comment lamp-ap -j ACCEPT); }

prep(){
  clean; mkdir -m 700 "$R" || return 1
  local psk; for _ in 1 2 3 4 5; do psk=$(nmcli -s -g 802-11-wireless-security.psk con show "$PROFILE" 2>/dev/null); [ ${#psk} -ge 8 ] && break; sleep 2; done
  [ ${#psk} -ge 8 ] || { echo "저장된 $PROFILE 비밀번호를 못 읽음"; return 1; }
  local ssid; ssid=$(nmcli -g 802-11-wireless.ssid con show "$PROFILE")
  cat /proc/sys/net/ipv4/ip_forward > "$R/ip_forward"
  ( umask 077; cat > "$R/hostapd.conf" <<C
interface=$IF
driver=nl80211
ssid=$ssid
country_code=$COUNTRY
ieee80211d=1
hw_mode=g
channel=1
ieee80211n=1
ht_capab=[SHORT-GI-20]
wmm_enabled=1
auth_algs=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
ieee80211w=0
wpa_passphrase=$psk
disassoc_low_ack=0
logger_syslog=-1
logger_syslog_level=2
C
  )
  nmcli dev set $IF managed no; sleep 1; ip link set $IF down; ip addr flush dev $IF; }
post(){
  ip addr replace $NET.1/24 brd + dev $IF && ip link set $IF up || return 1
  dnsmasq --user=nobody --conf-file=/dev/null --no-resolv --server=127.0.0.53 --interface=$IF --except-interface=lo --bind-interfaces \
    --dhcp-range=$NET.100,$NET.250,12h --dhcp-authoritative "${FIX[@]}" --dhcp-leasefile="$R/leases" --pid-file="$R/dnsmasq.pid" || return 1
  echo 1 > /proc/sys/net/ipv4/ip_forward
  iptables -t nat -A "${NAT[@]}" && iptables -I "${F1[@]}" && iptables -I "${F2[@]}"; }
clean(){
  local p; for p in hostapd dnsmasq; do [ -f "$R/$p.pid" ] && kill "$(cat "$R/$p.pid")" 2>/dev/null; done
  iptables -t nat -D "${NAT[@]}" 2>/dev/null; iptables -D "${F1[@]}" 2>/dev/null; iptables -D "${F2[@]}" 2>/dev/null
  [ -f "$R/ip_forward" ] && cat "$R/ip_forward" > /proc/sys/net/ipv4/ip_forward
  rm -rf "$R"; ip addr flush dev $IF 2>/dev/null; return 0; }
conf(){ # local.conf 와 devices.json 에서 필요한 값만 뽑는다
  local d; d=$(dirname "$(readlink -f "$0")"); val(){ sed -n "s/^$1=//p" "$d/local.conf" | head -1; }
  [ -f "$d/local.conf" ] || { echo "local.conf 가 없습니다. local.example.conf 를 복사해 채워 주세요"; return 1; }
  IF=$(val AP_IFACE); PROFILE=$(val WIFI_PROFILE); COUNTRY=$(val COUNTRY); COUNTRY=${COUNTRY:-KR}
  [ -d "/sys/class/net/$IF" ] && [ -n "$IF" ] || { echo "AP_IFACE 를 확인하세요: $IF"; return 1; }
  mapfile -t MACS < <(python3 -I - "$d/devices.json" <<'P'
import json, re, sys
ds = json.load(open(sys.argv[1])); low = lambda d, k: (d.get(k) or "").lower()
for ok in (lambda d: low(d, "name") == "left", lambda d: low(d, "model").endswith("lamp22"), lambda d: low(d, "name") == "right"):
    m = next((low(d, "mac") for d in ds if ok(d) and low(d, "model").startswith("yeelink.light.")), ""); print(m if re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", m) else "-")
P
  )
  local b; b=$(val BOTTOM_MAC | tr A-F a-f); [[ $b =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || b=-; MACS+=("$b")      # 하단 라이트 = 네 번째
  { declare -p IF PROFILE COUNTRY MACS | sed 's/^declare -[-a]* //'; } > "$CONF.tmp" && chmod 600 "$CONF.tmp" && mv "$CONF.tmp" "$CONF"; }
install_(){
  conf || return 1; load; clean; sleep 1; install -o root -g root -m 755 "$(readlink -f "$0")" $BIN || return 1
  cat > $UNIT <<U
[Unit]
Description=미지아 램프용 공유기 (hostapd)
After=NetworkManager.service sys-subsystem-net-devices-$IF.device
BindsTo=sys-subsystem-net-devices-$IF.device
StartLimitIntervalSec=300
StartLimitBurst=5
[Service]
ExecStartPre=$BIN prep
ExecStart=/usr/sbin/hostapd $R/hostapd.conf
ExecStartPost=/bin/sleep 1
ExecStartPost=$BIN post
ExecStopPost=$BIN clean
Restart=on-failure
RestartSec=10
TimeoutStartSec=40
Nice=5
[Install]
WantedBy=sys-subsystem-net-devices-$IF.device
U
  systemctl daemon-reload; systemctl enable lamp-ap; systemctl restart lamp-ap; echo "켜는 중..."
  local n=0; for _ in $(seq 30); do n=$(iw dev $IF station dump | grep -ciE "^Station ($(IFS="|"; echo "${MACS[*]}"))"); [ "$n" -ge 3 ] && break; sleep 3; done
  systemctl is-active lamp-ap; echo "조명 $n/${#MACS[@]}"; [ "$n" -ge 3 ] || journalctl -u lamp-ap -n 15 --no-pager -o cat; }
uninstall_(){ load; systemctl disable --now lamp-ap; clean; rm -f $BIN $UNIT $CONF; systemctl daemon-reload; nmcli dev set $IF managed yes; echo "제거했습니다"; }
case "$1" in
  prep|post|clean) load; $1;;
  install|uninstall) [ "$(id -u)" = 0 ] || { echo "sudo 로 실행해 주세요"; exit 1; }; ${1}_;;
  *) sed -n '2,8p' "$0"; exit 1;;
esac
