import crypto_signals as cs
import backtest7 as b7
import backtest15 as b15
import sigs15 as sg
from concurrent.futures import ThreadPoolExecutor

COINS31 = [
    "BTC", "ETH", "BNB", "SOL", "XRP", "DOGE", "ADA", "AVAX", "LINK", "TON",
    "TRX", "DOT", "LTC", "BCH", "NEAR", "APT", "ARB", "OP", "ATOM", "UNI",
    "SUI", "INJ", "FIL", "ETC", "XLM", "HBAR", "AAVE", "PEPE", "SHIB",
    "PAXG", "XAUT",
]
CORE = ["BTC", "ETH", "SOL", "XAUT"]
CANDS = [
    ("برگشت بولینگر 20/2.0 + EMA200", sg.f_bbrev(20, 2, 1)),
    ("برگشت بولینگر 20/2.5 + EMA200", sg.f_bbrev(20, 2.5, 1)),
    ("برگشت RSI5 زیر 20 + EMA200", sg.f_rsirev(5, 20, 1)),
    ("برگشت RSI2 زیر 10 + EMA200", sg.f_rsirev(2, 10, 1)),
]


def line(tag, v):
    s = b15.st2(v)
    if not s:
        return "%s: بدون معامله" % tag
    return "%s: %d معامله | برد %d٪ | میانگین %+.2f | ضریب %.2f" % (tag, s["n"], s["win"], s["avg"], s["pf"])


def months(v):
    m = {}
    for t, r, _ in v:
        m[t.strftime("%y%m")] = m.get(t.strftime("%y%m"), 0) + r
    return m


def coin_stats(v):
    c = {}
    for _, r, k in v:
        c.setdefault(k, []).append(r)
    avgs = sorted(sum(x) / len(x) for x in c.values())
    pos = sum(1 for a in avgs if a > 0)
    return pos, len(avgs), (avgs[len(avgs) // 2] if avgs else 0)


def evaluate(label, data, ctxs, fee):
    msgs = []
    for name, fn in CANDS:
        evs = {}
        for c, cx in ctxs.items():
            try:
                evs[c] = fn(cx)
            except Exception:
                evs[c] = []
        L = ["🔎 اعتبارسنجی | %s | %s (%d ارز، ۴ ساعته، خروج تریلینگ)" % (name, label, len(ctxs))]
        base = b15.trades(evs, ctxs, "trail", "both", fee)
        for k in (1, 2, 3):
            L.append(line("هزینه %d برابر" % k, b15.trades(evs, ctxs, "trail", "both", fee * k)))
        v2 = b15.trades(evs, ctxs, "trail", "both", fee * 2)
        for d, nm in (("long", "فقط خرید"), ("short", "فقط فروش")):
            L.append(line(nm + " (هزینه ۲ برابر)", b15.trades(evs, ctxs, "trail", d, fee * 2)))
        m = months(v2)
        pm = sum(1 for x in m.values() if x > 0)
        L.append("ماه‌های سودده (هزینه ۲ برابر): %d از %d" % (pm, len(m)))
        L.append("مجموع هر ماه: " + " / ".join("%+.0f" % m[k] for k in sorted(m)))
        pos, tot, med = coin_stats(v2)
        L.append("ارزهای سودده: %d از %d | میانه‌ی میانگین ارزها: %+.2f" % (pos, tot, med))
        s2 = b15.st2(v2)
        ok = bool(s2) and s2["avg"] > 0.05 and s2["pf"] >= 1.15 and len(m) > 0 and pm / len(m) >= 0.6 and tot > 0 and pos / tot >= 0.6
        L.append("✅ قبول (با هزینه‌ی ۲ برابر هم مثبت و پایدار)" if ok else "❌ رد (با هزینه‌ی ۲ برابر یا در ماه‌ها/ارزها پایدار نیست)")
        msgs.append("\n".join(L))
    return msgs


def main():
    cs.send_report("🔎 اعتبارسنجی خانواده‌ی «برگشت به میانگین در جهت روند» شروع شد: ۳۱ ارز، هزینه‌ی ۱ تا ۳ برابر، خرید/فروش جدا، پایداری ماهانه و بین ارزها.")
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, COINS31))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    b7.HOLD = b15.HOLDS["4h"]
    ctxs = {c: b15.make_ctx(b7.to_4h(r)) for c, r in data.items()}
    msgs = evaluate("همه‌ی ارزها", data, ctxs, b7.FEE_CRYPTO)
    core = {c: x for c, x in ctxs.items() if c in CORE}
    if core:
        msgs += evaluate("۴ ارز اصلی", data, core, b7.FEE_CRYPTO)
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ اعتبارسنجی خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
