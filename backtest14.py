import crypto_signals as cs
import backtest7 as b7
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

UTC = timezone.utc
CORE = ["BTC", "ETH", "SOL", "XAUT"]
WIDE = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "LINK", "AVAX", "XAUT"]
HOLD_H = {"4h": 48, "1d": 120}
HTFS = ("4h", "1d")
TARGETS = {"full": "هدف: سمت دیگر کندل اول", "mid": "هدف: وسط کندل اول", "r2": "هدف: ۲ برابر ریسک"}
FILTERS = {"all": "بدون فیلتر روند", "with": "هم‌جهت روند", "against": "برعکس روند"}
SWEEPS = {"any": "هر شکستی", "big": "شکست حداقل ۰٫۱ ATR"}


def build_htf(rows, kind):
    b = {}
    for i, x in enumerate(rows):
        t = x["t"]
        k = t.replace(hour=(t.hour // 4) * 4, minute=0, second=0) if kind == "4h" else t.replace(hour=0, minute=0, second=0)
        b.setdefault(k, []).append(i)
    out = []
    for k in sorted(b):
        idx = b[k]
        if len(idx) < (3 if kind == "4h" else 8):
            continue
        g = [rows[i] for i in idx]
        out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g),
                    "c": g[-1]["c"], "end": idx[-1]})
    return out


def atr_at(h, k, n=14):
    if k < n + 1:
        return None
    s = 0.0
    for j in range(k - n + 1, k + 1):
        p = h[j - 1]["c"]
        x = h[j]
        s += max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p))
    return s / n


def ema_list(vals, n):
    out = []
    e = None
    k = 2 / (n + 1)
    for v in vals:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def simulate(rows, end, entry, sl, tp, buy, hold, fee):
    r = abs(entry - sl)
    last = min(len(rows) - 1, end + hold)
    for i in range(end + 1, last + 1):
        x = rows[i]
        hit_sl = x["l"] <= sl if buy else x["h"] >= sl
        if hit_sl:
            return -1.0 - fee * entry / r
        hit_tp = x["h"] >= tp if buy else x["l"] <= tp
        if hit_tp:
            return abs(tp - entry) / r - fee * entry / r
    if last <= end:
        return None
    px = rows[last]["c"]
    return ((px - entry) if buy else (entry - px)) / r - fee * entry / r


def signals(rows, kind):
    h = build_htf(rows, kind)
    e50 = ema_list([x["c"] for x in h], 50)
    out = []
    for k in range(52, len(h)):
        c1, c2 = h[k - 1], h[k]
        a = atr_at(h, k)
        if not a:
            continue
        trend = 1 if c2["c"] > e50[k] else -1
        for buy in (False, True):
            if buy:
                swept = c2["l"] < c1["l"]
                inside = c1["l"] < c2["c"] < c1["h"]
                big = (c1["l"] - c2["l"]) >= 0.1 * a
                sl = c2["l"] - 0.1 * a
                full, mid = c1["h"], (c1["h"] + c1["l"]) / 2
            else:
                swept = c2["h"] > c1["h"]
                inside = c1["l"] < c2["c"] < c1["h"]
                big = (c2["h"] - c1["h"]) >= 0.1 * a
                sl = c2["h"] + 0.1 * a
                full, mid = c1["l"], (c1["h"] + c1["l"]) / 2
            if not (swept and inside):
                continue
            entry = c2["c"]
            r = abs(entry - sl)
            if r <= 0 or r > 2.5 * a:
                continue
            tps = {"full": full, "mid": mid, "r2": entry + (2 * r if buy else -2 * r)}
            out.append({"end": c2["end"], "t": c2["t"], "buy": buy, "entry": entry, "sl": sl,
                        "tps": tps, "big": big, "wt": (buy == (trend == 1))})
    return out


def run_all(data, fee):
    """returns {combo: [(t, r, coin)]}"""
    res = {}
    for coin, rows in data.items():
        for kind in HTFS:
            for s in signals(rows, kind):
                for tg in TARGETS:
                    tp = s["tps"][tg]
                    if (s["buy"] and tp <= s["entry"]) or ((not s["buy"]) and tp >= s["entry"]):
                        continue
                    r = simulate(rows, s["end"], s["entry"], s["sl"], tp, s["buy"], HOLD_H[kind], fee)
                    if r is None:
                        continue
                    for sw in SWEEPS:
                        if sw == "big" and not s["big"]:
                            continue
                        for fl in FILTERS:
                            if fl == "with" and not s["wt"]:
                                continue
                            if fl == "against" and s["wt"]:
                                continue
                            res.setdefault((kind, tg, sw, fl), []).append((s["t"], r, coin))
    return res


def report(label, data, fee, min_n, days):
    res = run_all(data, fee)
    allt = sorted(t for v in res.values() for t, _, _ in v)
    if not allt:
        return "%s: سیگنالی پیدا نشد" % label
    t1, t2 = allt[len(allt) // 3], allt[2 * len(allt) // 3]
    rows = []
    for k, v in res.items():
        if len(v) < min_n:
            continue
        v.sort(key=lambda x: x[0])
        rows.append((k, b7.stat(v, t1, t2)))
    good = [x for x in rows if x[1]["avg"] > 0 and all(t > 0 for t in x[1]["th"]) and x[1]["pf"] >= 1.1]
    good.sort(key=lambda x: x[1]["avg"], reverse=True)
    mean_all = sum(x[1]["avg"] for x in rows) / len(rows) if rows else 0
    pos = sum(1 for x in rows if x[1]["avg"] > 0)
    lines = ["🧪 CRT | %s (%d روز، با هزینه)" % (label, days),
             "%d ترکیب آزمایش شد؛ %d تا میانگین مثبت داشتند و %d تا شرط «هر سه بخش مثبت و ضریب سود ≥ ۱٫۱» را گذراندند." % (
                 len(rows), pos, len(good)),
             "میانگین همه‌ی ترکیب‌ها: %+.3f واحد ریسک در هر معامله" % mean_all, ""]
    top = good[:5] if good else sorted(rows, key=lambda x: x[1]["avg"], reverse=True)[:3]
    lines.append("🏆 بهترین‌ها:" if good else "❌ هیچ‌کدام قبول نشد. بهترین‌ها:")
    for (kind, tg, sw, fl), s in top:
        lines.append("\n%s | %s | %s | %s\n   %d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
            "کندل ۴ ساعته" if kind == "4h" else "کندل روزانه", TARGETS[tg], SWEEPS[sw], FILTERS[fl],
            s["n"], s["n"] / days, s["win"], s["avg"], s["pf"], *s["th"]))
    return "\n".join(lines)


def main():
    days = b7.DAYS
    cs.send_report("🧪 آزمایش CRT (Candle Range Theory): کندل اول یک محدوده می‌سازد، کندل دوم سقف/کفش را می‌شکند و داخل برمی‌گردد و می‌بندد؛ ورود سر بسته‌شدن کندل دوم. حد ضرر پشت نقطه‌ی شکست.")
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, WIDE))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    core = {c: r for c, r in data.items() if c in CORE}
    msgs = []
    if core:
        msgs.append(report("۴ ارز اصلی (BTC/ETH/SOL/XAUT)", core, b7.FEE_CRYPTO, 60, days))
    if len(data) > len(core):
        msgs.append(report("۱۰ ارز بزرگ (برای اطمینان بیشتر)", data, b7.FEE_CRYPTO, 150, days))
    sym, g = b7.fetch_gold()
    if g:
        msgs.append(report("طلای فارکس %s" % sym, {"XAU": g}, b7.FEE_GOLD, 25, days))
    else:
        msgs.append("⚠️ داده‌ی طلا گرفته نشد")
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش CRT خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
