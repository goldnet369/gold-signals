import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7
from datetime import datetime, timezone

UTC = timezone.utc
FEE = b7.FEE_GOLD


def to_2h(rows):
    b = {}
    for x in rows:
        k = x["t"].replace(hour=(x["t"].hour // 2) * 2, minute=0, second=0)
        b.setdefault(k, []).append(x)
    out = []
    for k in sorted(b):
        g = b[k]
        if len(g) == 2:
            out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g),
                        "l": min(x["l"] for x in g), "c": g[-1]["c"]})
    return out


def union(fns, gap=6):
    def f(rows):
        ev = []
        for fn in fns:
            ev += fn(rows)
        ev.sort()
        out = []
        last = {}
        for i, d in ev:
            if d in last and i - last[d] <= gap:
                continue
            last[d] = i
            out.append((i, d))
        return out
    return f


def summ(s, days):
    return "%d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
        s["n"], s["n"] / days, s["win"], s["avg"], s["pf"], *s["th"])


def study(tfname, rows, days):
    data = {"XAU": rows}
    at = {"XAU": b3.atr_series(rows)[0]}
    ts = [x["t"] for x in rows]
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    passed = []
    allc = 0
    for name, fn in b7.STRATS:
        for mode in b7.EXITS:
            try:
                s = b7.stat(b7.run(fn, data, at, mode, FEE), t1, t2)
            except Exception:
                continue
            if not s or s["n"] < 40:
                continue
            allc += 1
            if s["avg"] > 0 and all(v > 0 for v in s["th"]) and s["pf"] >= 1.1:
                passed.append((name, fn, mode, s))
    print(tfname, "tested", allc, "passed", len(passed))
    lines = ["⏱ تایم‌فریم %s: %d ترکیب از %d تا قبول شد." % (tfname, len(passed), allc)]
    passed.sort(key=lambda x: x[3]["n"], reverse=True)
    for name, fn, mode, s in passed[:4]:
        lines.append("%s | %s\n   %s" % (name, b7.EXITS[mode], summ(s, days)))
    best = sorted(passed, key=lambda x: x[3]["avg"], reverse=True)[:6]
    if len(best) >= 2:
        fns = [x[1] for x in best]
        for mode in ("trail", "fix3"):
            s = b7.stat(b7.run(union(fns), data, at, mode, FEE), t1, t2)
            if s:
                lines.append("🔗 ترکیب %d استراتژی برتر (هر کدام سیگنال بدهد) | %s\n   %s" % (
                    len(fns), b7.EXITS[mode], summ(s, days)))
    return "\n\n".join(lines)


def main():
    sym, g = b7.fetch_gold()
    if not g:
        cs.send_report("⚠️ داده‌ی طلا گرفته نشد")
        return
    days = (g[-1]["t"] - g[0]["t"]).days or 1
    msgs = ["🧪 آزمایش طلای فارکس %s روی تایم‌فریم کوچک‌تر (%d روز، با هزینه)\n"
            "هدف: سیگنال بیشتر. شرط قبولی: هر سه بخش زمانی مثبت و ضریب سود ≥ ۱٫۱." % (sym, days)]
    msgs.append(study("۱ ساعته", g, days))
    msgs.append(study("۲ ساعته", to_2h(g), days))
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش نهم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
