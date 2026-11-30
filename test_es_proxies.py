import socket, json, time, urllib.request, concurrent.futures

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
        return urllib.request.urlopen(req, timeout=25).read().decode('utf-8','ignore')
    except Exception:
        return ''

cands = []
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

TARGET_HOST = 'ip-api.com'
TARGET_PATH = '/json/?fields=query,countryCode,city'

def recv_exact(s, n):
    buf = b''
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk: raise IOError('eof')
        buf += chunk
    return buf

def parse_result(body, proto, hp, dt):
    try:
        d = json.loads(body)
        if d.get('countryCode') == 'ES':
            return (proto, hp, d.get('query'), d.get('city'), round(dt,1))
    except Exception:
        pass
    return None

def test_socks5(hp):
    h, p = hp.rsplit(':', 1)
    t0 = time.time()
    s = socket.create_connection((h, int(p)), timeout=8)
    s.settimeout(8)
    try:
        s.sendall(b'\x05\x01\x00')
        if recv_exact(s, 2) != b'\x05\x00': return None
        hb = TARGET_HOST.encode()
        s.sendall(b'\x05\x01\x00\x03' + bytes([len(hb)]) + hb + (80).to_bytes(2,'big'))
        rep = recv_exact(s, 4)
        if rep[1] != 0: return None
        atyp = rep[3]
        if atyp == 1: recv_exact(s, 4)
        elif atyp == 3: recv_exact(s, recv_exact(s,1)[0])
        elif atyp == 4: recv_exact(s, 16)
        recv_exact(s, 2)
        s.sendall(f'GET {TARGET_PATH} HTTP/1.0\r\nHost: {TARGET_HOST}\r\n\r\n'.encode())
        data = b''
        while b'\r\n\r\n' not in data:
            chunk = s.recv(4096)
            if not chunk: return None
            data += chunk
        body = data.split(b'\r\n\r\n',1)[1]
        while len(body) < 400:
            chunk = s.recv(4096)
            if not chunk: break
            body += chunk
        return parse_result(body.decode('utf-8','ignore'), 'socks5', hp, time.time()-t0)
    finally:
        s.close()

def test_http(hp):
    h, p = hp.rsplit(':', 1)
    t0 = time.time()
    s = socket.create_connection((h, int(p)), timeout=8)
    s.settimeout(8)
    try:
        s.sendall(f'GET http://{TARGET_HOST}{TARGET_PATH} HTTP/1.0\r\nHost: {TARGET_HOST}\r\n\r\n'.encode())
        data = b''
        while b'\r\n\r\n' not in data:
            chunk = s.recv(4096)
            if not chunk: return None
            data += chunk
        if not data.startswith(b'HTTP/1'):
            return None
        body = data.split(b'\r\n\r\n',1)[1]
        while len(body) < 400:
            chunk = s.recv(4096)
            if not chunk: break
            body += chunk
        return parse_result(body.decode('utf-8','ignore'), 'http', hp, time.time()-t0)
    finally:
        s.close()

def test(c):
    proto, hp = c
    try:
        return test_socks5(hp) if proto=='socks5' else test_http(hp)
    except Exception:
        return None

ok = []
with concurrent.futures.ThreadPoolExecutor(max_workers=40) as ex:
    for r in ex.map(test, cands):
        if r: ok.append(r)
ok.sort(key=lambda x: x[4])
with open('results.txt','w') as f:
    f.write(f'WORKING_ES {len(ok)} of {len(cands)} tested\n')
    for proto, hp, ip, city, dt in ok:
        f.write(f'{proto} {hp} -> {ip} ({city}) {dt}s\n')
print(open('results.txt').read())
