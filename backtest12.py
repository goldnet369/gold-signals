import time
import crypto_signals as cs
import backtest as bt
import backtest6 as b6
from concurrent.futures import ThreadPoolExecutor

bt.DAYS = 180
FEE = 0.0008
KZ = {7, 8, 9, 12, 13, 14, 15, 20}   # ساعت UTC: بازشدن لندن، بازشدن نیویورک، بسته‌شدن لندن، بسته‌شدن نیویورک
METALS = {"PAXG", "XAUT"}
SWEEP_LOOK = 12     # ۱۲ کندل ۱۵دقیقه‌ای = ۳ ساعت اخیر
SWEEP_REF = 96      # کف/سقف ۲۴ ساعت قبل از آن


def swept(rows, s):
    i = s["i"]
    if i - SWEEP_LOOK - SWEEP_REF < 0:
        return False
    win = rows[i - SWEEP_LOOK:i + 1]
    ref = rows[i - SWEEP_LOOK - SWEEP_REF:i - SWEEP_LOOK]
    if s["dv"] == 1:
        lvl = min(x["l"] for x in ref)
        return min(x["l"] for x in win) < lvl and rows[i]["c"] > lvl
    lvl = max(x["h"] for x in ref)
    return max(x["h"] for x in win) > lvl and rows[i]["c"] < lvl


FILTERS = {
    "F0 اردر بلاک تنها": lambda s, r: True,
    "F1 + ساعت باز/بسته شدن بازارها": lambda s, r: s["cur"]["t"].hour in KZ,
    "F2 + جمع‌کردن حد ضرر (Sweep)": lambda s, r: swept(r, s),
    "F3 هر سه با هم": lambda s, r: s["cur"]["t"].hour in KZ and swept(r, s),
}


def stat(rs, t1, t2):
    n = len(rs)
    if not n:
        return None
    tot = sum(r for _, r, _ in rs)
    pos = sum(r for _, r, _ in rs if r > 0)
    neg = -sum(r for _, r, _ in rs if r < 0)
    th = [sum(r for t, r, _ in rs if (lo is None or lo <= t) and (hi is None or t < hi)) for lo, hi in ((None, t1), (t1, t2), (t2, None))]
    return {"n": n, "avg": tot / n, "pf": pos / neg if neg else 99, "th": th,
            "win": round(100 * sum(1 for _, r, _ in rs if r > 0) / n)}


def fmt(name, s, days):
    if not s:
        return "%s\n   معامله‌ای نبود" % name
    return "%s\n   %d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f" % (
        name, s["n"], s["n"] / days, s["win"], s["avg"], s["pf"], *s["th"])


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(bt.fetch_all, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > bt.WIN + 200}
    btc = data["BTC"]
    btc_tr = {}
    for i in range(bt.WIN, len(btc)):
        btc_tr[btc[i]["t"]] = cs.h1_trend(btc[i - bt.WIN:i])
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        allc.append((c, rows, b6.cands(c, rows, btc_tr, {})))
        print(c, len(allc[-1][2]), "t=%.0fs" % (time.time() - t0))
    days = bt.DAYS - 5
    times = sorted(rows[i]["t"] for _, rows, _ in allc for i in range(bt.WIN, len(rows), 50))
    t1, t2 = times[len(times) // 3], times[2 * len(times) // 3]
    msgs = ["🧪 آزمایش «اردر بلاک + ساعت بازارها + جمع‌کردن حد ضرر بانک‌ها» (%d روز، با کارمزد)\n"
            "ساعت‌های بازار (UTC): بازشدن لندن ۷–۹، بازشدن نیویورک ۱۲–۱۴، بسته‌شدن لندن ۱۵، بسته‌شدن نیویورک ۲۰.\n"
            "جمع‌کردن حد ضرر: در ۳ ساعت اخیر کف/سقف ۲۴ ساعت قبل شکسته شده و قیمت برگشته.\n"
            "فیلتر روند ۱ و ۴ ساعته روشن است. اعداد برحسب واحد ریسک." % bt.DAYS]
    for sub_name, keep in (("همه‌ی ارزها", lambda c: True), ("فقط طلای دیجیتال (PAXG/XAUT)", lambda c: c in METALS)):
        lines = ["📌 %s:" % sub_name]
        best = None
        for fname, f in FILTERS.items():
            for em in ("top", "mid"):
                for mg in ("M0", "M1"):
                    res = []
                    for c, rows, sigs in allc:
                        if not keep(c):
                            continue
                        for s in sigs:
                            if s["h4"] != s["dv"]:
                                continue
                            if not f(s, rows):
                                continue
                            e = b6.entry_sl(s, em, 0.6)
                            if not e:
                                continue
                            entry, sl, r = e
                            o = b6.sim(rows, s["i"], entry, sl, r, s["dir"] == "BUY", mg)
                            if o is None:
                                continue
                            res.append((rows[s["i"]]["t"], o - FEE * entry / r, c))
                    res.sort(key=lambda x: x[0])
                    st = stat(res, t1, t2)
                    if em == "top" and mg == "M0":
                        lines.append(fmt("%s | ورود لبه‌ی ناحیه | ۳ هدف" % fname, st, days))
                    if st and st["n"] >= 30 and (best is None or st["avg"] > best[1]["avg"]):
                        best = ("%s | ورود %s | %s" % (fname, "لبه" if em == "top" else "وسط", "۳ هدف" if mg == "M0" else "۳ هدف+ورود امن"), st)
        if best:
            lines.append("🏆 بهترین ترکیب این گروه:\n" + fmt(best[0], best[1], days))
        msgs.append("\n\n".join(lines))
    for m in msgs:
        print(m)
        cs.send_report(m[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش دوازدهم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
