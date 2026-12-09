import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

UTC = timezone.utc
WIN = 6

CRYPTO_SET = [("سوپرترند", b7.s_super), ("پولبک RSI", b7.s_rsipb), ("کلتنر", b7.s_keltner),
              ("دانچیان ۵۵", b7.s_don55), ("دانچیان ۲۰", b7.s_don20), ("پولبک EMA21", b7.s_ema21pb)]
GOLD_SET = [("MACD", b7.s_macd), ("پولبک EMA21", b7.s_ema21pb), ("کلتنر", b7.s_keltner),
            ("دانچیان ۲۰", b7.s_don20), ("فشردگی بولینگر", b7.s_squeeze)]


def combo(data4h, fns, fee):
    atrs = {c: b3.atr_series(r)[0] for c, r in data4h.items()}
    out = []
    for coin, rows in data4h.items():
        ev = {}
        for name, fn in fns:
            for i, d in fn(rows):
                ev.setdefault((i, d), set()).add(name)
        keys = sorted(ev)
        busy = -1
        for (i, d) in keys:
            if i <= busy:
                continue
            names = set()
            for j in range(i - WIN, i + 1):
                names |= ev.get((j, d), set())
            o = b7.sim(rows, i, d, atrs[coin][i], "trail", fee)
            if not o:
                continue
            busy = o[1]
            out.append((rows[i]["t"], o[0], coin, len(names)))
    return out


def summ(rs, t1, t2, days):
    n = len(rs)
    if not n:
        return "هیچ"
    tot = sum(r for _, r, _, _ in rs)
    pos = sum(r for _, r, _, _ in rs if r > 0)
    neg = -sum(r for _, r, _, _ in rs if r < 0)
    mn = datetime.min.replace(tzinfo=UTC)
    mx = datetime.max.replace(tzinfo=UTC)
    th = [sum(r for t, r, _, _ in rs if lo <= t < hi) for lo, hi in ((mn, t1), (t1, t2), (t2, mx))]
    return "%d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
        n, n / days, round(100 * sum(1 for _, r, _, _ in rs if r > 0) / n), tot / n, pos / neg if neg else 99, *th)


def study(label, data, fns, fee, days):
    d4 = {c: b7.to_4h(r) for c, r in data.items()}
    ts = sorted(x["t"] for r in d4.values() for x in r[::6])
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    res = combo(d4, fns, fee)
    lines = ["همه‌ی سیگنال‌ها:\n   " + summ(res, t1, t2, days)]
    for title, f in (("فقط ۱ استراتژی (سطح C)", lambda c: c == 1),
                     ("۲ استراتژی هم‌نظر (سطح B)", lambda c: c == 2),
                     ("۳ استراتژی یا بیشتر (سطح A)", lambda c: c >= 3)):
        lines.append(title + ":\n   " + summ([x for x in res if f(x[3])], t1, t2, days))
    return "🧪 %s\n(ترکیب %d استراتژی، ۴ ساعته، تریلینگ استاپ)\n\n" % (label, len(fns)) + "\n\n".join(lines)


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    msgs = [study("کریپتو (%d ارز، ۲ سال، با کارمزد)" % len(data), data, CRYPTO_SET, b7.FEE_CRYPTO, b7.DAYS)]
    sym, g = b7.fetch_gold()
    if g:
        msgs.append(study("طلای فارکس %s (۲ سال)" % sym, {"XAU": g}, GOLD_SET, b7.FEE_GOLD, b7.DAYS))
    for m in msgs:
        print(m)
        cs.send_report(m)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش هشتم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
