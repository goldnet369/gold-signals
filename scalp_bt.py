import os, sys, json, time, random, math, urllib.parse, urllib.request, datetime as dt

DAYS = int(os.environ.get('DAYS') or 120)
OFF = int(os.environ.get('OFFSET') or 0)
SP = 0.30          # spread in USD
HOLD = 48          # max bars in trade (4h)
MINR, MAXR = 0.7, 4.0   # risk limits in ATR units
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


def get(url):
    for k in range(3):
        try:
            return urllib.request.urlopen(url, timeout=40).read().decode()
        except Exception as e:
            err = e
            time.sleep(5)
    raise err


def load(key, days):
    end = dt.datetime.now(UTC) - dt.timedelta(days=OFF)
    start = end - dt.timedelta(days=days)
    out = {}
    while True:
        q = urllib.parse.urlencode(dict(symbol='XAU/USD', interval='5min', outputsize=5000, timezone='UTC',
                                        end_date=end.strftime('%Y-%m-%d %H:%M:%S'), apikey=key))
        r = json.loads(get('https://api.twelvedata.com/time_series?' + q))
        if 'values' not in r:
            if out:
                break
            raise RuntimeError(str(r)[:300])
        old = None
        for v in r['values']:
            t = dt.datetime.strptime(v['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC)
            out[t] = (float(v['open']), float(v['high']), float(v['low']), float(v['close']))
            old = t if old is None or t < old else old
        if old is None or old <= start:
            break
        end = old - dt.timedelta(seconds=1)
        time.sleep(8)
    ts = sorted(t for t in out if t >= start)
    return ts, [out[t] for t in ts]


def synth(days):
    random.seed(5)
    t = dt.datetime(2026, 1, 1, tzinfo=UTC)
    ts, B, p = [], [], 2000.0
    for i in range(days * 288):
        o = p
        pts = [o]
        for _ in range(5):
            pts.append(pts[-1] + random.gauss(0, .5))
        p = pts[-1]
        ts.append(t + dt.timedelta(minutes=5 * i))
        B.append((o, max(pts) + .1, min(pts) - .1, p))
    return ts, B


def ema(x, n):
    k = 2.0 / (n + 1)
    out, e = [], x[0]
    for v in x:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def atr(B, n=14):
    out, a, pc = [], None, B[0][3]
    for o, h, l, c in B:
        tr = max(h - l, abs(h - pc), abs(l - pc))
        a = tr if a is None else (a * (n - 1) + tr) / n
        out.append(a)
        pc = c
    return out


def rsi(c, n=7):
    out = [50.0]
    ag = al = None
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        g, l = max(d, 0), max(-d, 0)
        if ag is None:
            ag, al = g, l
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
        out.append(100.0 if al == 0 else 100 - 100 / (1 + ag / al))
    return out


def h1_trend(ts, B):
    # trend of the last COMPLETED hour: +1 close>EMA50(H1), -1 otherwise
    hours, closes, last = [], [], None
    for t, b in zip(ts, B):
        h = t.replace(minute=0, second=0, microsecond=0)
        if h != last:
            hours.append(h)
            closes.append(b[3])
            last = h
        else:
            closes[-1] = b[3]
    e = ema(closes, 50)
    tr = {}
    for i in range(1, len(hours)):
        tr[hours[i]] = (1 if closes[i - 1] > e[i - 1] else -1) if i >= 55 else 0
    return [tr.get(t.replace(minute=0, second=0, microsecond=0), 0) for t in ts]


def trade(B, i, d, sl, rr, a):
    ent = B[i][0]
    risk = abs(ent - sl)
    if (d == 1 and sl >= ent) or (d == -1 and sl <= ent) or risk < MINR * a or risk > MAXR * a:
        return None
    tp = ent + d * risk * rr
    end = min(i + HOLD, len(B) - 1)
    ex = B[end][3]
    for k in range(i, end + 1):
        o, h, l, c = B[k]
        if k > i and ((d == 1 and o <= sl) or (d == -1 and o >= sl)):
            ex = o
            break
        hit_sl = l <= sl if d == 1 else h >= sl
        hit_tp = h >= tp if d == 1 else l <= tp
        if hit_sl:
            ex = sl
            break
        if hit_tp:
            ex = tp
            break
    return ((ex - ent) * d, risk, end)


def run(sigs, B, A):
    # sigs: list of (signal_bar_index, d, sl); entry = next bar open; one trade at a time
    res, busy = [], -1
    for si, d, sl in sorted(sigs):
        i = si + 1
        if i <= busy or i >= len(B) - 1:
            continue
        r = trade(B, i, d, sl, RR, A[si])
        if r:
            res.append((i, r[0], r[1]))
            busy = r[2]
    return res


def s1(ts, B, tr, A, E):
    out = []
    for i in range(210, len(B) - 2):
        o, h, l, c = B[i]
        if tr[i] == 1 and l <= E[i] and c > E[i] and c > o:
            out.append((i, 1, min(l, B[i - 1][2]) - .2 * A[i]))
        elif tr[i] == -1 and h >= E[i] and c < E[i] and c < o:
            out.append((i, -1, max(h, B[i - 1][1]) + .2 * A[i]))
    return out


def s2(ts, B, A, r0, r1, t1):
    out, days = [], {}
    for i, t in enumerate(ts):
        days.setdefault(t.date(), []).append(i)
    for dd, idx in days.items():
        rng = [i for i in idx if r0 <= ts[i].hour * 60 + ts[i].minute < r1]
        if len(rng) < 6:
            continue
        hi, lo = max(B[i][1] for i in rng), min(B[i][2] for i in rng)
        for i in idx:
            m = ts[i].hour * 60 + ts[i].minute
            if m < r1 or m >= t1:
                continue
            c = B[i][3]
            cap = 2.5 * A[i]
            if c > hi + .1 * A[i]:
                out.append((i, 1, max((hi + lo) / 2, c - cap)))
                break
            if c < lo - .1 * A[i]:
                out.append((i, -1, min((hi + lo) / 2, c + cap)))
                break
    return out


def s3(ts, B, tr, A, R, th):
    out = []
    for i in range(210, len(B) - 2):
        if not (7 <= ts[i].hour < 20):
            continue
        if tr[i] == 1 and R[i - 1] < th and R[i] >= th:
            out.append((i, 1, min(B[j][2] for j in (i, i - 1, i - 2)) - .1 * A[i]))
        elif tr[i] == -1 and R[i - 1] > 100 - th and R[i] <= 100 - th:
            out.append((i, -1, max(B[j][1] for j in (i, i - 1, i - 2)) + .1 * A[i]))
    return out


def st(res, sp):
    rs = [(g - sp) / r for _, g, r in res]
    n = len(rs)
    if n == 0:
        return 0, 0, 0, 0
    w = sum(x for x in rs if x > 0)
    l = -sum(x for x in rs if x <= 0)
    return n, 100 * sum(1 for x in rs if x > 0) // n, sum(rs) / n, (w / l if l > 0 else 9.99)


def main():
    if os.environ.get('SYNTH'):
        ts, B = synth(DAYS)
    else:
        ts, B = load(os.environ['TWELVE_KEY'], DAYS)
    if len(B) < 3000:
        send('داده‌ی کافی نیست: %d کندل' % len(B))
        return
    A, C = atr(B), [b[3] for b in B]
    tr, R7 = h1_trend(ts, B), rsi(C, 7)
    global RR
    rows, tested = [], 0
    for rr in (1.0, 1.5, 2.0):
        RR = rr
        for en in (20, 34):
            E = ema(C, en)
            rows.append(('EMA-pullback e%d' % en, rr, run(s1(ts, B, tr, A, E), B, A)))
        for nm, a, b, c in (('London-break', 0, 420, 660), ('NY-break', 720, 810, 1020)):
            rows.append((nm, rr, run(s2(ts, B, A, a, b, c), B, A)))
        for th in (20, 25, 30):
            rows.append(('RSI7 th%d' % th, rr, run(s3(ts, B, tr, A, R7, th), B, A)))
    out = ['بک‌تست اسکلپ طلا (XAU/USD ۵ دقیقه)', '%d کندل | %s تا %s | اسپرد %.2f$ (تست حساسیت با ۰٫۵۰)' % (
        len(B), ts[0].date(), ts[-1].date(), SP),
        'ورود: باز شدن کندل بعد از سیگنال | اگر SL و TP هم‌زمان: SL | حداکثر نگهداری ۴ ساعت',
        'ستون‌ها: n برد٪ میانگینR PF | R با اسپرد۰٫۵ | نیمه۱ نیمه۲',
        'کیفیت داده: روزها=%d | کندل آخر هفته=%d | کندل بدون حرکت=%d' % (
            len(set(t.date() for t in ts)), sum(1 for t in ts if t.weekday() >= 5), sum(1 for b in B if b[1] == b[2])), '']
    best = []
    for nm, rr, res in rows:
        n, w, m, pf = st(res, SP)
        m5 = st(res, .5)[2]
        h = len(res) // 2
        m1, m2 = st(res[:h], .5)[2], st(res[h:], .5)[2]
        ok = n >= 100 and m5 > .05 and m1 > 0 and m2 > 0 and pf > 1.15
        if ok:
            best.append((nm, rr))
        out.append('%s%s RR%.1f: n=%d %d%% %+.2fR PF%.2f | %+.2f | %+.2f %+.2f' % ('✅ ' if ok else '', nm, rr, n, w, m, pf, m5, m1, m2))
    out.append('')
    out.append('تعداد ترکیب‌های آزموده: %d (هرچه بیشتر، احتمال «شانسی خوب شدن» بیشتر)' % len(rows))
    if best:
        out.append('پاس‌شده‌ها (n≥100، میانگین با اسپرد۰٫۵ > +۰٫۰۵R، هر دو نیمه مثبت، PF>1.15): ' + ', '.join('%s RR%.1f' % b for b in best))
        out.append('این یعنی «ارزش ادامه‌ی آزمایش»، نه تضمین سود.')
    else:
        out.append('هیچ ترکیبی هر معیار را پاس نکرد؛ فعلاً اسکلپ اضافه نمی‌کنیم.')
    send('\n'.join(out))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        send('بک‌تست اسکلپ خطا داد: %s' % str(e)[:500])
        sys.exit(1)
