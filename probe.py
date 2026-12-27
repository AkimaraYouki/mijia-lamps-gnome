"""램프 탐색: miIO hello(UDP 54321), Yeelight LAN(TCP 55443), HomeKit(mDNS), SSDP"""
import socket, struct, sys
HELLO = bytes.fromhex("21310020" + "ff"*28)
for ip in sys.argv[1:]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(2)
    out = "miIO 응답 없음"
    for _ in range(3):
        s.sendto(HELLO, (ip, 54321))
        try:
            d,_a = s.recvfrom(1024)
            out = f"miIO did={int.from_bytes(d[4:12],'big')} stamp={struct.unpack('>I',d[12:16])[0]} tok={'가려짐' if d[16:] in (b'\xff'*16,b'\0'*16) else '노출됨!'}"
            break
        except TimeoutError: pass
    print(ip, out)
    for p in (55443, 80, 443, 8080, 6053):
        t = socket.socket(); t.settimeout(1.5)
        try: t.connect((ip,p)); print("  tcp", p, "open")
        except Exception as e: print("  tcp", p, type(e).__name__)
        t.close()
