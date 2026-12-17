import crypto_signals as cs
import backtest7 as b7
import backtest18 as b18
from bt21a import *
from backtest21 import prep, scan, tehran

NAMES = ["mom72", "ema50200", "mom24", "vote3"]


def main():
    gold = []
    for sym in b18.GOLD_SYMS:
        gold = b18.fetch_y(sym)
        if gold:
            break
    if not gold:
        cs.send_report("⚠️ داده‌ی طلا گرفته نشد")
        return
    days = max(1, (gold[-1]["t"] - gold[0]["t"]).days)
    out = scan({"XAU": prep(gold, True)}, b18.FEE * 2, NAMES)
    msg = ["🥇 طلای فارکس: مقایسه‌ی نوع خروج (هزینه ۲ برابر، %d روز)" % days]
    for name in NAMES:
        for mode in ("t3", "tp2", "tr"):
            msg.append("\n%s | %s" % (STRAT_FA[name], MODE_FA[mode]))
            for h in range(2, 10):
                s = out.get((name, mode, h))
                if s:
                    msg.append("  %02d UTC (تهران %s): %+.2f | ضریب %.2f | برد %d٪ | بخش‌ها %+.0f/%+.0f/%+.0f | ۴۰٪ آخر %+.2f" % (
                        h, tehran(h), s["mean"], s["pf"], s["win"] * 100, s["th"][0], s["th"][1], s["th"][2], s["te"]))
    t = "\n".join(msg)
    print(t)
    for k in range(0, len(t), 3800):
        cs.send_report(t[k:k + 3800])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        cs.send_report("⚠️ آزمایش خروج طلا خطا داد: %s %s" % (type(e).__name__, str(e)[:120]))
        raise SystemExit(1)
