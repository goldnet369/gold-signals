import crypto_signals as cs
import backtest7 as b7
import backtest15 as b15
import backtest16 as b16
import sigs15 as sg
from concurrent.futures import ThreadPoolExecutor

LARGE = ["BNB", "XRP", "DOGE", "ADA", "LINK", "AVAX"]
UNIVERSES = [
    ("A) فقط ۴ ارز اصلی (خرید و فروش)", None),
    ("B) ۴ ارز اصلی (خرید و فروش) + ۶ ارز بزرگ فقط فروش", LARGE),
    ("C) ۴ ارز اصلی (خرید و فروش) + ۲۷ ارز دیگر فقط فروش", "all"),
]


def build_evs(ctxs, lo, extra):
    fn = sg.f_rsirev(5, lo, 1)
    evs = {}
    for c, cx in ctxs.items():
        if c in b16.CORE:
            evs[c] = fn(cx)
        elif extra == "all" or (extra and c in extra):
            evs[c] = [e for e in fn(cx) if e[1] == -1]
    use = {c: ctxs[c] for c in evs}
    return evs, use


def evaluate(ctxs, days, fee):
    msgs = []
    for uname, extra in UNIVERSES:
        for lo in (20, 25):
            evs, use = build_evs(ctxs, lo, extra)
            if not use:
                continue
            L = ["🔬 %s | RSI(۵) زیر %d | %d ارز، ۴ ساعته، خروج تریلینگ" % (uname, lo, len(use))]
            for k in (1, 2, 3):
                v = b15.trades(evs, use, "trail", "both", fee * k)
                L.append(b16.line("هزینه %d برابر" % k, v))
            v2 = b15.trades(evs, use, "trail", "both", fee * 2)
            s = b15.st2(v2)
            if not s:
                msgs.append("\n".join(L))
                continue
            v2.sort(key=lambda x: x[0])
            cut = v2[int(len(v2) * 0.6)][0]
            a = b15.st2([x for x in v2 if x[0] < cut])
            b = b15.st2([x for x in v2 if x[0] >= cut])
            m = b16.months(v2)
            pm = sum(1 for x in m.values() if x > 0)
            pos, tot, med = b16.coin_stats(v2)
            L.append("تعداد سیگنال: حدود %.2f در روز (%.1f در هفته)" % (s["n"] / days, 7 * s["n"] / days))
            L.append("۶۰٪ اول: میانگین %+.2f | ۴۰٪ آخر: میانگین %+.2f" % (a["avg"], b["avg"] if b else 0))
            L.append("ماه‌های سودده: %d از %d | ارزهای سودده: %d از %d" % (pm, len(m), pos, tot))
            ok = s["avg"] > 0.05 and s["pf"] >= 1.15 and pm / len(m) >= 0.6 and b and b["avg"] > 0
            L.append("✅ قبول" if ok else "❌ رد")
            msgs.append("\n".join(L))
    return msgs


def main():
    cs.send_report("🔬 آزمایش گسترش گلد پلاس شروع شد: ۴ ارز اصلی (خرید و فروش) + ارزهای بیشتر فقط فروش.")
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, b16.COINS31))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    b7.HOLD = b15.HOLDS["4h"]
    ctxs = {c: b15.make_ctx(b7.to_4h(r)) for c, r in data.items()}
    for m in evaluate(ctxs, b7.DAYS, b7.FEE_CRYPTO):
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش گسترش خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
