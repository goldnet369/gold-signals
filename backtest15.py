import crypto_signals as cs
import backtest7 as b7
import sigs15 as sg
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

UTC = timezone.utc
CORE = ["BTC", "ETH", "SOL", "XAUT"]
WIDE = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "LINK", "AVAX", "XAUT"]
MODES = ("fix3", "tp2", "trail")
DIRS = {"both": "خرید و فروش", "long": "فقط خرید", "short": "فقط فروش"}
HOLDS = {"4h": 150, "1d": 40}


def to_1d(rows):
    b = {}
    for x in rows:
        b.setdefault(x["t"].replace(hour=0, minute=0, second=0), []).append(x)
    out = []
    for k in sorted(b):
        g = b[k]
        if len(g) >= 8:
            out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"]})
    return out


def make_ctx(rows):
    c = [x["c"] for x in rows]
    return {"rows": rows, "o": [x["o"] for x in rows], "h": [x["h"] for x in rows],
            "l": [x["l"] for x in rows], "c": c, "atr": sg.atr_list(rows), "e200": sg.ema(c, 200)}


def trades(evs, ctxs, mode, d, fee):
    res = []
    for coin, cx in ctxs.items():
        rows, at = cx["rows"], cx["atr"]
        busy = -1
        for i, dr in evs[coin]:
            if i <= busy or (d == "long" and dr != 1) or (d == "short" and dr != -1):
                continue
            o = b7.sim(rows, i, dr, at[i], mode, fee)
            if not o:
                continue
            busy = o[1]
            res.append((rows[i]["t"], o[0], coin))
    return res


def st2(v):
    n = len(v)
    if not n:
        return None
    pos = sum(r for _, r, _ in v if r > 0)
    neg = -sum(r for _, r, _ in v if r < 0)
    return {"n": n, "avg": sum(r for _, r, _ in v) / n, "pf": pos / neg if neg else 9.99,
            "win": round(100 * sum(1 for _, r, _ in v if r > 0) / n)}


def search(label, data, fee, mins, days):
    reg = sg.registry()
    allt = sorted(x["t"] for r in data.values() for x in r[::24])
    cut = allt[int(len(allt) * 0.6)]
    out = []
    for tf in ("4h", "1d"):
        ctxs = {c: make_ctx(b7.to_4h(r) if tf == "4h" else to_1d(r)) for c, r in data.items()}
        b7.HOLD = HOLDS[tf]
        for name, fn in reg:
            evs = {}
            for c, cx in ctxs.items():
                try:
                    evs[c] = fn(cx)
                except Exception:
                    evs[c] = []
            for d in DIRS:
                for mode in MODES:
                    v = trades(evs, ctxs, mode, d, fee)
                    a = st2([x for x in v if x[0] < cut])
                    b = st2([x for x in v if x[0] >= cut])
                    if a and b and a["n"] >= mins[0] and b["n"] >= mins[1]:
                        out.append(((name, tf, d, mode), a, b))
        print(label, tf, "done", len(out))
    return out, cut


def report(label, data, fee, mins, days):
    out, cut = search(label, data, fee, mins, days)
    if not out:
        return "%s: ترکیبی با تعداد معامله‌ی کافی پیدا نشد" % label
    ins = [x for x in out if x[1]["avg"] > 0.05 and x[1]["pf"] >= 1.15]
    ins.sort(key=lambda x: x[1]["avg"], reverse=True)
    mean_all = sum(x[2]["avg"] for x in out) / len(out)
    top = ins[:10]
    mean_top = sum(x[2]["avg"] for x in top) / len(top) if top else 0
    oos_pos = sum(1 for x in ins if x[2]["avg"] > 0)
    robust = [x for x in ins if x[2]["avg"] > 0.05 and x[2]["pf"] >= 1.15]
    robust.sort(key=lambda x: min(x[1]["avg"], x[2]["avg"]), reverse=True)
    L = ["🔬 جستجوی بزرگ | %s | تا %s آموزش (۶۰٪ اول)، بعد آزمون روی ۴۰٪ آخر (با هزینه)" % (label, cut.strftime("%Y-%m-%d")),
         "%d ترکیب آزمایش شد. %d تا در ۶۰٪ اول خوب بودند (میانگین > ۰٫۰۵ و ضریب ≥ ۱٫۱۵) و از آن‌ها %d تا (%d٪) در ۴۰٪ آخر هم مثبت ماندند." % (
             len(out), len(ins), oos_pos, round(100 * oos_pos / len(ins)) if ins else 0),
         "میانگین ۴۰٪ آخر برای همه‌ی ترکیب‌ها: %+.3f | برای ۱۰ ترکیب برتر ۶۰٪ اول: %+.3f" % (mean_all, mean_top),
         "✅ %d ترکیب هم در آموزش و هم در آزمون خوب بودند (میانگین > ۰٫۰۵ و ضریب ≥ ۱٫۱۵)." % len(robust), ""]
    for (name, tf, d, mode), a, b in robust[:6]:
        L.append("%s | %s | %s | %s\n   آموزش: %d معامله، برد %d٪، میانگین %+.2f، ضریب %.2f\n   آزمون: %d معامله، برد %d٪، میانگین %+.2f، ضریب %.2f" % (
            name, "۴ ساعته" if tf == "4h" else "روزانه", DIRS[d], b7.EXITS[mode],
            a["n"], a["win"], a["avg"], a["pf"], b["n"], b["win"], b["avg"], b["pf"]))
        L.append("")
    return "\n".join(L)


def main():
    days = b7.DAYS
    cs.send_report("🔬 جستجوی بزرگ شروع شد: ۹۲ استراتژی (روندی، برگشتی، کندلی) × ۲ تایم‌فریم × ۳ جهت × ۳ خروج، با آموزش/آزمون جدا. چند ده دقیقه طول می‌کشد.")
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, WIDE))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    core = {c: r for c, r in data.items() if c in CORE}
    msgs = []
    if len(data) >= 4:
        msgs.append(report("کریپتو ۱۰ ارز بزرگ", data, b7.FEE_CRYPTO, (150, 70), days))
    if core:
        msgs.append(report("کریپتو ۴ ارز اصلی", core, b7.FEE_CRYPTO, (60, 30), days))
    sym, g = b7.fetch_gold()
    if g:
        msgs.append(report("طلای فارکس %s" % sym, {"XAU": g}, b7.FEE_GOLD, (30, 15), days))
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ جستجوی بزرگ خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
