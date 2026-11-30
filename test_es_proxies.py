import socket, ssl, json, time, urllib.request, concurrent.futures

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
        return urllib.request.urlopen(req, timeout=25).read().decode('utf-8','ignore')
    except Exception:
        return ''

def recv_exact(s, n):
    buf = b''
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk: raise IOError('eof')
        buf += chunk
    return buf

def read_http_body(s, cap=3000):
    data = b''
    while b'\r\n\r\n' not in data:
        chunk = s.recv(4096)
        if not chunk: return None, None
        data += chunk
    head, body = data.split(b'\r\n\r\n', 1)
    while len(body) < cap:
        try:
            chunk = s.recv(4096)
        except Exception:
            break
        if not chunk: break
        body += chunk
    return head.decode('utf-8','ignore'), body.decode('utf-8','ignore')

def http_get_via_proxy(hp, url, timeout=9):
    # url: http://host/path  (absolute-URI form)
    h, p = hp.rsplit(':', 1)
    host = url.split('://',1)[1].split('/',1)[0]
    s = socket.create_connection((h, int(p)), timeout=timeout)
    s.settimeout(timeout)
    try:
        s.sendall(f'GET {url} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n'.encode())
        return read_http_body(s)
    finally:
        s.close()

def socks5_get(hp, thost, tpath, timeout=9):
    h, p = hp.rsplit(':', 1)
    s = socket.create_connection((h, int(p)), timeout=timeout)
    s.settimeout(timeout)
    try:
        s.sendall(b'\x05\x01\x00')
        if recv_exact(s, 2) != b'\x05\x00': return None, None
        hb = thost.encode()
        s.sendall(b'\x05\x01\x00\x03' + bytes([len(hb)]) + hb + (80).to_bytes(2,'big'))
        rep = recv_exact(s, 4)
        if rep[1] != 0: return None, None
        atyp = rep[3]
        if atyp == 1: recv_exact(s, 4)
        elif atyp == 3: recv_exact(s, recv_exact(s,1)[0])
        elif atyp == 4: recv_exact(s, 16)
        recv_exact(s, 2)
        s.sendall(f'GET {tpath} HTTP/1.0\r\nHost: {thost}\r\n\r\n'.encode())
        return read_http_body(s)
    finally:
        s.close()

GEO_URL = 'http://ip-api.com/json/?fields=query,countryCode,city'

def phase1(c):
    proto, hp = c
    try:
        if proto == 'socks5':
            head, body = socks5_get(hp, 'ip-api.com', '/json/?fields=query,countryCode,city')
        else:
            head, body = http_get_via_proxy(hp, GEO_URL)
        if body:
            d = json.loads(body)
            if d.get('countryCode') == 'ES':
                return (proto, hp, d.get('query'), d.get('city'))
    except Exception:
        pass
    return None

def https_connect_ok(hp):
    h, p = hp.rsplit(':', 1)
    try:
        s = socket.create_connection((h, int(p)), timeout=8)
        s.settimeout(10)
        s.sendall(b'CONNECT ip-api.com:443 HTTP/1.1\r\nHost: ip-api.com:443\r\n\r\n')
        data = b''
        while b'\r\n\r\n' not in data:
            chunk = s.recv(4096)
            if not chunk: return False
            data += chunk
        if b' 200' not in data.split(b'\r\n',1)[0]: return False
        ctx = ssl.create_default_context()
        ss = ctx.wrap_socket(s, server_hostname='ip-api.com')
        ss.sendall(b'GET /json/?fields=countryCode HTTP/1.0\r\nHost: ip-api.com\r\n\r\n')
        body = b''
        while len(body) < 2000:
            chunk = ss.recv(4096)
            if not chunk: break
            body += chunk
        return b'ES' in body
    except Exception:
        return False

RUNNER_IP = None
try:
    RUNNER_IP = json.loads(fetch('http://ip-api.com/json/?fields=query')).get('query')
except Exception:
    pass

def quality(c):
    proto, hp, ip0, city0 = c
    # 1) do on dinh: 5 lan goi lien tiep
    oks, lats, exits = 0, [], set()
    for _ in range(5):
        t0 = time.time()
        try:
            if proto == 'socks5':
                head, body = socks5_get(hp, 'ip-api.com', '/json/?fields=query,countryCode,city')
            else:
                head, body = http_get_via_proxy(hp, GEO_URL)
            d = json.loads(body)
            if d.get('countryCode') == 'ES':
                oks += 1; lats.append(time.time()-t0); exits.add(d.get('query'))
        except Exception:
            pass
    lats.sort()
    med = lats[len(lats)//2] if lats else 99
    # 2) HTTPS CONNECT (chi http proxy; socks5 thi mac dinh qua duoc)
    https_ok = https_connect_ok(hp) if proto == 'http' else True
    # 3) ro ri header: httpbin phan anh header server thay
    leak = 'n/a'
    if proto == 'http':
        try:
            head, body = http_get_via_proxy(hp, 'http://httpbin.org/headers')
            d = json.loads(body)
            hdrs = d.get('headers', {})
            xff = hdrs.get('X-Forwarded-For','')
            via = hdrs.get('Via','')
            if RUNNER_IP and RUNNER_IP in xff: leak = 'LO-IP-THAT (X-Forwarded-For chua IP may test)'
            elif xff or via: leak = f'co dau vet proxy (XFF={bool(xff)}, Via={bool(via)})'
            else: leak = 'sach (khong XFF/Via)'
        except Exception:
            leak = 'khong do duoc'
    # 4) toc do tai 1MB
    mbps = 0.0
    try:
        h, p = hp.rsplit(':', 1)
        if proto == 'http':
            s = socket.create_connection((h, int(p)), timeout=9); s.settimeout(12)
            s.sendall(b'GET http://speedtest.tele2.net/1MB.zip HTTP/1.0\r\nHost: speedtest.tele2.net\r\n\r\n')
        else:
            s = None
        if s:
            t0 = time.time(); got = 0
            while got < 1048576:
                chunk = s.recv(65536)
                if not chunk: break
                got += len(chunk)
            dt = time.time()-t0
            if dt > 0 and got > 100000: mbps = round(got*8/dt/1e6, 1)
            s.close()
    except Exception:
        pass
    # cham diem
    score = 0
    score += oks * 10                      # toi da 50: on dinh
    score += 20 if https_ok else 0
    score += 15 if len(exits) == 1 else 0  # exit co dinh
    score += 10 if leak.startswith('sach') else (4 if leak.startswith('co') else 0)
    score += 5 if med < 1.5 else (3 if med < 3 else 0)
    grade = 'A' if score >= 85 else ('B' if score >= 65 else 'C')
    return dict(proto=proto, hp=hp, ip=ip0, city=city0, ok5=f'{oks}/5', med=round(med,1),
                exits=len(exits), https=https_ok, leak=leak, mbps=mbps, score=score, grade=grade)

# ---- gom ung vien ----
cands = [('http','195.114.209.50:80'),('http','185.174.80.7:3128'),('http','37.59.138.176:8080'),('http','90.161.220.67:3128')]
txt = fetch('https://cdn.jsdelivr.net/gh/proxifly/free-proxy-list@main/proxies/countries/ES/data.txt')
for line in txt.splitlines():
    line = line.strip()
    if '://' in line:
        proto, hp = line.split('://', 1)
        if proto in ('socks5','http','https') and ':' in hp:
            cands.append(('socks5' if proto=='socks5' else 'http', hp))
for proto in ('socks5','http'):
    txt = fetch(f'https://api.proxyscrape.com/v4/free-proxy-list/get?request=display_proxies&protocol={proto}&country=es&proxy_format=protocolipport&format=text')
    for line in txt.splitlines():
        line = line.strip()
        if '://' in line:
            hp = line.split('://',1)[1]
            if ':' in hp: cands.append((proto, hp))
cands = list(dict.fromkeys(cands))[:300]
print(f'CANDIDATES {len(cands)}', flush=True)

alive = []
with concurrent.futures.ThreadPoolExecutor(max_workers=40) as ex:
    for r in ex.map(phase1, cands):
        if r: alive.append(r)
print(f'ALIVE_ES {len(alive)}', flush=True)

results = []
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
    for r in ex.map(quality, alive):
        if r: results.append(r)
results.sort(key=lambda x: -x['score'])
with open('results.txt','w') as f:
    f.write(f'QUALITY REPORT: {len(results)} ES proxies graded (of {len(cands)} tested)\n')
    f.write('grade | proxy | exit | on-dinh | truyen-giua | exit-IP-so-luong | HTTPS | header | toc-do\n')
    for r in results:
        f.write(f"{r['grade']} ({r['score']}) | {r['proto']} {r['hp']} | {r['ip']} ({r['city']}) | {r['ok5']} | {r['med']}s | {r['exits']} | {'OK' if r['https'] else 'FAIL'} | {r['leak']} | {r['mbps']} Mbps\n")
print(open('results.txt').read())
