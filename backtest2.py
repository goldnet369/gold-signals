import time
import crypto_signals as cs
import backtest as bt
from concurrent.futures import ThreadPoolExecutor


def ema_series(vals, n):
    if len(vals) < n:
        return []
    e = sum(vals[:n]) / n
    k = 2 / (n + 1)
    out = [e]
    for p in vals[n:]:
        e = p * k + e * (1 - k)
        out.append(e)
    return out


def fast_trend(c):
    """Faster H1 trend: price vs EMA50, EMA21 vs EMA50, and EMA50 slope over last 6 hours."""
    b = {}
    for x in c:
        b.setdefault(x["t"].replace(minute=0, second=0), []).append(x)
    hs = [b[k][-1]["c"] for k in sorted(b) if len(b[k]) == 4]
    e50 = ema_series(hs, 50)
    e21 = ema_series(hs, 21)
    if len(e50) < 8:
        return 0
    p = hs[-1]
    a50, a21 = e50[-1], e21[-1]
    slope = a50 - e50[-7]
    if p > a50 and a21 > a50 and slope > 0:
        return 1
    if p < a50 and a21 < a50 and slope < 0:
        return -1
    return 0


def candidates2(coin, rows, btc_tr, btc_fast):
    out = []
    seen = set()
    for i in range(bt.WIN, len(rows)):
        w = rows[i - bt.WIN:i]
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
            s["h4"] = bt.h4_trend(w)
            s["btc"] = btc_tr.get(cur["t"], 0)
            s["btcf"] = btc_fast.get(cur["t"], 0)
            s["fast"] = fast_trend(w)
            s["zw"] = (s["hi"] - s["lo"]) / a
            s["cur"] = cur
            out.append(s)
    return out


def v_reject(s, rows):
    """Entry on the touch candle itself if it closes back out of the zone in signal direction."""
    cur = s["cur"]
    buy = s["dir"] == "BUY"
    if buy and not (cur["c"] > s["hi"] and cur["c"] > cur["o"]):
        return None
    if (not buy) and not (cur["c"] < s["lo"] and cur["c"] < cur["o"]):
        return None
    entry = cur["c"]
    r = abs(entry - s["sl"])
    if r <= 0 or r > cs.MAX_R_ATR * s["atr"]:
        return None
    return s["i"], entry, s["sl"], bt.make_tps(entry, r, buy)


def gate2(fn, fast=False, tight=None, btcf=False):
    def f(s, rows):
        if s["h4"] != s["dv"] or (s["coin"] != "BTC" and s["btc"] != s["dv"]):
            return None
        if fast and s["fast"] != s["dv"]:
            return None
        if btcf and s["coin"] != "BTC" and s["btcf"] != s["dv"]:
            return None
        if tight is not None and s["zw"] > tight:
            return None
        return fn(s, rows)
    return f


cur_live = bt.widen(bt.v_confirm)
rej = bt.widen(v_reject)

VARIANTS = [
    ("A فعلی (تأیید+۴ساعته+بیت‌کوین+SL دورتر)", gate2(cur_live)),
    ("B + روند سریع‌تر ۱ساعته", gate2(cur_live, fast=True)),
    ("C + ناحیه‌ی باریک (≤1 ATR)", gate2(cur_live, tight=1.0)),
    ("D + روند سریع + ناحیه‌ی باریک", gate2(cur_live, fast=True, tight=1.0)),
    ("E + روند سریع + بیت‌کوین سریع", gate2(cur_live, fast=True, btcf=True)),
    ("F ورود در خود ناحیه (رد شدن) + سریع", gate2(rej, fast=True)),
    ("G ورود در ناحیه + سریع + باریک", gate2(rej, fast=True, tight=1.0)),
    ("H ورود در ناحیه + سریع + باریک + بیت‌کوین سریع", gate2(rej, fast=True, tight=1.0, btcf=True)),
]


def main():
    coins = cs.COINS
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(bt.fetch_all, coins))
    data = {c: r for c, r in data.items() if len(r) > bt.WIN + 200}
    print("coins with data:", len(data))
    btc = data.get("BTC")
    btc_tr, btc_fast = {}, {}
    if btc:
        for i in range(bt.WIN, len(btc)):
            w = btc[i - bt.WIN:i]
            btc_tr[btc[i]["t"]] = cs.h1_trend(w)
            btc_fast[btc[i]["t"]] = fast_trend(w)
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        allc.append((c, rows, candidates2(c, rows, btc_tr, btc_fast)))
        print(c, "signals:", len(allc[-1][2]), "t=%.0fs" % (time.time() - t0))
    times = sorted(r[i]["t"] for _, r, _ in allc for i in range(bt.WIN, len(r), 50))
    mid = times[len(times) // 2]
    days = bt.DAYS - 5
    lines = []
    for name, fn in VARIANTS:
        res = []
        for c, rows, sigs in allc:
            for s in sigs:
                e = fn(s, rows)
                if not e:
                    continue
                k0, entry, sl, tps = e
                o = bt.simulate(rows, k0, entry, sl, tps, s["dir"] == "BUY", k0 == s["i"])
                if o:
                    res.append((rows[k0]["t"], o[0], o[1]))
        sm = bt.summarize(res, mid)
        if not sm:
            lines.append("%s: بدون معامله" % name)
            continue
        n, wr, avg, tot, pf, h1, h2 = sm
        lines.append("%s\n   %d معامله (روزی %.1f) | TP1: %d٪ | میانگین %+.2f | مجموع %+.1f | نیمه‌ی اول %+.1f، دوم %+.1f" % (
            name, n, n / days, round(wr), avg, tot, h1, h2))
        print(lines[-1])
    msg = ("🧪 آزمایش دوم کریپتو: دقت جهت و ناحیه (%d روز، %d ارز)\n"
           "اعداد بر حسب واحد ریسک. عدد مثبت‌تر و پایدارتر در هر دو نیمه بهتر.\n\n" % (days, len(data))
           + "\n".join(lines) +
           "\n\n⚠️ دوره‌ی کوتاه؛ قطعی نیست. کارمزد حساب نشده.")
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش دوم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
