import time
import crypto_signals as cs
import backtest as bt
import backtest2 as b2
from concurrent.futures import ThreadPoolExecutor

bt.DAYS = 180
FEE = 0.0008  # round-trip fee + slippage as a fraction of price

VARIANTS = [
    ("فعلی: ورود در ناحیه + روند سریع + ۴ساعته + بیت‌کوین", b2.gate2(b2.rej, fast=True)),
    ("قبلی: ورود با تأیید + ۴ساعته + بیت‌کوین", b2.gate2(b2.cur_live)),
    ("پایه‌ی قدیمی بدون فیلتر", None),
]


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(bt.fetch_all, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > bt.WIN + 200}
    print("coins with data:", len(data))
    btc = data.get("BTC")
    btc_tr, btc_fast = {}, {}
    for i in range(bt.WIN, len(btc)):
        w = btc[i - bt.WIN:i]
        btc_tr[btc[i]["t"]] = cs.h1_trend(w)
        btc_fast[btc[i]["t"]] = b2.fast_trend(w)
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        allc.append((c, rows, b2.candidates2(c, rows, btc_tr, btc_fast)))
        print(c, len(allc[-1][2]), "t=%.0fs" % (time.time() - t0))
    days = bt.DAYS - 5
    lines = []
    for name, fn in VARIANTS:
        fn = fn or (lambda s, rows: bt.v_base(s, rows))
        res = []
        for c, rows, sigs in allc:
            for s in sigs:
                e = fn(s, rows)
                if not e:
                    continue
                k0, entry, sl, tps = e
                o = bt.simulate(rows, k0, entry, sl, tps, s["dir"] == "BUY", k0 == s["i"])
                if o:
                    r = abs(entry - sl)
                    res.append((rows[k0]["t"], o[0], o[1] - FEE * entry / r))
        n = len(res)
        if not n:
            lines.append("%s: بدون معامله" % name)
            continue
        tot = sum(r for _, _, r in res)
        wins = sum(1 for _, _, r in res if r > 0)
        pos = sum(r for _, _, r in res if r > 0)
        neg = -sum(r for _, _, r in res if r < 0)
        months = {}
        for t, h, r in res:
            months[t.strftime("%m")] = months.get(t.strftime("%m"), 0) + r
        mtxt = " / ".join("%+.0f" % months[k] for k in sorted(months))
        lines.append("%s\n   %d معامله (روزی %.1f) | برد %d٪ | میانگین %+.2f | مجموع %+.1f | ضریب سود %.2f\n   ماه‌به‌ماه: %s" % (
            name, n, n / days, round(100 * wins / n), tot / n, tot, pos / neg if neg else 99, mtxt))
        print(lines[-1])
    msg = ("🧪 آزمایش ۶ ماهه‌ی استراتژی خودمان (Order Block) با کارمزد (%d روز، %d ارز)\n"
           "اعداد بر حسب واحد ریسک و بعد از کم کردن کارمزد. «ماه‌به‌ماه» از قدیمی به جدید.\n\n" % (days, len(data))
           + "\n".join(lines) +
           "\n\n⚠️ بک‌تست قطعی نیست؛ فقط برای مقایسه با آزمایش قبلی است.")
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش چهارم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
