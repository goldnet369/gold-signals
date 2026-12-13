import crypto_signals as cs
import backtest7 as b7
import backtest15 as b15
import backtest16 as b16
import backtest17 as b17
import backtest18 as b18
import sigs15 as sg
from concurrent.futures import ThreadPoolExecutor

HOLD = 150
MODES = [
    ("حد ضرر متحرک (روش فعلی)", None),
    ("سه هدف ۱/۲/۳ | حد ضرر ۱٫۵ATR", (1.5, [1, 2, 3], False)),
    ("سه هدف ۱/۲/۳ | حد ضرر ۲ATR", (2.0, [1, 2, 3], False)),
    ("سه هدف ۱/۲/۳ + ورود امن بعد هدف اول | حد ضرر ۲ATR", (2.0, [1, 2, 3], True)),
    ("یک هدف ۲ برابر | حد ضرر ۲ATR", (2.0, [2], False)),
]


def sim_fix(rows, i, d, a, mult, tps, be, fee):
    if i + 1 + HOLD > len(rows) or a is None:
        return None
    entry = rows[i + 1]["o"]
    risk = mult * a
    sl = entry - d * risk
    n = len(tps)
    cost = fee * entry / risk
    hits = 0
    real = 0.0
    end = i + 1 + HOLD
    for k in range(i + 1, end):
        x = rows[k]
        if (x["l"] <= sl) if d == 1 else (x["h"] >= sl):
            real += (n - hits) / n * d * (sl - entry) / risk
            return real - cost, k
        while hits < n:
            tp = entry + d * risk * tps[hits]
            if (x["h"] >= tp) if d == 1 else (x["l"] <= tp):
                real += tps[hits] / n
                hits += 1
                if be and hits == 1:
                    sl = entry
            else:
                break
        if hits == n:
            return real - cost, k
    px = rows[end - 1]["c"]
    real += (n - hits) / n * d * (px - entry) / risk
    return real - cost, end - 1


def trades(evs, ctxs, spec, fee):
    res = []
    for coin, cx in ctxs.items():
        rows, at = cx["rows"], cx["atr"]
        busy = -1
        for i, dr in evs[coin]:
            if i <= busy:
                continue
            if spec is None:
                o = b7.sim(rows, i, dr, at[i], "trail", fee)
            else:
                o = sim_fix(rows, i, dr, at[i], spec[0], spec[1], spec[2], fee)
            if not o:
                continue
            busy = o[1]
            res.append((rows[i]["t"], o[0], coin))
    return res


def report(label, evs, ctxs, fee, days):
    L = ["🔬 %s | %d بازار، هزینه ۲ برابر" % (label, len(ctxs))]
    for name, spec in MODES:
        v = trades(evs, ctxs, spec, fee * 2)
        s = b15.st2(v)
        if not s:
            L.append("• %s: بدون معامله" % name)
            continue
        v.sort(key=lambda x: x[0])
        cut = v[int(len(v) * 0.6)][0]
        b = b15.st2([x for x in v if x[0] >= cut])
        m = b16.months(v)
        pm = sum(1 for x in m.values() if x > 0)
        ok = s["avg"] > 0.05 and s["pf"] >= 1.15 and pm / len(m) >= 0.6 and b and b["avg"] > 0
        L.append("%s %s\n   %d معامله | برد %d٪ | میانگین %+.2f | ضریب %.2f | ماه‌های سودده %d از %d | ۴۰٪ آخر %+.2f" % (
            "✅" if ok else "❌", name, s["n"], s["win"], s["avg"], s["pf"], pm, len(m), b["avg"] if b else 0))
    return "\n".join(L)


def main():
    cs.send_report("🔬 آزمایش «نسخه‌ی با حد سود (TP)» برای گلد پلاس شروع شد: کریپتو ۳۱ ارز، ۴ ارز اصلی و طلای فارکس.")
    b7.HOLD = HOLD
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, b16.COINS31))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    ctxs = {c: b15.make_ctx(b7.to_4h(r)) for c, r in data.items()}
    msgs = []
    evs, use = b17.build_evs(ctxs, 20, "all")
    if use:
        msgs.append(report("گلد پلاس ۳۱ ارز (RSI زیر ۲۰؛ ۴ ارز اصلی خرید و فروش، بقیه فروش)", evs, use, b7.FEE_CRYPTO, b7.DAYS))
    evs, use = b17.build_evs(ctxs, 20, None)
    if use:
        msgs.append(report("گلد پلاس ۴ ارز اصلی (RSI زیر ۲۰)", evs, use, b7.FEE_CRYPTO, b7.DAYS))
    gold = []
    for sym in b18.GOLD_SYMS:
        gold = b18.fetch_y(sym)
        if gold:
            break
    if gold:
        gx = {"XAU": b15.make_ctx(b7.to_4h(gold))}
        fn = sg.f_rsirev(5, 25, 1)
        msgs.append(report("گلد پلاس طلای فارکس (RSI زیر ۲۵)", {"XAU": fn(gx["XAU"])}, gx, b18.FEE, b7.DAYS))
    if not msgs:
        msgs = ["⚠️ داده گرفته نشد"]
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش نسخه‌ی با حد سود خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
