import re, html, time, urllib.request, datetime as dt

UA = {'User-Agent': 'Mozilla/5.0'}
NUM = r'(\d{3,5}(?:\.\d+)?)'


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')


def clean(s):
    s = re.sub(r'<br\s*/?>', '\n', s)
    s = re.sub(r'<[^>]+>', '', s)
    return html.unescape(s)


def scrape(ch, days, maxpages=150):
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    msgs = {}
    before = None
    pages = 0
    for _ in range(maxpages):
        url = 'https://t.me/s/%s' % ch + ('?before=%d' % before if before else '')
        h = get(url)
        pages += 1
        ids = []
        for p in h.split('tgme_widget_message_wrap')[1:]:
            m = re.search(r'data-post="[^"/]+/(\d+)"', p)
            if not m:
                continue
            mid = int(m.group(1))
            ids.append(mid)
            t = re.search(r'<time[^>]*datetime="([^"]+)"', p)
            x = re.search(r'js-message_text"[^>]*>(.*?)</div>', p, re.S)
            if not t or not x:
                continue
            ts = dt.datetime.fromisoformat(t.group(1)).astimezone(dt.timezone.utc)
            msgs[mid] = (ts, clean(x.group(1)))
        if not ids:
            break
        before = min(ids)
        if msgs and min(v[0] for v in msgs.values()) < cutoff:
            break
        time.sleep(1.2)
    rows = sorted(((i, v[0], v[1]) for i, v in msgs.items()), key=lambda r: r[0])
    return rows, pages


def parse(text):
    u = text.upper().replace(',', '')
    if 'XAU' not in u and 'GOLD' not in u:
        return None
    m = re.search(r'\b(BUY|SELL)\b\s*(LIMIT|STOP)?[^0-9]{0,15}' + NUM, u)
    if not m:
        return None
    s = re.search(r'(?:\bSL\b|STOP\s*LOSS)[^0-9]{0,10}' + NUM, u)
    tps = [float(x[1]) for x in re.findall(r'\bTP\s*(?:(\d{1,2})(?![\d.]))?[^0-9]{0,8}' + NUM, u)]
    if not s or not tps:
        return None
    return dict(d=1 if m.group(1) == 'BUY' else -1, kind=m.group(2) or 'MKT',
                entry=float(m.group(3)), sl=float(s.group(1)), tps=tps)


def valid(g):
    e, sl, d = g['entry'], g['sl'], g['d']
    if not (500 < e < 20000) or abs(e - sl) < 0.5:
        return False
    if d == 1:
        return sl < e and all(t > e for t in g['tps'])
    return sl > e and all(t < e for t in g['tps'])
