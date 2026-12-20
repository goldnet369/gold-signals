import os, sys, json, time, bisect, urllib.parse, urllib.request, datetime as dt
from tgscrape import scrape, parse, valid, get

CH = os.environ.get('CHANNEL') or 'sushiafx'
DAYS = int(os.environ.get('DAYS') or 150)
SPREAD = 0.30
VALID_BARS = 288
HOLD_BARS = 864
UTC = dt.timezone.utc


def send(txt):
    print(txt)
    tok, chat = os.environ.get('REPORT_BALE_TOKEN'), os.environ.get('BALE_CHAT_ID')
    if not tok or not chat:
        return
    body = json.dumps({'chat_id': chat, 'text': txt[:4000]}).encode()
    req = urllib.request.Request('https://tapi.bale.ai/bot%s/sendMessage' % tok, data=body,
                                 headers={'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=30)
    except Exception as e:
        print('send failed', e)


def load_bars(key, start, end):
    out = {}
    while True:
        q = urllib.parse.urlencode(dict(symbol='XAU/USD', interval='5min', outputsize=5000, timezone='UTC',
                                        end_date=end.strftime('%Y-%m-%d %H:%M:%S'), apikey=key))
        r = json.loads(get('https://api.twelvedata.com/time_series?' + q))
        if 'values' not in r:
            if out:
                break
            raise RuntimeError(str(r)[:300])
        oldest = None
        for v in r['values']:
            t = dt.datetime.strptime(v['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC)
            out[t] = (float(v['open']), float(v['high']), float(v['low']), float(v['close']))
            oldest = t if oldest is None or t < oldest else oldest
        if oldest is None or oldest <= start:
            break
        end = oldest - dt.timedelta(seconds=1)
        time.sleep(8)
    ts = sorted(out)
    return ts, [out[t] for t in ts]


def simulate(g, ts, times, B):
    d, e, sl, tps, kind = g['d'], g['entry'], g['sl'], g['tps'], g['kind']
    i = bisect.bisect_left(times, ts)
    if i >= len(B):
        return None
    j = None
    if kind == 'MKT':
        j, ent = i, B[i][0]
    else:
        for k in range(i, min(i + VALID_BARS, len(B))):
            o, h, l, c = B[k]
            if kind == 'LIMIT':
                hit = l <= e if d == 1 else h >= e
                px = min(e, o) if d == 1 else max(e, o)
            else:
                hit = h >= e if d == 1 else l <= e
                px = max(e, o) if d == 1 else min(e, o)
            if hit:
                j, ent = k, px
                break
    if j is None:
        return 'nofill'
    risk = abs(ent - sl)
    if risk < 0.5:
        return 'nofill'
    end = min(j + HOLD_BARS, len(B) - 1)
    sl_i = None
    for k in range(j, end + 1):
        if (d == 1 and B[k][2] <= sl) or (d == -1 and B[k][1] >= sl):
            sl_i = k
            break
    prof = []
    for p in tps:
        t = None
        for k in range(j + 1, (sl_i if sl_i is not None else end) + 1):
            if (d == 1 and B[k][1] >= p) or (d == -1 and B[k][2] <= p):
                t = k
                break
        if t is not None and (sl_i is None or t < sl_i):
            prof.append(d * (p - ent))
        elif sl_i is not None:
            prof.append(d * (sl - ent))
        else:
            prof.append(d * (B[end][3] - ent))
    return dict(t=ts, risk=risk, prof=prof)


def model_r(f, kind):
    pr = f['prof']
    if kind == 'ladder':
        p = sum(pr) / len(pr)
    elif kind == 'tp1':
        p = pr[0]
    elif kind == 'tp3':
        p = pr[min(2, len(pr) - 1)]
    else:
        p = pr[-1]
    return (p - SPREAD) / f['risk']


def stats(rs):
    n = len(rs)
    if n == 0:
        return 'n=0'
    w = [r for r in rs if r > 0]
    l = [-r for r in rs if r <= 0]
    pf = sum(w) / sum(l) if l and sum(l) > 0 else float('inf')
    cum = peak = dd = 0.0
    streak = best = 0
    for r in rs:
        cum += r
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
        streak = streak + 1 if r <= 0 else 0
        best = max(best, streak)
    h = n // 2
    m1 = sum(rs[:h]) / max(h, 1)
    m2 = sum(rs[h:]) / max(n - h, 1)
    return 'n=%d برد=%d%% میانگین=%+.2fR جمع=%+.1fR PF=%.2f افت=%.1fR باخت‌پیاپی=%d | نیمه۱=%+.2f نیمه۲=%+.2f' % (
        n, 100 * len(w) // n, sum(rs) / n, sum(rs), pf, dd, best, m1, m2)


def main():
    rows, pages = scrape(CH, DAYS)
    if not rows:
        send('بک‌تست %s: پیامی خوانده نشد (صفحه‌ها: %d)' % (CH, pages))
        return
    first, last = rows[0][1], rows[-1][1]
    sigs, bad, gold = [], 0, 0
    for mid, ts, tx in rows:
        if 'XAU' in tx.upper() or 'GOLD' in tx.upper():
            gold += 1
        g = parse(tx)
        if g is None:
            continue
        if valid(g):
            sigs.append((ts, g))
        else:
            bad += 1
    head = 'بک‌تست کانال %s\nپیام‌ها: %d (%s تا %s)\nپیام طلا: %d | سیگنال معتبر: %d | سیگنال ناسازگار/غلط: %d' % (
        CH, len(rows), first.date(), last.date(), gold, len(sigs), bad)
    if len(sigs) < 5:
        sample = [tx[:150].replace('\n', ' ') for _, _, tx in rows if 'XAU' in tx.upper()][:3]
        send(head + '\nسیگنال کافی پیدا نشد. نمونه متن‌ها:\n' + '\n'.join(sample))
        return
    key = os.environ['TWELVE_KEY']
    start = sigs[0][0] - dt.timedelta(days=1)
    end = min(sigs[-1][0] + dt.timedelta(days=5), dt.datetime.now(UTC))
    times, B = load_bars(key, start, end)
    res, nofill = [], 0
    for ts, g in sigs:
        f = simulate(g, ts, times, B)
        if f is None:
            continue
        if f == 'nofill':
            nofill += 1
            continue
        res.append(f)
    out = [head, 'کندل ۵ دقیقه: %d | فعال نشده/بی‌ریسک: %d | معامله: %d' % (len(B), nofill, len(res)),
           'هزینه اسپرد: %.2f دلار' % SPREAD, 'اگر SL و TP در یک کندل بخورد، SL حساب می‌شود.']
    for kind, name in (('ladder', 'تقسیم مساوی روی همه TPها'), ('tp1', 'فقط TP1'), ('tp3', 'فقط TP3'), ('last', 'فقط آخرین TP')):
        out.append('%s: %s' % (name, stats([model_r(f, kind) for f in res])))
    send('\n'.join(out))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        send('بک‌تست %s خطا داد: %s' % (CH, str(e)[:500]))
        sys.exit(1)
