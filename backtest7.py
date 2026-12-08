import time, json, math, urllib.request
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import crypto_signals as cs
import backtest3 as b3

DAYS = 730
FEE_CRYPTO = 0.0008
FEE_GOLD = 0.0003
HOLD = 150
UTC = timezone.utc


# ---------------- data ----------------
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


def fetch_gold():
    for sym in ("XAUUSD=X", "GC=F"):
        try:
            url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=60m&range=730d" % sym
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
            r = d["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            rows = []
            for i, ts in enumerate(r["timestamp"]):
                o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
                if None in (o, h, l, c):
                    continue
                rows.append(cs.cd(ts, o, h, l, c))
            rows.sort(key=lambda x: x["t"])
            if len(rows) > 3000:
                print("gold source", sym, len(rows))
                return sym, rows[:-1]
        except Exception as e:
            print("gold fetch failed", sym, str(e)[:80])
    return None, []


def to_4h(rows):
    b = {}
    for x in rows:
        k = x["t"].replace(hour=(x["t"].hour // 4) * 4, minute=0, second=0)
        b.setdefault(k, []).append(x)
    out = []
    for k in sorted(b):
        g = b[k]
        if len(g) == 4:
            out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g),
                        "l": min(x["l"] for x in g), "c": g[-1]["c"]})
    return out


# ---------------- strategies: fn(rows) -> [(i, dir)] ----------------
def cross_up(a, b, i):
    return a[i - 1] <= b[i - 1] and a[i] > b[i]


def cross_dn(a, b, i):
    return a[i - 1] >= b[i - 1] and a[i] < b[i]


def s_ema921(rows):
    c = [x["c"] for x in rows]
    e9, e21, e200 = b3.ema(c, 9), b3.ema(c, 21), b3.ema(c, 200)
    adx = b3.adx_series(rows)
    out = []
    for i in range(201, len(rows)):
        if None in (e9[i], e21[i], e200[i], e9[i - 1], e21[i - 1], adx[i]) or adx[i] < 20:
            continue
        if cross_up(e9, e21, i) and c[i] > e200[i]:
            out.append((i, 1))
        if cross_dn(e9, e21, i) and c[i] < e200[i]:
            out.append((i, -1))
    return out


def s_golden(rows):
    c = [x["c"] for x in rows]
    e50, e200 = b3.ema(c, 50), b3.ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        if None in (e50[i], e200[i], e50[i - 1], e200[i - 1]):
            continue
        if cross_up(e50, e200, i):
            out.append((i, 1))
        if cross_dn(e50, e200, i):
            out.append((i, -1))
    return out


def s_super(rows):
    return b3.strat_supertrend(rows)


def s_don20(rows):
    return b3.strat_donchian(rows)


def s_don55(rows):
    out = []
    for i in range(56, len(rows)):
        hh = max(x["h"] for x in rows[i - 55:i])
        ll = min(x["l"] for x in rows[i - 55:i])
        if rows[i]["c"] > hh:
            out.append((i, 1))
        elif rows[i]["c"] < ll:
            out.append((i, -1))
    return out


def s_macd(rows):
    return b3.strat_macd(rows)


def s_rsi2(rows):
    c = [x["c"] for x in rows]
    r2 = b3.rsi_series(c, 2)
    e200 = b3.ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        if r2[i] is None or e200[i] is None:
            continue
        if c[i] > e200[i] and r2[i] < 10:
            out.append((i, 1))
        if c[i] < e200[i] and r2[i] > 90:
            out.append((i, -1))
    return out


def s_rsibb(rows):
    return b3.strat_rsi_bb(rows)


def s_squeeze(rows):
    c = [x["c"] for x in rows]
    mid, up, lo = b3.bb(c)
    bw = [None if mid[i] is None else (up[i] - lo[i]) / mid[i] for i in range(len(c))]
    e200 = b3.ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        if bw[i - 1] is None or e200[i] is None:
            continue
        w = [v for v in bw[i - 100:i] if v is not None]
        if len(w) < 80:
            continue
        thr = sorted(w)[len(w) // 5]
        if bw[i - 1] > thr:
            continue
        if c[i] > up[i] and c[i] > e200[i]:
            out.append((i, 1))
        if c[i] < lo[i] and c[i] < e200[i]:
            out.append((i, -1))
    return out


def s_rsipb(rows):
    return b3.strat_pullback(rows)


def s_ema21pb(rows):
    c = [x["c"] for x in rows]
    e21, e50, e200 = b3.ema(c, 21), b3.ema(c, 50), b3.ema(c, 200)
    out = []
    for i in range(201, len(rows)):
        if None in (e21[i], e50[i], e200[i]):
            continue
        x = rows[i]
        if e50[i] > e200[i] and e21[i] > e50[i] and x["l"] <= e21[i] and x["c"] > e21[i] and x["c"] > x["o"]:
            out.append((i, 1))
        if e50[i] < e200[i] and e21[i] < e50[i] and x["h"] >= e21[i] and x["c"] < e21[i] and x["c"] < x["o"]:
            out.append((i, -1))
    return out


def s_mom(rows):
    c = [x["c"] for x in rows]
    out = []
    for i in range(70, len(rows)):
        r60 = c[i] / c[i - 60] - 1
        r60p = c[i - 1] / c[i - 61] - 1
        r20 = c[i] / c[i - 20] - 1
        if r60 > 0 >= r60p and r20 > 0:
            out.append((i, 1))
        if r60 < 0 <= r60p and r20 < 0:
            out.append((i, -1))
    return out


def s_keltner(rows):
    c = [x["c"] for x in rows]
    e20, e200 = b3.ema(c, 20), b3.ema(c, 200)
    a, _ = b3.atr_series(rows, 10)
    out = []
    for i in range(201, len(rows)):
        if None in (e20[i], e200[i], a[i], e20[i - 1], a[i - 1]):
            continue
        if c[i] > e20[i] + 2 * a[i] and c[i - 1] <= e20[i - 1] + 2 * a[i - 1] and c[i] > e200[i]:
            out.append((i, 1))
        if c[i] < e20[i] - 2 * a[i] and c[i - 1] >= e20[i - 1] - 2 * a[i - 1] and c[i] < e200[i]:
            out.append((i, -1))
    return out


def s_ichi(rows):
    n = len(rows)

    def mid(i, k):
        w = rows[i - k + 1:i + 1]
        return (max(x["h"] for x in w) + min(x["l"] for x in w)) / 2
    out = []
    for i in range(80, n):
        j = i - 26
        spanA = (mid(j, 9) + mid(j, 26)) / 2
        spanB = mid(j, 52)
        top, bot = max(spanA, spanB), min(spanA, spanB)
        ten, kij = mid(i, 9), mid(i, 26)
        c, pc = rows[i]["c"], rows[i - 1]["c"]
        if c > top and pc <= top and ten > kij:
            out.append((i, 1))
        if c < bot and pc >= bot and ten < kij:
            out.append((i, -1))
    return out


def s_session(rows):
    """Range of the 07:00-08:59 UTC hours, first close beyond it in the next hours (1h bars only)."""
    out = []
    days = {}
    for i, x in enumerate(rows):
        days.setdefault(x["t"].date(), []).append(i)
    for d, idx in days.items():
        rg = [i for i in idx if rows[i]["t"].hour in (7, 8)]
        if len(rg) < 2:
            continue
        hi = max(rows[i]["h"] for i in rg)
        lo = min(rows[i]["l"] for i in rg)
        done = False
        for i in idx:
            if done or not (9 <= rows[i]["t"].hour <= 14):
                continue
            if rows[i]["c"] > hi:
                out.append((i, 1))
                done = True
            elif rows[i]["c"] < lo:
                out.append((i, -1))
                done = True
    out.sort()
    return out


STRATS = [
    ("EMA 9/21 + EMA200 + ADX", s_ema921),
    ("تقاطع طلایی EMA 50/200", s_golden),
    ("سوپرترند + EMA200", s_super),
    ("شکست دانچیان ۲۰ + EMA200", s_don20),
    ("شکست دانچیان ۵۵ (لاک‌پشت‌ها)", s_don55),
    ("MACD + EMA200", s_macd),
    ("RSI دوره‌ای ۲ (کانرز)", s_rsi2),
    ("RSI + بولینگر برگشتی", s_rsibb),
    ("شکست فشردگی بولینگر", s_squeeze),
    ("پولبک RSI در روند", s_rsipb),
    ("پولبک به EMA21", s_ema21pb),
    ("مومنتوم ۶۰ کندل", s_mom),
    ("شکست کلتنر", s_keltner),
    ("ابر ایچیموکو", s_ichi),
    ("شکست رنج صبح لندن", s_session),
]
EXITS = {
    "fix3": "حد ضرر ۱٫۵ATR، ۳ هدف ۱/۲/۳",
    "tp2": "حد ضرر ۱٫۵ATR، یک هدف ۲",
    "trail": "حد ضرر ۲ATR + تریلینگ ۳ATR",
}


def sim(rows, i, d, a, mode, fee):
    if i + 1 >= len(rows) or a is None:
        return None
    end = min(len(rows), i + 1 + HOLD)
    if i + 1 + HOLD > len(rows):
        return None
    entry = rows[i + 1]["o"]
    buy = d == 1
    risk = (2.0 if mode == "trail" else 1.5) * a
    sl = entry - d * risk
    cost = fee * entry / risk
    if mode == "trail":
        ext = entry
        for k in range(i + 1, end):
            x = rows[k]
            if (x["l"] <= sl) if buy else (x["h"] >= sl):
                return d * (sl - entry) / risk - cost, k
            ext = max(ext, x["h"]) if buy else min(ext, x["l"])
            ns = ext - d * 3 * a
            sl = max(sl, ns) if buy else min(sl, ns)
        px = rows[end - 1]["c"]
        return d * (px - entry) / risk - cost, end - 1
    tps = [1, 2, 3] if mode == "fix3" else [2]
    n = len(tps)
    hits = 0
    for k in range(i + 1, end):
        x = rows[k]
        if (x["l"] <= sl) if buy else (x["h"] >= sl):
            return (sum(tps[:hits]) - (n - hits)) / n - cost, k
        while hits < n:
            tp = entry + d * risk * tps[hits]
            if (buy and x["h"] >= tp) or ((not buy) and x["l"] <= tp):
                hits += 1
            else:
                break
        if hits == n:
            return sum(tps) / n - cost, k
    px = rows[end - 1]["c"]
    cr = d * (px - entry) / risk
    return (sum(tps[:hits]) + (n - hits) * max(-1.0, cr)) / n - cost, end - 1


def run(fn, data, atrs, mode, fee):
    res = []
    for coin, rows in data.items():
        a = atrs[coin]
        busy = -1
        for i, d in fn(rows):
            if i <= busy:
                continue
            o = sim(rows, i, d, a[i], mode, fee)
            if not o:
                continue
            busy = o[1]
            res.append((rows[i]["t"], o[0], coin))
    return res


def stat(res, t1, t2):
    n = len(res)
    if not n:
        return None
    tot = sum(r for _, r, _ in res)
    pos = sum(r for _, r, _ in res if r > 0)
    neg = -sum(r for _, r, _ in res if r < 0)
    th = [sum(r for t, r, _ in res if lo <= t < hi) for lo, hi in ((datetime.min.replace(tzinfo=UTC), t1), (t1, t2), (t2, datetime.max.replace(tzinfo=UTC)))]
    coins = {}
    for _, r, c in res:
        coins[c] = coins.get(c, 0) + r
    pc = 100 * sum(1 for v in coins.values() if v > 0) / len(coins)
    return {"n": n, "avg": tot / n, "tot": tot, "pf": pos / neg if neg else 99, "th": th,
            "win": round(100 * sum(1 for _, r, _ in res if r > 0) / n), "pc": round(pc)}


def study(label, data, fee, min_n, days):
    atrs = {c: b3.atr_series(r)[0] for c, r in data.items()}
    ts = sorted(x["t"] for r in data.values() for x in r[::24])
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    allr = []
    for tf in ("1h", "4h"):
        d = data if tf == "1h" else {c: to_4h(r) for c, r in data.items()}
        at = atrs if tf == "1h" else {c: b3.atr_series(r)[0] for c, r in d.items()}
        for name, fn in STRATS:
            if tf == "4h" and fn is s_session:
                continue
            for mode in EXITS:
                st = stat(run(fn, d, at, mode, fee), t1, t2)
                if st and st["n"] >= min_n:
                    allr.append((name, tf, mode, st))
        print(label, tf, "done", len(allr))
    good = [x for x in allr if x[3]["avg"] > 0 and all(v > 0 for v in x[3]["th"]) and x[3]["pf"] >= 1.1]
    good.sort(key=lambda x: x[3]["avg"], reverse=True)
    top = good[:6] if good else sorted(allr, key=lambda x: x[3]["avg"], reverse=True)[:5]
    lines = []
    for name, tf, mode, s in top:
        lines.append("%s | %s | %s\n   %d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f | ارزهای سودده %d٪\n   سه بخش زمانی: %+.1f / %+.1f / %+.1f" % (
            name, tf, EXITS[mode], s["n"], s["n"] / days, s["win"], s["avg"], s["pf"], s["pc"], *s["th"]))
    head = "✅ %d ترکیب از %d تا شرط «هر سه بخش مثبت و ضریب سود ≥ ۱٫۱» را گذراند." % (len(good), len(allr)) if good else \
        "❌ از %d ترکیب هیچ‌کدام شرط «هر سه بخش مثبت» را نگذراند. بهترین‌ها:" % len(allr)
    return "🧪 %s\n%s\n\n" % (label, head) + "\n\n".join(lines)


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(fetch_1h, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    print("coins:", len(data))
    msgs = []
    msgs.append(study("کریپتو (%d ارز، ۲ سال، با کارمزد)" % len(data), data, FEE_CRYPTO, 100, DAYS))
    sym, g = fetch_gold()
    if g:
        msgs.append(study("طلای فارکس %s (۲ سال، با هزینه)" % sym, {"XAU": g}, FEE_GOLD, 25, DAYS))
    else:
        msgs.append("⚠️ داده‌ی طلا از یاهو گرفته نشد؛ فقط کریپتو آزمایش شد.")
    for m in msgs:
        print(m)
        cs.send_report(m)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش هفتم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
