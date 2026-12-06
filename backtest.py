import time
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import crypto_signals as cs

DAYS = 40
WIN = 500
HOLD = 192
BIG = {"BTC", "ETH", "BNB", "SOL", "XRP", "DOGE", "ADA", "LINK"}


def fetch_all(coin):
    end = int(time.time() * 1000)
    t = end - DAYS * 24 * 3600 * 1000
    out = []
    while t < end:
        url = "https://data-api.binance.vision/api/v3/klines?symbol=%sUSDT&interval=15m&startTime=%d&limit=1000" % (coin, t)
        d = cs.http_get(url)
        if not d:
            break
        out += [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
        t = int(d[-1][0]) + 15 * 60 * 1000
        if len(d) < 1000:
            break
    return coin, out[:-1]


def h4_trend(c):
    b = {}
    for x in c:
        b.setdefault((x["t"].date(), x["t"].hour // 4), []).append(x)
    cl = [b[k][-1]["c"] for k in sorted(b) if len(b[k]) == 16]
    if len(cl) < 25:
        return 0
    ema = sum(cl[:21]) / 21
    kf = 2 / 22
    for p in cl[21:]:
        ema = p * kf + ema * (1 - kf)
    return 1 if cl[-1] > ema else -1


def candidates(coin, rows, btc_tr):
    out = []
    seen = set()
    for i in range(WIN, len(rows)):
        w = rows[i - WIN:i]
        cur = rows[i]
        a = cs.calc_atr(w)
        tr = cs.h1_trend(w)
        if tr == 0:
            continue
        if tr == 1:
            zs = cs.build_signals(coin, w, cur, a, False)
        else:
            zs = cs.build_signals(coin, cs.flip(w), cs.flip([cur])[0], a, True)
        for s in zs:
            if s["key"] in seen:
                continue
            seen.add(s["key"])
            s["i"] = i
            s["atr"] = a
            s["dv"] = 1 if s["dir"] == "BUY" else -1
            s["h4"] = h4_trend(w)
            s["btc"] = btc_tr.get(cur["t"], 0)
            out.append(s)
    return out


def make_tps(entry, r, buy):
    sg = 1 if buy else -1
    return [entry + sg * r * m for m in (1, 2, 3)]


def v_base(s, rows):
    return s["i"], s["entry"], s["sl"], s["tps"]


def v_confirm(s, rows):
    buy = s["dir"] == "BUY"
    entry = None
    k = None
    for k in range(s["i"] + 1, min(len(rows), s["i"] + 7)):
        x = rows[k]
        if buy:
            if x["c"] < s["lo"]:
                return None
            if x["c"] > s["hi"] and x["c"] > x["o"]:
                entry = x["c"]
                break
        else:
            if x["c"] > s["hi"]:
                return None
            if x["c"] < s["lo"] and x["c"] < x["o"]:
                entry = x["c"]
                break
    if entry is None:
        return None
    r = abs(entry - s["sl"])
    if r <= 0 or r > cs.MAX_R_ATR * s["atr"]:
        return None
    if (buy and entry <= s["sl"]) or ((not buy) and entry >= s["sl"]):
        return None
    return k, entry, s["sl"], make_tps(entry, r, buy)


def widen(fn, buf=0.6):
    def f(s, rows):
        res = fn(s, rows)
        if not res:
            return None
        k, entry, sl, tps = res
        buy = s["dir"] == "BUY"
        sl = (s["lo"] - buf * s["atr"]) if buy else (s["hi"] + buf * s["atr"])
        r = abs(entry - sl)
        if r <= 0 or r > cs.MAX_R_ATR * 1.3 * s["atr"]:
            return None
        if (buy and entry <= sl) or ((not buy) and entry >= sl):
            return None
        return k, entry, sl, make_tps(entry, r, buy)
    return f


def gate(fn, h4=False, btc=False, big=False):
    def f(s, rows):
        if h4 and s["h4"] != s["dv"]:
            return None
        if btc and s["coin"] != "BTC" and s["btc"] != s["dv"]:
            return None
        if big and s["coin"] not in BIG:
            return None
        return fn(s, rows)
    return f


VARIANTS = [
    ("۱ فعلی (پایه)", gate(v_base)),
    ("۲ ورود با تأیید", gate(v_confirm)),
    ("۳ پایه + روند ۴ساعته", gate(v_base, h4=True)),
    ("۴ پایه + فیلتر بیت‌کوین", gate(v_base, btc=True)),
    ("۵ تأیید + ۴ساعته + بیت‌کوین", gate(v_confirm, h4=True, btc=True)),
    ("۶ پایه + حد ضرر دورتر", gate(widen(v_base))),
    ("۷ گزینه ۵ + حد ضرر دورتر", gate(widen(v_confirm), h4=True, btc=True)),
    ("۸ پایه فقط ارزهای بزرگ", gate(v_base, big=True)),
]


def simulate(rows, k0, entry, sl, tps, buy, same_candle=False):
    if same_candle:
        x0 = rows[k0]
        if (x0["l"] <= sl) if buy else (x0["h"] >= sl):
            return 0, -1.0
    hits = 0
    end = k0 + 1 + HOLD
    if end > len(rows):
        return None
    for k in range(k0 + 1, end):
        x = rows[k]
        if (x["l"] <= sl) if buy else (x["h"] >= sl):
            return hits, (sum(range(1, hits + 1)) - (3 - hits)) / 3.0
        while hits < 3:
            if (buy and x["h"] >= tps[hits]) or ((not buy) and x["l"] <= tps[hits]):
                hits += 1
            else:
                break
        if hits == 3:
            return 3, 2.0
    r = abs(entry - sl)
    px = rows[end - 1]["c"]
    cr = ((px - entry) if buy else (entry - px)) / r
    return hits, (sum(range(1, hits + 1)) + (3 - hits) * max(-1.0, cr)) / 3.0


def summarize(res, mid):
    n = len(res)
    if n == 0:
        return None
    wins = sum(1 for _, h, r in res if h >= 1)
    tot = sum(r for _, h, r in res)
    pos = sum(r for _, h, r in res if r > 0)
    neg = -sum(r for _, h, r in res if r < 0)
    h1 = sum(r for t, h, r in res if t < mid)
    h2 = sum(r for t, h, r in res if t >= mid)
    return n, 100.0 * wins / n, tot / n, tot, (pos / neg if neg else 99.0), h1, h2


def main():
    coins = cs.COINS
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(fetch_all, coins))
    data = {c: r for c, r in data.items() if len(r) > WIN + 200}
    print("coins with data:", len(data))
    btc = data.get("BTC")
    btc_tr = {}
    if btc:
        for i in range(WIN, len(btc)):
            btc_tr[btc[i]["t"]] = cs.h1_trend(btc[i - WIN:i])
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        allc.append((c, rows, candidates(c, rows, btc_tr)))
        print(c, "signals:", len(allc[-1][2]), "t=%.0fs" % (time.time() - t0))
    times = sorted(r[i]["t"] for _, r, _ in allc for i in range(WIN, len(r), 50))
    mid = times[len(times) // 2]
    lines = []
    for name, fn in VARIANTS:
        res = []
        for c, rows, sigs in allc:
            for s in sigs:
                e = fn(s, rows)
                if not e:
                    continue
                k0, entry, sl, tps = e
                o = simulate(rows, k0, entry, sl, tps, s["dir"] == "BUY", k0 == s["i"])
                if o:
                    res.append((rows[k0]["t"], o[0], o[1]))
        sm = summarize(res, mid)
        if not sm:
            lines.append("%s: بدون معامله" % name)
            continue
        n, wr, avg, tot, pf, h1, h2 = sm
        lines.append("%s\n   %d معامله | TP1: %d٪ | میانگین هر معامله %+.2f | مجموع %+.1f | نیمه‌ی اول %+.1f، نیمه‌ی دوم %+.1f" % (
            name, n, round(wr), avg, tot, h1, h2))
        print(lines[-1])
    msg = ("🧪 نتیجه‌ی آزمایش استراتژی کریپتو (%d روز اخیر، %d ارز)\n"
           "اعداد بر حسب واحد ریسک است (۱ = اندازه‌ی حد ضرر). عدد مثبت‌تر بهتر.\n\n" % (DAYS - 5, len(data))
           + "\n".join(lines) +
           "\n\n⚠️ فقط یک دوره‌ی کوتاه بازار؛ قطعی نیست. کارمزد و لغزش حساب نشده.")
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش استراتژی خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
