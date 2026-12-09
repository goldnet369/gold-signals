import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7

FEE = b7.FEE_GOLD


def ema(vals, n):
    k = 2.0 / (n + 1)
    out = []
    e = None
    for v in vals:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


def tehran_time(h):
    m = h * 60 + 210
    return "%02d:%02d" % ((m // 60) % 24, m % 60)


def build_rules(rows):
    c = [x["c"] for x in rows]
    e200 = ema(c, 200)
    e1200 = ema(c, 1200)
    rules = {}
    rules["EMA200 ساعتی"] = lambda i: 1 if c[i] > e200[i] else -1
    rules["EMA1200 ساعتی (روند بلندمدت)"] = lambda i: 1 if c[i] > e1200[i] else -1
    rules["مومنتوم ۲۰ روز"] = lambda i: (1 if c[i] > c[i - 480] else -1) if i >= 480 else 0
    return rules


def study(rows, days):
    at = b3.atr_series(rows)[0]
    ts = [x["t"] for x in rows]
    t1, t2 = ts[len(ts) // 3], ts[2 * len(ts) // 3]
    rules = build_rules(rows)
    results = []
    for rname, rf in rules.items():
        for mode in b7.EXITS:
            per_hour = {}
            for h in range(24):
                res = []
                busy = -1
                for i in range(1250, len(rows) - 1):
                    x = rows[i]
                    if x["t"].hour != h or x["t"].weekday() >= 5 or i <= busy:
                        continue
                    d = rf(i)
                    if not d:
                        continue
                    o = b7.sim(rows, i, d, at[i], mode, FEE)
                    if not o:
                        continue
                    busy = o[1]
                    res.append((x["t"], o[0], "XAU"))
                s = b7.stat(res, t1, t2)
                if s and s["n"] >= 80:
                    per_hour[h] = s
            if per_hour:
                avg_all = sum(s["avg"] for s in per_hour.values()) / len(per_hour)
                pos_hours = sum(1 for s in per_hour.values() if s["avg"] > 0)
                results.append((rname, mode, per_hour, avg_all, pos_hours))
    return results


def main():
    sym, g = b7.fetch_gold()
    if not g:
        cs.send_report("⚠️ داده‌ی طلا گرفته نشد")
        return
    days = (g[-1]["t"] - g[0]["t"]).days or 1
    res = study(g, days)
    lines = ["🧪 آزمایش «یک سیگنال طلا در هر روز کاری، همان ساعت» (%s، %d روز، با هزینه)\n"
             "جهت معامله از روند مشخص می‌شود. هر ساعت از شبانه‌روز جدا آزمایش شد.\n"
             "عدد «میانگین همه‌ی ساعت‌ها» نشان می‌دهد خود ایده سودده است یا فقط یک ساعت شانسی خوب شده." % (sym, days)]
    cand = []
    for rname, mode, ph, avg_all, pos_hours in res:
        lines.append("• %s | %s\n   میانگین همه‌ی ساعت‌ها %+.2f | ساعت‌های سودده %d از %d" % (
            rname, b7.EXITS[mode], avg_all, pos_hours, len(ph)))
        for h, s in ph.items():
            if s["avg"] > 0 and all(v > 0 for v in s["th"]) and s["pf"] >= 1.15:
                cand.append((s["avg"], rname, mode, h, s))
    cand.sort(reverse=True)
    out = ["\n".join(lines)[:3900]]
    if cand:
        t = ["✅ %d ترکیب (روند + ساعت + خروج) شرط «هر سه بخش مثبت، ضریب سود ≥ ۱٫۱۵» را گذراند.\nبهترین‌ها (ساعت به وقت تهران):" % len(cand)]
        for avg, rname, mode, h, s in cand[:6]:
            t.append("%s | %s | ساعت %s\n   %d معامله | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
                rname, b7.EXITS[mode], tehran_time(h), s["n"], s["win"], s["avg"], s["pf"], *s["th"]))
        t.append("⚠️ چون ۲۱۶ ترکیب آزمایش شد، چند تایی ممکن است فقط شانسی خوب شده باشند. به عدد «میانگین همه‌ی ساعت‌ها» تکیه کن.")
        out.append("\n\n".join(t)[:3900])
    else:
        out.append("❌ هیچ ترکیبی شرط «هر سه بخش مثبت و ضریب سود ≥ ۱٫۱۵» را نگذراند.")
    for m in out:
        print(m)
        cs.send_report(m)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش دهم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
