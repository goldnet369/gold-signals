import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7
import backtest11 as b11
from concurrent.futures import ThreadPoolExecutor

SL_MULT = 2
HOLDS = (6, 12)
TPS = [1.0, 2.0, 3.0]
SESSIONS = {0: "بازشدن توکیو", 7: "بازشدن لندن", 8: "بازشدن لندن", 13: "بازشدن نیویورک", 14: "بازشدن نیویورک",
            15: "بسته‌شدن لندن (تقریبی)", 16: "بسته‌شدن لندن", 20: "بسته‌شدن نیویورک (تقریبی)", 21: "بسته‌شدن نیویورک"}


def tehran(h):
    m = (h + 1) * 60 + 210      # سیگنال یک ساعت بعد از شروع کندل صادر می‌شود
    return "%02d:%02d" % ((m // 60) % 24, m % 60)


def prep(rows):
    c = [x["c"] for x in rows]
    return {"rows": rows, "at": b3.atr_series(rows)[0], "e1200": b11.ema(c, 1200), "e200": b11.ema(c, 200), "c": c}


def run(assets, weekday_only, hold, against, ruleid):
    out = {}
    for h in range(24):
        res = []
        for name, p in assets.items():
            rows, at, c = p["rows"], p["at"], p["c"]
            e = p["e1200"] if ruleid == "1200" else p["e200"]
            for i in range(1250, len(rows) - hold - 2):
                x = rows[i]
                if x["t"].hour != h:
                    continue
                if weekday_only and x["t"].weekday() >= 5:
                    continue
                d = 1 if c[i] > e[i] else -1
                if against:
                    d = -d
                r = b11.trade(rows, i, d, at[i], SL_MULT, hold, TPS, b7.FEE_GOLD if weekday_only else b7.FEE_CRYPTO)
                if r is not None:
                    res.append((x["t"], r))
        if len(res) >= 100:
            res.sort(key=lambda z: z[0])
            ts = [t for t, _ in res]
            t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
            n = len(res)
            tot = sum(r for _, r in res)
            pos = sum(r for _, r in res if r > 0)
            neg = -sum(r for _, r in res if r < 0)
            th = [sum(r for t, r in res if (lo is None or lo <= t) and (hi is None or t < hi)) for lo, hi in ((None, t1), (t1, t2), (t2, None))]
            out[h] = {"n": n, "avg": tot / n, "pf": pos / neg if neg else 99, "th": th,
                      "win": round(100 * sum(1 for _, r in res if r > 0) / n)}
    return out


def report(label, assets, weekday_only):
    lines = ["📌 %s" % label]
    cand = []
    for ruleid, rn in (("1200", "روند بلندمدت"), ("200", "روند EMA200")):
        for against in (False, True):
            for hold in HOLDS:
                st = run(assets, weekday_only, hold, against, ruleid)
                if not st:
                    continue
                avg_all = sum(s["avg"] for s in st.values()) / len(st)
                posh = sum(1 for s in st.values() if s["avg"] > 0)
                lines.append("%s | %s | نگه‌داری %d ساعت: میانگین همه‌ی ساعت‌ها %+.2f | ساعت‌های سودده %d از %d" % (
                    rn, "برعکس روند" if against else "هم‌جهت روند", hold, avg_all, posh, len(st)))
                for h, s in st.items():
                    if s["avg"] > 0 and all(v > 0 for v in s["th"]) and s["pf"] >= 1.15:
                        cand.append((s["avg"], h, rn, against, hold, s))
    cand.sort(reverse=True)
    out = ["\n".join(lines)]
    sess = [x for x in cand if x[1] in SESSIONS]
    t = ["✅ %d ترکیب (ساعت + جهت + مدت) شرط «هر سه بخش مثبت، ضریب سود ≥ ۱٫۱۵» را گذراند." % len(cand)]
    for title, lst in (("🏆 بهترین‌ها در کل:", cand[:5]), ("🕐 بهترین‌ها فقط در ساعت‌های باز/بسته شدن بازارها:", sess[:5])):
        t.append(title)
        if not lst:
            t.append("   هیچ‌کدام")
        for avg, h, rn, against, hold, s in lst:
            t.append("ساعت %s تهران%s | %s %s | %d ساعت\n   %d معامله | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
                tehran(h), (" (%s)" % SESSIONS[h]) if h in SESSIONS else "", rn,
                "برعکس روند" if against else "هم‌جهت روند", hold, s["n"], s["win"], s["avg"], s["pf"], *s["th"]))
    out.append("\n".join(t))
    return out


def main():
    msgs = ["🧪 آزمایش «ورود سر ساعت باز/بسته شدن بازارها» (۲ سال، با هزینه)\n"
            "هر ساعت از شبانه‌روز جدا، یک معامله در روز، حد ضرر ۲ATR، سه هدف ۱/۲/۳، بسته شدن بعد از ۶ یا ۱۲ ساعت.\n"
            "هم‌جهت با روند و برعکس روند. ساعت‌ها به وقت تهران (لحظه‌ی صدور سیگنال)."]
    sym, g = b7.fetch_gold()
    if g:
        msgs += report("طلای فارکس %s (دوشنبه تا جمعه)" % sym, {"XAU": prep(g)}, True)
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    if data:
        msgs += report("کریپتو (%d ارز)" % len(data), {c: prep(r) for c, r in data.items()}, False)
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش سیزدهم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
