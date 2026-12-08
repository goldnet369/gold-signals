import time
import crypto_signals as cs
import backtest as bt
import backtest2 as b2
from concurrent.futures import ThreadPoolExecutor

bt.DAYS = 180
FEE = 0.0008
HOLD = 192


def find_zones(c, cur, a):
    """Same OB detection as the live bot, but the touch candle is not filtered by its close."""
    n = cs.SWING_N
    L = len(c)
    found = {}
    for s in range(L - n - 1, n - 1, -1):
        hs = c[s]["h"]
        if not all(c[j]["h"] < hs for j in range(s - n, s)):
            continue
        if not all(c[j]["h"] <= hs for j in range(s + 1, s + n + 1)):
            continue
        k = None
        for t in range(s + n + 1, min(L, s + n + 1 + cs.MAX_GAP)):
            if c[t]["c"] > hs:
                k = t
                break
        if k is None or k < L - cs.MAX_AGE:
            continue
        lw = min(range(s, k + 1), key=lambda t: c[t]["l"])
        j = None
        for t in range(lw, max(-1, lw - 4), -1):
            if c[t]["c"] < c[t]["o"]:
                j = t
                break
        if j is None or j in found:
            continue
        top = max(c[t]["h"] for t in range(lw, k + 1))
        if top - c[lw]["l"] < cs.IMPULSE_ATR * a:
            continue
        lo, hi = c[j]["l"], c[j]["h"]
        fresh = True
        for t in range(k + 1, L):
            if c[t]["c"] < lo or c[t]["l"] <= hi:
                fresh = False
                break
        if not fresh:
            continue
        if cur["l"] <= hi:
            found[j] = {"lo": lo, "hi": hi, "time": c[j]["t"]}
    return list(found.values())


def cands(coin, rows, btc_tr, btc_fast):
    out, seen = [], set()
    for i in range(bt.WIN, len(rows)):
        w = rows[i - bt.WIN:i]
        cur = rows[i]
        tr = cs.h1_trend(w)
        if tr == 0:
            continue
        a = cs.calc_atr(w)
        if tr == 1:
            zs = [(z, False) for z in find_zones(w, cur, a)]
        else:
            fw, fc = cs.flip(w), cs.flip([cur])[0]
            zs = [(z, True) for z in find_zones(fw, fc, a)]
        for z, fl in zs:
            key = (fl, z["time"])
            if key in seen:
                continue
            seen.add(key)
            lo, hi = (-z["hi"], -z["lo"]) if fl else (z["lo"], z["hi"])
            out.append({"coin": coin, "i": i, "dir": "SELL" if fl else "BUY", "dv": -1 if fl else 1,
                        "lo": lo, "hi": hi, "atr": a, "cur": cur, "h4": bt.h4_trend(w),
                        "btc": btc_tr.get(cur["t"], 0), "fast": b2.fast_trend(w)})
    return out


def entry_sl(s, emode, buf):
    buy = s["dir"] == "BUY"
    cur = s["cur"]
    if emode == "top":
        entry = s["hi"] if buy else s["lo"]
    else:
        entry = (s["hi"] + s["lo"]) / 2
        if (buy and cur["l"] > entry) or ((not buy) and cur["h"] < entry):
            return None
    sl = (s["lo"] - buf * s["atr"]) if buy else (s["hi"] + buf * s["atr"])
    r = abs(entry - sl)
    if r <= 0 or r > 5 * s["atr"]:
        return None
    return entry, sl, r


def sim(rows, k0, entry, sl, r, buy, mg):
    x0 = rows[k0]
    if (x0["l"] <= sl) if buy else (x0["h"] >= sl):
        return -1.0
    sg = 1 if buy else -1
    tps = {"M0": [1, 2, 3], "M1": [1, 2, 3], "M2": [1.5], "M3": [1, 2]}[mg]
    n = len(tps)
    be = mg in ("M1", "M3")
    cur_sl = sl
    hits = 0
    end = min(len(rows), k0 + 1 + HOLD)
    if k0 + 1 + HOLD > len(rows):
        return None
    for k in range(k0 + 1, end):
        x = rows[k]
        if (x["l"] <= cur_sl) if buy else (x["h"] >= cur_sl):
            got = sum(tps[:hits])
            if cur_sl == sl:
                return (got - (n - hits)) / n
            return got / n
        while hits < n:
            tp = entry + sg * r * tps[hits]
            if (buy and x["h"] >= tp) or ((not buy) and x["l"] <= tp):
                hits += 1
                if hits == 1 and be:
                    cur_sl = entry
            else:
                break
        if hits == n:
            return sum(tps) / n
    px = rows[end - 1]["c"]
    cr = sg * (px - entry) / r
    return (sum(tps[:hits]) + (n - hits) * max(-1.0, cr)) / n


GATES = {
    "G0 فقط روند ۱ساعته": lambda s: True,
    "G1 + ۴ساعته": lambda s: s["h4"] == s["dv"],
    "G2 + ۴ساعته + سریع": lambda s: s["h4"] == s["dv"] and s["fast"] == s["dv"],
    "G3 + ۴ساعته + بیت‌کوین": lambda s: s["h4"] == s["dv"] and (s["coin"] == "BTC" or s["btc"] == s["dv"]),
    "G4 همه‌ی فیلترها": lambda s: s["h4"] == s["dv"] and s["fast"] == s["dv"] and (s["coin"] == "BTC" or s["btc"] == s["dv"]),
}
MGN = {"M0": "۳ هدف ۱/۲/۳", "M1": "۳ هدف + ورود‌امن بعد TP1", "M2": "یک هدف ۱٫۵", "M3": "۲ هدف ۱/۲ + ورود‌امن"}
EN = {"top": "لبه‌ی ناحیه", "mid": "وسط ناحیه"}


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(bt.fetch_all, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > bt.WIN + 200}
    btc = data["BTC"]
    btc_tr, btc_fast = {}, {}
    for i in range(bt.WIN, len(btc)):
        btc_tr[btc[i]["t"]] = cs.h1_trend(btc[i - bt.WIN:i])
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        allc.append((c, rows, cands(c, rows, btc_tr, btc_fast)))
        print(c, len(allc[-1][2]), "t=%.0fs" % (time.time() - t0))
    days = bt.DAYS - 5
    times = sorted(rows[i]["t"] for _, rows, _ in allc for i in range(bt.WIN, len(rows), 50))
    cut = times[int(len(times) * 0.6)]
    results = []
    for gname, g in GATES.items():
        for em in EN:
            for buf in (0.25, 0.6):
                for mg in MGN:
                    res = []
                    for c, rows, sigs in allc:
                        for s in sigs:
                            if not g(s):
                                continue
                            e = entry_sl(s, em, buf)
                            if not e:
                                continue
                            entry, sl, r = e
                            o = sim(rows, s["i"], entry, sl, r, s["dir"] == "BUY", mg)
                            if o is None:
                                continue
                            res.append((rows[s["i"]]["t"], o - FEE * entry / r, c))
                    results.append(((gname, em, buf, mg), res))

    def stat(rs):
        n = len(rs)
        if not n:
            return 0, 0.0, 0.0, 0
        tot = sum(r for _, r, _ in rs)
        return n, tot / n, tot, round(100 * sum(1 for _, r, _ in rs if r > 0) / n)

    rows_out = []
    for k, res in results:
        a_ = [x for x in res if x[0] < cut]
        b_ = [x for x in res if x[0] >= cut]
        rows_out.append((k, stat(res), stat(a_), stat(b_), res))
    ok = [x for x in rows_out if x[1][0] / days >= 1.5]
    ok.sort(key=lambda x: x[2][1], reverse=True)
    lines = []
    for k, sall, sa, sb, res in ok[:6]:
        months = {}
        for t, r, _ in res:
            months[t.strftime("%y%m")] = months.get(t.strftime("%y%m"), 0) + r
        mt = " / ".join("%+.0f" % months[m] for m in sorted(months))
        lines.append("%s | ورود %s | حد ضرر %.2f ATR | %s\n   کل: %d معامله (روزی %.1f) برد %d٪ میانگین %+.2f\n   انتخاب‌شده روی ۶۰٪ اول: %+.2f | آزمون روی ۴۰٪ آخر: %+.2f (%d معامله)\n   ماهانه: %s" % (
            k[0], EN[k[1]], k[2], MGN[k[3]], sall[0], sall[0] / days, sall[3], sall[1], sa[1], sb[1], sb[0], mt))
    best = ok[0] if ok else None
    gold_line = ""
    if best:
        gr = [x for x in best[4] if x[2] in ("PAXG", "XAUT")]
        s = stat(gr)
        gold_line = "\n\n🥇 همان بهترین تنظیم فقط روی طلای دیجیتال (PAXG/XAUT): %d معامله، میانگین %+.2f، مجموع %+.1f" % (s[0], s[1], s[2])
    msg = ("🧪 آزمایش ورود روی ناحیه Order Block (%d روز، %d ارز، با کارمزد)\n"
           "ورود مستقیم روی ناحیه بدون منتظرماندن برای برگشت. اعداد بر حسب واحد ریسک.\n"
           "فقط ترکیب‌هایی که حداقل روزی ۱٫۵ سیگنال دارند.\n\n" % (days, len(data))
           + ("\n\n".join(lines) if lines else "هیچ ترکیبی به ۱٫۵ سیگنال در روز نرسید.") + gold_line +
           "\n\n⚠️ اگر عدد «۴۰٪ آخر» منفی بود یعنی احتمالاً جور شدن با داده است.")
    print(msg)
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش ششم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
