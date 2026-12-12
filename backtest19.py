import time
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import crypto_signals as cs
from concurrent.futures import ThreadPoolExecutor

UTC = timezone.utc
NY = ZoneInfo("America/New_York")
COINS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK"]
START = datetime(2024, 1, 1, tzinfo=UTC)
SPLIT = datetime(2025, 7, 1, tzinfo=UTC)
FEE = 0.0008
HOLD = 16

FOMC = ["2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18",
        "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
        "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28"]
CPI = ["2024-01-11", "2024-02-13", "2024-03-12", "2024-04-10", "2024-05-15", "2024-06-12", "2024-07-11", "2024-08-14",
       "2024-09-11", "2024-10-10", "2024-11-13", "2024-12-11", "2025-01-15", "2025-02-12", "2025-03-12", "2025-04-10",
       "2025-05-13", "2025-06-11", "2025-07-15", "2025-08-12", "2025-09-11", "2025-12-18"]


def et_utc(d, h, m):
    y, mo, da = [int(x) for x in d.split("-")]
    return datetime(y, mo, da, h, m, tzinfo=NY).astimezone(UTC)


def first_fridays():
    out = []
    for y in (2024, 2025, 2026):
        for mo in range(1, 13):
            d = date(y, mo, 1)
            while d.weekday() != 4:
                d += timedelta(days=1)
            out.append(d.isoformat())
    return out


def events(now):
    ev = []
    for d in FOMC:
        ev.append(("FOMC", et_utc(d, 14, 0)))
    for d in CPI:
        ev.append(("CPI", et_utc(d, 8, 30)))
    for d in first_fridays():
        ev.append(("NFP", et_utc(d, 8, 30)))
    return sorted([e for e in ev if START < e[1] < now - timedelta(hours=6)], key=lambda x: x[1])


def fetch15(coin):
    end = int(time.time() * 1000)
    t = int(START.timestamp() * 1000)
    out = []
    while t < end:
        url = "https://data-api.binance.vision/api/v3/klines?symbol=%sUSDT&interval=15m&startTime=%d&limit=1000" % (coin, t)
        try:
            d = cs.http_get(url)
        except Exception as e:
            print("fetch failed", coin, str(e)[:60])
            break
        if not d:
            break
        out += [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
        t = int(d[-1][0]) + 15 * 60 * 1000
        if len(d) < 1000:
            break
    return coin, out[:-1]


def atr_before(rows, i, n=14):
    if i < n + 1:
        return None
    s = 0.0
    for k in range(i - n, i):
        x, p = rows[k], rows[k - 1]
        s += max(x["h"] - x["l"], abs(x["h"] - p["c"]), abs(x["l"] - p["c"]))
    return s / n


def sim(rows, i, d, atr, tp):
    entry = rows[i + 1]["o"]
    risk = 1.5 * atr
    sl = entry - d * risk
    tgt = entry + d * risk * tp
    cost = FEE * entry / risk
    end = min(len(rows), i + 1 + HOLD)
    for k in range(i + 1, end):
        x = rows[k]
        if (x["l"] <= sl) if d == 1 else (x["h"] >= sl):
            return -1.0 - cost
        if (x["h"] >= tgt) if d == 1 else (x["l"] <= tgt):
            return tp - cost
    return d * (rows[end - 1]["c"] - entry) / risk - cost


def collect(data, evs):
    res = []
    react = {}
    for coin, rows in data.items():
        idx = {x["t"]: i for i, x in enumerate(rows)}
        for kind, T in evs:
            i = idx.get(T)
            if i is None or i + HOLD + 2 >= len(rows) or i < 120:
                continue
            a = atr_before(rows, i)
            if not a:
                continue
            x = rows[i]
            body = x["c"] - x["o"]
            typ = sum(y["h"] - y["l"] for y in rows[i - 96:i]) / 96
            react.setdefault(coin, []).append((x["h"] - x["l"]) / typ if typ else 0)
            res.append({"coin": coin, "kind": kind, "t": T, "i": i, "rows": rows, "a": a, "body": body})
    return res, react


def run(items, K, tp, follow):
    out = []
    for e in items:
        if abs(e["body"]) < K * e["a"]:
            continue
        d = 1 if e["body"] > 0 else -1
        if not follow:
            d = -d
        out.append((e["t"], sim(e["rows"], e["i"], d, e["a"], tp), e["coin"], e["kind"]))
    return out


def st(v):
    n = len(v)
    if not n:
        return None
    pos = sum(r for _, r, _, _ in v if r > 0)
    neg = -sum(r for _, r, _, _ in v if r < 0)
    return {"n": n, "avg": sum(r for _, r, _, _ in v) / n, "pf": pos / neg if neg else 9.99,
            "win": round(100 * sum(1 for _, r, _, _ in v if r > 0) / n)}


def fmt(tag, s):
    if not s:
        return "%s: بدون معامله" % tag
    return "%s: %d معامله | برد %d٪ | میانگین %+.2f | ضریب %.2f" % (tag, s["n"], s["win"], s["avg"], s["pf"])


def main():
    now = datetime.now(UTC)
    cs.send_report("🔬 آزمایش ترید خبری کریپتو شروع شد: اشتغال (NFP)، تورم (CPI)، نرخ بهره (FOMC) از ۲۰۲۴. ورود بعد از بسته شدن اولین کندل ۱۵ دقیقه‌ای بعد از خبر.")
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(fetch15, COINS))
    data = {c: r for c, r in data.items() if len(r) > 5000}
    evs = events(now)
    items, react = collect(data, evs)
    if not items:
        cs.send_report("⚠️ داده‌ی کافی نبود")
        return
    nev = len(set(e["t"] for e in items))
    combos = []
    for K in (0.5, 1.0, 1.5):
        for tp in (1.0, 2.0):
            for follow in (True, False):
                v = run(items, K, tp, follow)
                tr = [x for x in v if x[0] < SPLIT]
                te = [x for x in v if x[0] >= SPLIT]
                combos.append(((K, tp, follow), v, st(v), st(tr), st(te)))
    L = ["📊 ترید خبری کریپتو | %d رویداد (%d ارز)، کندل ۱۵ دقیقه‌ای، هزینه‌ی رفت‌وبرگشت %.2f٪" % (nev, len(data), FEE * 100),
         "تاریخ اشتغال با قاعده‌ی «جمعه‌ی اول ماه» ساخته شده و ممکن است چند مورد دقیق نباشد.", ""]
    for (K, tp, follow), v, s, a, b in combos:
        L.append("%s | کندل اول بزرگ‌تر از %.1f ATR | هدف %.0f برابر ریسک" % ("هم‌جهت با کندل" if follow else "برعکس کندل", K, tp))
        L.append(fmt("   کل", s))
        L.append("   ۶۰٪ اول (تا ژوئن ۲۰۲۵): %s | آخر: %s" % (
            ("%+.2f (%d)" % (a["avg"], a["n"])) if a else "-", ("%+.2f (%d)" % (b["avg"], b["n"])) if b else "-"))
    mean_all = sum(c[2]["avg"] for c in combos if c[2]) / max(1, sum(1 for c in combos if c[2]))
    L += ["", "میانگین همه‌ی ترکیب‌ها: %+.3f واحد ریسک" % mean_all]
    cs.send_report("\n".join(L)[:3900])

    ok = [c for c in combos if c[3] and c[4] and c[3]["avg"] > 0.05 and c[4]["avg"] > 0.05 and c[2]["pf"] >= 1.15 and c[2]["n"] >= 100]
    pool = [c for c in (ok or combos) if c[2] and c[3] and c[2]["n"] >= 30] or combos
    best = max(pool, key=lambda c: (c[3]["avg"] if c[3] else -9))
    (K, tp, follow), v, s, a, b = best
    M = ["%s بهترین ترکیب (بر پایه‌ی ۶۰٪ اول): %s | بیش از %.1f ATR | هدف %.0f" % (
        "✅" if ok else "❌ هیچ ترکیبی هر دو بخش را قبول نشد. به‌هرحال", "هم‌جهت" if follow else "برعکس", K, tp)]
    M.append(fmt("کل", s))
    M.append("")
    M.append("🪙 بر اساس ارز (واکنش = اندازه‌ی کندل خبر نسبت به کندل‌های معمولی همان ساعت):")
    rows_ = []
    for coin in data:
        vc = [x for x in v if x[2] == coin]
        sc = st(vc)
        r = react.get(coin, [])
        rr = sum(r) / len(r) if r else 0
        te = st([x for x in vc if x[0] >= SPLIT])
        rows_.append((sc["avg"] if sc else -9, coin, sc, rr, te))
    for _, coin, sc, rr, te in sorted(rows_, reverse=True):
        M.append("%s | واکنش %.1f برابر | %s | آزمون ۴۰٪ آخر: %s" % (
            coin, rr, ("%d معامله، میانگین %+.2f، برد %d٪" % (sc["n"], sc["avg"], sc["win"])) if sc else "بدون معامله",
            ("%+.2f (%d)" % (te["avg"], te["n"])) if te else "-"))
    M.append("")
    M.append("📅 بر اساس نوع خبر:")
    for kind in ("FOMC", "CPI", "NFP"):
        M.append(fmt(kind, st([x for x in v if x[3] == kind])))
    M.append("")
    M.append("⚠️ نمونه کم است (هر ارز حدود چند ده معامله). انتخاب بهترین ارز بین ۹ ارز خودش یک سوگیری دارد؛ فقط ستون «آزمون ۴۰٪ آخر» را جدی بگیر.")
    cs.send_report("\n".join(M)[:3900])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:300])
        try:
            cs.send_report("⚠️ آزمایش ترید خبری خطا داد: %s" % type(e).__name__)
        except Exception:
            pass
        raise SystemExit(1)
