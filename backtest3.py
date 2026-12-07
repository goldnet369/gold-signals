import time, math
from concurrent.futures import ThreadPoolExecutor
import crypto_signals as cs

DAYS = 180
HOLD = 96          # bars (1h) a trade may stay open
FEE = 0.0008       # round-trip fee+slippage as fraction of price
SL_ATR = 1.5


def fetch_1h(coin):
    end = int(time.time() * 1000)
    t = end - DAYS * 24 * 3600 * 1000
    out = []
    while t < end:
        url = "https://data-api.binance.vision/api/v3/klines?symbol=%sUSDT&interval=1h&startTime=%d&limit=1000" % (coin, t)
        d = cs.http_get(url)
        if not d:
            break
        out += [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
        t = int(d[-1][0]) + 3600 * 1000
        if len(d) < 1000:
            break
    return coin, out[:-1]


# ---------- indicators (pure python) ----------
def ema(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    e = sum(vals[:n]) / n
    out[n - 1] = e
    k = 2 / (n + 1)
    for i in range(n, len(vals)):
        e = vals[i] * k + e * (1 - k)
        out[i] = e
    return out


def rma(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    e = sum(vals[:n]) / n
    out[n - 1] = e
    for i in range(n, len(vals)):
        e = (e * (n - 1) + vals[i]) / n
        out[i] = e
    return out


def atr_series(rows, n=14):
    tr = [rows[0]["h"] - rows[0]["l"]]
    for i in range(1, len(rows)):
        p = rows[i - 1]["c"]
        x = rows[i]
        tr.append(max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p)))
    return rma(tr, n), tr


def rsi_series(c, n=14):
    g = [0.0]
    l = [0.0]
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        g.append(max(d, 0))
        l.append(max(-d, 0))
    ag, al = rma(g, n), rma(l, n)
    out = [None] * len(c)
    for i in range(len(c)):
        if ag[i] is None:
            continue
        out[i] = 100.0 if al[i] == 0 else 100 - 100 / (1 + ag[i] / al[i])
    return out


def adx_series(rows, n=14):
    pdm, mdm = [0.0], [0.0]
    for i in range(1, len(rows)):
        up = rows[i]["h"] - rows[i - 1]["h"]
        dn = rows[i - 1]["l"] - rows[i]["l"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
    a, _ = atr_series(rows, n)
    ps, ms = rma(pdm, n), rma(mdm, n)
    dx = [None] * len(rows)
    for i in range(len(rows)):
        if a[i] in (None, 0) or ps[i] is None:
            continue
        pdi, mdi = 100 * ps[i] / a[i], 100 * ms[i] / a[i]
        dx[i] = 100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0
    first = next((i for i, v in enumerate(dx) if v is not None), None)
    out = [None] * len(rows)
    if first is None:
        return out
    seq = [v if v is not None else 0 for v in dx[first:]]
    r = rma(seq, n)
    for j, v in enumerate(r):
        out[first + j] = v
    return out


def bb(c, n=20, k=2.0):
    mid = [None] * len(c)
    up = [None] * len(c)
    lo = [None] * len(c)
    for i in range(n - 1, len(c)):
        w = c[i - n + 1:i + 1]
        m = sum(w) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in w) / n)
        mid[i], up[i], lo[i] = m, m + k * sd, m - k * sd
    return mid, up, lo


def supertrend(rows, n=10, mult=3.0):
    a, _ = atr_series(rows, n)
    dirs = [0] * len(rows)
    fu = fl = None
    d = 1
    for i in range(len(rows)):
        if a[i] is None:
            continue
        hl2 = (rows[i]["h"] + rows[i]["l"]) / 2
        bu, bl = hl2 + mult * a[i], hl2 - mult * a[i]
        if fu is None:
            fu, fl = bu, bl
        else:
            pc = rows[i - 1]["c"]
            fu = bu if (bu < fu or pc > fu) else fu
            fl = bl if (bl > fl or pc < fl) else fl
        c = rows[i]["c"]
        if d == 1 and c < fl:
            d = -1
        elif d == -1 and c > fu:
            d = 1
        dirs[i] = d
    return dirs


# ---------- strategies: return list of (index, dir) ----------
def strat_ema_cross(rows):
    c = [x["c"] for x in rows]
    e9, e21, e200 = ema(c, 9), ema(c, 21), ema(c, 200)
    adx = adx_series(rows)
    out = []
    for i in range(201, len(rows)):
        if None in (e9[i], e21[i], e200[i], e9[i - 1], e21[i - 1], adx[i]):
            continue
        if adx[i] < 20:
            continue
        if e9[i - 1] <= e21[i - 1] and e9[i] > e21[i] and c[i] > e200[i]:
            out.append((i, 1))
        if e9[i - 1] >= e21[i - 1] and e9[i] < e21[i] and c[i] < e200[i]:
            out.append((i, -1))
    return out


def strat_rsi_bb(rows):
    c = [x["c"] for x in rows]
    r = rsi_series(c)
    mid, up, lo = bb(c)
    adx = adx_series(rows)
    out = []
    for i in range(30, len(rows)):
        if None in (r[i], lo[i], adx[i]) or adx[i] > 25:
            continue
        if c[i] < lo[i] and r[i] < 30:
            out.append((i, 1))
        if c[i] > up[i] and r[i] > 70:
            out.append((i, -1))
    return out


def strat_supertrend(rows):
    c = [x["c"] for x in rows]
    d = supertrend(rows)
    e200 = ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        if e200[i] is None or d[i] == 0 or d[i - 1] == 0:
            continue
        if d[i] == 1 and d[i - 1] == -1 and c[i] > e200[i]:
            out.append((i, 1))
        if d[i] == -1 and d[i - 1] == 1 and c[i] < e200[i]:
            out.append((i, -1))
    return out


def strat_donchian(rows):
    c = [x["c"] for x in rows]
    e200 = ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        hh = max(x["h"] for x in rows[i - 20:i])
        ll = min(x["l"] for x in rows[i - 20:i])
        if c[i] > hh and c[i] > e200[i]:
            out.append((i, 1))
        if c[i] < ll and c[i] < e200[i]:
            out.append((i, -1))
    return out


def strat_macd(rows):
    c = [x["c"] for x in rows]
    e12, e26, e200 = ema(c, 12), ema(c, 26), ema(c, 200)
    macd = [None if (a is None or b is None) else a - b for a, b in zip(e12, e26)]
    first = next((i for i, v in enumerate(macd) if v is not None), None)
    sig = [None] * len(c)
    if first is not None:
        s = ema([v for v in macd[first:]], 9)
        for j, v in enumerate(s):
            sig[first + j] = v
    out = []
    for i in range(210, len(rows)):
        if None in (macd[i], sig[i], macd[i - 1], sig[i - 1], e200[i]):
            continue
        if macd[i - 1] <= sig[i - 1] and macd[i] > sig[i] and macd[i] < 0 and c[i] > e200[i]:
            out.append((i, 1))
        if macd[i - 1] >= sig[i - 1] and macd[i] < sig[i] and macd[i] > 0 and c[i] < e200[i]:
            out.append((i, -1))
    return out


def strat_pullback(rows):
    """EMA50 trend + RSI pullback (buy dips in uptrend, sell rallies in downtrend)."""
    c = [x["c"] for x in rows]
    e50, e200 = ema(c, 50), ema(c, 200)
    r = rsi_series(c)
    out = []
    for i in range(201, len(rows)):
        if None in (e50[i], e200[i], r[i], r[i - 1]):
            continue
        if e50[i] > e200[i] and c[i] > e200[i] and r[i - 1] < 40 <= r[i]:
            out.append((i, 1))
        if e50[i] < e200[i] and c[i] < e200[i] and r[i - 1] > 60 >= r[i]:
            out.append((i, -1))
    return out


STRATS = [
    ("۱ تقاطع EMA 9/21 + EMA200 + ADX", strat_ema_cross),
    ("۲ RSI + بولینگر (بازگشت به میانگین)", strat_rsi_bb),
    ("۳ سوپرترند + EMA200", strat_supertrend),
    ("۴ شکست دانچیان ۲۰ (روش لاک‌پشت‌ها)", strat_donchian),
    ("۵ MACD + EMA200", strat_macd),
    ("۶ پولبک RSI در روند", strat_pullback),
]


def simulate(rows, i, d, a):
    """Entry at next candle open; SL=SL_ATR*ATR; TP 1/2/3R in 3 equal parts; SL first in same candle."""
    if i + 1 >= len(rows):
        return None
    entry = rows[i + 1]["o"]
    r = SL_ATR * a
    buy = d == 1
    sl = entry - r if buy else entry + r
    tps = [entry + d * r * m for m in (1, 2, 3)]
    end = min(len(rows), i + 1 + HOLD)
    if i + 1 + HOLD > len(rows):
        return None
    hits = 0
    res = None
    for k in range(i + 1, end):
        x = rows[k]
        if (x["l"] <= sl) if buy else (x["h"] >= sl):
            res = (hits, (sum(range(1, hits + 1)) - (3 - hits)) / 3.0, k)
            break
        while hits < 3:
            if (buy and x["h"] >= tps[hits]) or ((not buy) and x["l"] <= tps[hits]):
                hits += 1
            else:
                break
        if hits == 3:
            res = (3, 2.0, k)
            break
    if res is None:
        px = rows[end - 1]["c"]
        cr = ((px - entry) if buy else (entry - px)) / r
        res = (hits, (sum(range(1, hits + 1)) + (3 - hits) * max(-1.0, cr)) / 3.0, end - 1)
    cost = FEE * entry / r
    return res[0], res[1] - cost, res[2]


def run_strategy(fn, data, atrs):
    res = []
    for coin, rows in data.items():
        a = atrs[coin]
        busy = -1
        for i, d in fn(rows):
            if i <= busy or a[i] is None:
                continue
            o = simulate(rows, i, d, a[i])
            if not o:
                continue
            busy = o[2]
            res.append((rows[i]["t"], o[0], o[1]))
    return res


def summarize(res, t1, t2):
    n = len(res)
    if n == 0:
        return None
    wins = sum(1 for _, h, r in res if r > 0)
    tot = sum(r for _, h, r in res)
    pos = sum(r for _, h, r in res if r > 0)
    neg = -sum(r for _, h, r in res if r < 0)
    a = sum(r for t, h, r in res if t < t1)
    b = sum(r for t, h, r in res if t1 <= t < t2)
    c = sum(r for t, h, r in res if t >= t2)
    return n, 100.0 * wins / n, tot / n, tot, (pos / neg if neg else 99.0), a, b, c


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(fetch_1h, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > 600}
    print("coins:", len(data))
    atrs = {c: atr_series(r)[0] for c, r in data.items()}
    ts = sorted(x["t"] for r in data.values() for x in r[::24])
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    lines = []
    for name, fn in STRATS:
        res = run_strategy(fn, data, atrs)
        sm = summarize(res, t1, t2)
        if not sm:
            lines.append("%s: بدون معامله" % name)
            continue
        n, wr, avg, tot, pf, a, b, c = sm
        lines.append("%s\n   %d معامله | برد %d٪ | میانگین %+.2f | مجموع %+.1f | ضریب سود %.2f\n   سه بخش زمانی: %+.1f / %+.1f / %+.1f" % (
            name, n, round(wr), avg, tot, pf, a, b, c))
        print(lines[-1])
    msg = ("🧪 آزمایش استراتژی‌های معروف ربات‌ها (کریپتو، تایم‌فریم ۱ ساعته، %d روز، %d ارز)\n"
           "اعداد بر حسب واحد ریسک (۱ = اندازه‌ی حد ضرر) و بعد از کم کردن کارمزد.\n"
           "«برد» = معامله‌هایی که در مجموع سود دادند. «سه بخش زمانی» باید هر سه مثبت باشد تا پایدار باشد.\n\n" % (DAYS, len(data))
           + "\n".join(lines) +
           "\n\n⚠️ بک‌تست قطعی نیست؛ فقط برای مقایسه است.")
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش سوم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
