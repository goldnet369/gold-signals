import time, bisect
from datetime import timedelta
import crypto_signals as cs
import backtest as bt
import backtest2 as b2
import backtest3 as b3
from concurrent.futures import ThreadPoolExecutor

bt.DAYS = 180
FEE = 0.0008


def h1_bars(rows):
    b = {}
    for x in rows:
        b.setdefault(x["t"].replace(minute=0, second=0), []).append(x)
    out = []
    for k in sorted(b):
        g = b[k]
        if len(g) == 4:
            out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g),
                        "l": min(x["l"] for x in g), "c": g[-1]["c"]})
    return out


class Regime:
    def __init__(self, rows):
        self.bars = h1_bars(rows)
        c = [x["c"] for x in self.bars]
        e50, e200 = b3.ema(c, 50), b3.ema(c, 200)
        self.adx = b3.adx_series(self.bars)
        self.trend = []
        for i in range(len(c)):
            if e50[i] is None or e200[i] is None:
                self.trend.append(0)
            elif c[i] > e200[i] and e50[i] > e200[i]:
                self.trend.append(1)
            elif c[i] < e200[i] and e50[i] < e200[i]:
                self.trend.append(-1)
            else:
                self.trend.append(0)
        self.starts = [x["t"] for x in self.bars]

    def at(self, t):
        """Features of the last H1 bar completed before candle time t."""
        lim = t.replace(minute=0, second=0) - timedelta(hours=1)
        i = bisect.bisect_right(self.starts, lim) - 1
        if i < 0:
            return None, 0
        return self.adx[i], self.trend[i]


def regime_gate(fn, btc_adx=None, btc_trend=False, coin_adx=None):
    def f(s, rows):
        if btc_adx is not None:
            if s["bR"][0] is None or s["bR"][0] < btc_adx:
                return None
        if btc_trend and s["bR"][1] != s["dv"]:
            return None
        if coin_adx is not None:
            if s["cR"][0] is None or s["cR"][0] < coin_adx:
                return None
        return fn(s, rows)
    return f


base = b2.gate2(b2.rej, fast=True)
VARIANTS = [
    ("فعلی (بدون فیلتر بازار)", base),
    ("+ قدرت روند بیت‌کوین (ADX ≥ 25)", regime_gate(base, btc_adx=25)),
    ("+ روند بلندمدت بیت‌کوین هم‌جهت (EMA50/200)", regime_gate(base, btc_trend=True)),
    ("+ قدرت روند خود ارز (ADX ≥ 25)", regime_gate(base, coin_adx=25)),
    ("+ روند بلندمدت بیت‌کوین + قدرت روند ارز", regime_gate(base, btc_trend=True, coin_adx=25)),
    ("+ روند بلندمدت بیت‌کوین + ADX بیت‌کوین ≥ 25", regime_gate(base, btc_adx=25, btc_trend=True)),
]


def main():
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(bt.fetch_all, cs.COINS))
    data = {c: r for c, r in data.items() if len(r) > bt.WIN + 200}
    btc = data["BTC"]
    btc_tr, btc_fast = {}, {}
    for i in range(bt.WIN, len(btc)):
        w = btc[i - bt.WIN:i]
        btc_tr[btc[i]["t"]] = cs.h1_trend(w)
        btc_fast[btc[i]["t"]] = b2.fast_trend(w)
    breg = Regime(btc)
    allc = []
    t0 = time.time()
    for c, rows in data.items():
        cand = b2.candidates2(c, rows, btc_tr, btc_fast)
        creg = Regime(rows)
        for s in cand:
            s["bR"] = breg.at(s["cur"]["t"])
            s["cR"] = creg.at(s["cur"]["t"])
        allc.append((c, rows, cand))
        print(c, len(cand), "t=%.0fs" % (time.time() - t0))
    days = bt.DAYS - 5
    lines = []
    for name, fn in VARIANTS:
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
            k = t.strftime("%y%m")
            months[k] = months.get(k, 0) + r
        mtxt = " / ".join("%+.0f" % months[k] for k in sorted(months))
        lines.append("%s\n   %d معامله (روزی %.1f) | برد %d٪ | میانگین %+.2f | مجموع %+.1f | ضریب سود %.2f\n   ماه‌به‌ماه: %s" % (
            name, n, n / days, round(100 * wins / n), tot / n, tot, pos / neg if neg else 99, mtxt))
        print(lines[-1])
    msg = ("🧪 آزمایش فیلتر وضعیت بازار روی استراتژی Order Block (%d روز، %d ارز، با کارمزد)\n"
           "اعداد بر حسب واحد ریسک. «ماه‌به‌ماه» از قدیمی به جدید؛ هرچه ماه‌های مثبت بیشتر، پایدارتر.\n\n" % (days, len(data))
           + "\n".join(lines) +
           "\n\n⚠️ هرچه فیلتر بیشتر، خطر «جور شدن با داده» بیشتر. قطعی نیست.")
    cs.send_report(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش پنجم خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
