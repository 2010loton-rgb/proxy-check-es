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
cands = [('http','195.114.209.50:80'),('http','185.174.80.7:3128'),('http','37.59.138.176:8080'),('http','90.161.220.67:3128')] + [c for c in cands if c[1] not in ('195.114.209.50:80','185.174.80.7:3128','37.59.138.176:8080','90.161.220.67:3128')]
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

import ssl
def test_connect_https(hp):
    # HTTP proxy: CONNECT tunnel + TLS + GET https geo endpoint (duong KKB thuc su dung)
    h, p = hp.rsplit(':', 1)
    s = socket.create_connection((h, int(p)), timeout=8)
    s.settimeout(10)
    try:
        s.sendall(b'CONNECT ip-api.com:443 HTTP/1.1\r\nHost: ip-api.com:443\r\n\r\n')
        data = b''
        while b'\r\n\r\n' not in data:
            chunk = s.recv(4096)
            if not chunk: return False
            data += chunk
        if b' 200' not in data.split(b'\r\n',1)[0]: return False
        ctx = ssl.create_default_context()
        ss = ctx.wrap_socket(s, server_hostname='ip-api.com')
        ss.sendall(b'GET /json/?fields=query,countryCode HTTP/1.0\r\nHost: ip-api.com\r\n\r\n')
        body = b''
        while len(body) < 2000:
            chunk = ss.recv(4096)
            if not chunk: break
            body += chunk
        return b'"countryCode": "ES"' in body or b'"countryCode":"ES"' in body
    except Exception:
        return False
    finally:
        try: s.close()
        except Exception: pass

def test(c):
    proto, hp = c
    try:
        r = test_socks5(hp) if proto=='socks5' else test_http(hp)
        if r and proto == 'http':
            https_ok = test_connect_https(hp)
            return r + (('HTTPS-OK' if https_ok else 'HTTPS-FAIL'),)
        return r
    except Exception:
        return None

ok = []
with concurrent.futures.ThreadPoolExecutor(max_workers=40) as ex:
    for r in ex.map(test, cands):
        if r: ok.append(r)
ok.sort(key=lambda x: x[4])
with open('results.txt','w') as f:
    f.write(f'WORKING_ES {len(ok)} of {len(cands)} tested\n')
    for row in ok:
        proto, hp, ip, city, dt = row[:5]
        extra = row[5] if len(row) > 5 else ''
        f.write(f'{proto} {hp} -> {ip} ({city}) {dt}s {extra}\n')
print(open('results.txt').read())
