import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7

FEE = b7.FEE_GOLD
ENTRY_H = 19      # کندل ۱۹:۰۰ UTC بسته می‌شود = ۲۳:۳۰ تهران؛ ورود در بازشدن کندل ۲۰:۰۰ UTC
SLS = (2, 3, 4, 6)
HOLDS = (4, 8, 12, 16)
MODES = {"tp1": ([1.0], "یک هدف ۱R"), "tp2": ([2.0], "یک هدف ۲R"),
         "fix3": ([1.0, 2.0, 3.0], "سه هدف ۱/۲/۳ (یک‌سوم هر کدام)")}


def ema(vals, n):
    k = 2.0 / (n + 1)
    out = []
    e = None
    for v in vals:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


def trade(rows, i, d, a, sl_mult, hold, tps, fee):
    if i + 1 + hold >= len(rows) or not a:
        return None
    entry = rows[i + 1]["o"]
    risk = sl_mult * a
    sl = entry - d * risk
    cost = fee * entry / risk
    n = len(tps)
    hits = 0
    for k in range(i + 1, i + 1 + hold):
        x = rows[k]
        if (x["l"] <= sl) if d == 1 else (x["h"] >= sl):
            return (sum(tps[:hits]) - (n - hits)) / n - cost
        while hits < n:
            tp = entry + d * risk * tps[hits]
            if (d == 1 and x["h"] >= tp) or (d == -1 and x["l"] <= tp):
                hits += 1
            else:
                break
        if hits == n:
            return sum(tps) / n - cost
    px = rows[i + hold]["c"]
    cr = d * (px - entry) / risk
    return (sum(tps[:hits]) + (n - hits) * cr) / n - cost


def tehran_time(h):
    m = h * 60 + 210
    return "%02d:%02d" % ((m // 60) % 24, m % 60)


def main():
    sym, rows = b7.fetch_gold()
    if not rows:
        cs.send_report("⚠️ داده‌ی طلا گرفته نشد")
        return
    days = (rows[-1]["t"] - rows[0]["t"]).days or 1
    at = b3.atr_series(rows)[0]
    c = [x["c"] for x in rows]
    e200, e1200 = ema(c, 200), ema(c, 1200)
    rules = {
        "روند EMA200": lambda i: 1 if c[i] > e200[i] else -1,
        "روند بلندمدت EMA1200": lambda i: 1 if c[i] > e1200[i] else -1,
        "مومنتوم ۲۰ روز": lambda i: (1 if c[i] > c[i - 480] else -1) if i >= 480 else 0,
    }
    ts = [x["t"] for x in rows]
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    idx = [i for i in range(1250, len(rows) - 30) if rows[i]["t"].hour == ENTRY_H and rows[i]["t"].weekday() < 5]
    out = []
    for rname, rf in rules.items():
        for sl_mult in SLS:
            for hold in HOLDS:
                for mk, (tps, mname) in MODES.items():
                    res = []
                    for i in idx:
                        d = rf(i)
                        if not d:
                            continue
                        r = trade(rows, i, d, at[i], sl_mult, hold, tps, FEE)
                        if r is not None:
                            res.append((rows[i]["t"], r))
                    if len(res) < 100:
                        continue
                    n = len(res)
                    tot = sum(r for _, r in res)
                    pos = sum(r for _, r in res if r > 0)
                    neg = -sum(r for _, r in res if r < 0)
                    th = [sum(r for t, r in res if lo <= t < hi) for lo, hi in
                          ((ts[0], t1), (t1, t2), (t2, ts[-1].replace(year=ts[-1].year + 1)))]
                    win = round(100 * sum(1 for _, r in res if r > 0) / n)
                    out.append({"rule": rname, "sl": sl_mult, "hold": hold, "mode": mname, "n": n,
                                "avg": tot / n, "pf": pos / neg if neg else 99, "th": th, "win": win})
    good = [x for x in out if x["avg"] > 0 and all(v > 0 for v in x["th"]) and x["pf"] >= 1.1]
    good.sort(key=lambda x: x["avg"], reverse=True)
    allavg = sum(x["avg"] for x in out) / len(out) if out else 0
    pos_share = round(100 * sum(1 for x in out if x["avg"] > 0) / len(out)) if out else 0
    head = ("🧪 آزمایش «معامله‌ی شبانه‌ی ۲۳:۳۰ تهران، بسته شدن همان شب/صبح»\n"
            "(%s، %d روز، با هزینه). هر شب کاری یک معامله، حداکثر زمان نگه‌داشتن ۴ تا ۱۶ ساعت، بعد با قیمت بازار بسته می‌شود.\n"
            "%d ترکیب آزمایش شد. میانگین همه‌ی ترکیب‌ها: %+.2f | سودده: %d٪ ترکیب‌ها\n"
            "✅ %d ترکیب شرط «هر سه بخش مثبت، ضریب سود ≥ ۱٫۱» را گذراند." % (sym, days, len(out), allavg, pos_share, len(good)))
    lines = [head]
    for x in good[:6]:
        lines.append("%s | حد ضرر %dATR (ساعتی) | حداکثر %d ساعت | %s\n   %d معامله | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
            x["rule"], x["sl"], x["hold"], x["mode"], x["n"], x["win"], x["avg"], x["pf"], *x["th"]))
    if not good:
        best = sorted(out, key=lambda x: x["avg"], reverse=True)[:3]
        lines.append("❌ هیچ ترکیبی نگذراند. بهترین‌ها:")
        for x in best:
            lines.append("%s | حد ضرر %dATR | %d ساعت | %s\n   %d معامله | میانگین %+.2f | سه بخش: %+.1f / %+.1f / %+.1f" % (
                x["rule"], x["sl"], x["hold"], x["mode"], x["n"], x["avg"], *x["th"]))
    msg = "\n\n".join(lines)
    print(msg)
    cs.send_report(msg[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش یازدهم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
