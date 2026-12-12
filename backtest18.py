import json
import urllib.request
import crypto_signals as cs
import backtest7 as b7
import backtest15 as b15
import backtest16 as b16
import sigs15 as sg
from concurrent.futures import ThreadPoolExecutor

FEE = 0.0002
PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "NZDUSD",
         "EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "CADJPY", "CHFJPY", "NZDJPY",
         "EURCHF", "EURAUD", "EURCAD", "EURNZD", "GBPAUD", "GBPCAD", "GBPCHF",
         "GBPNZD", "AUDCAD", "AUDCHF", "AUDNZD", "CADCHF", "NZDCAD", "NZDCHF"]
GOLD_SYMS = ["XAUUSD=X", "GC=F"]


def fetch_y(sym):
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=60m&range=730d" % sym
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        d = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
        r = d["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        rows = []
        for i, ts in enumerate(r["timestamp"]):
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            if None in (o, h, l, c):
                continue
            rows.append(cs.cd(ts, o, h, l, c))
        rows.sort(key=lambda x: x["t"])
        return rows[:-1] if len(rows) > 3000 else []
    except Exception as e:
        print("fetch failed", sym, str(e)[:80])
        return []


def get_pair(p):
    rows = fetch_y(p + "=X")
    return p, rows


def evaluate(label, ctxs, days):
    out = []
    fn = {lo: sg.f_rsirev(5, lo, 1) for lo in (20, 25)}
    for lo in (20, 25):
        evs = {c: fn[lo](cx) for c, cx in ctxs.items()}
        L = ["🔬 %s | RSI(۵) زیر %d | %d بازار، ۴ ساعته، خروج تریلینگ" % (label, lo, len(ctxs))]
        for k in (1, 2, 3):
            L.append(b16.line("هزینه %d برابر" % k, b15.trades(evs, ctxs, "trail", "both", FEE * k)))
        v2 = b15.trades(evs, ctxs, "trail", "both", FEE * 2)
        s = b15.st2(v2)
        if not s:
            out.append("\n".join(L))
            continue
        for d, nm in (("long", "فقط خرید"), ("short", "فقط فروش")):
            L.append(b16.line(nm + " (هزینه ۲ برابر)", b15.trades(evs, ctxs, "trail", d, FEE * 2)))
        v2.sort(key=lambda x: x[0])
        cut = v2[int(len(v2) * 0.6)][0]
        a = b15.st2([x for x in v2 if x[0] < cut])
        b = b15.st2([x for x in v2 if x[0] >= cut])
        m = b16.months(v2)
        pm = sum(1 for x in m.values() if x > 0)
        pos, tot, med = b16.coin_stats(v2)
        L.append("تعداد سیگنال: حدود %.2f در روز (%.1f در هفته)" % (s["n"] / days, 7 * s["n"] / days))
        L.append("۶۰٪ اول: میانگین %+.2f | ۴۰٪ آخر: میانگین %+.2f" % (a["avg"], b["avg"] if b else 0))
        L.append("ماه‌های سودده: %d از %d | بازارهای سودده: %d از %d" % (pm, len(m), pos, tot))
        ok = s["avg"] > 0.05 and s["pf"] >= 1.15 and pm / len(m) >= 0.6 and b and b["avg"] > 0
        L.append("✅ قبول" if ok else "❌ رد")
        out.append("\n".join(L))
    return out


def main():
    cs.send_report("🔬 آزمایش گلد پلاس روی طلا و ارزهای فارکس شروع شد (۲۸ جفت‌ارز + طلا، ۴ ساعته، ۲ سال).")
    gold = []
    for sym in GOLD_SYMS:
        gold = fetch_y(sym)
        if gold:
            print("gold source", sym, len(gold))
            break
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(get_pair, PAIRS))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    b7.HOLD = b15.HOLDS["4h"]
    gctx = {"XAU": b15.make_ctx(b7.to_4h(gold))} if gold else {}
    fctx = {c: b15.make_ctx(b7.to_4h(r)) for c, r in data.items()}
    msgs = []
    if gctx:
        msgs += evaluate("طلای فارکس", gctx, b7.DAYS)
    if fctx:
        msgs += evaluate("%d جفت‌ارز فارکس" % len(fctx), fctx, b7.DAYS)
    if gctx and fctx:
        allc = dict(fctx)
        allc.update(gctx)
        msgs += evaluate("طلا + %d جفت‌ارز" % len(fctx), allc, b7.DAYS)
    if not msgs:
        msgs = ["⚠️ داده‌ی فارکس گرفته نشد"]
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش فارکس خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
