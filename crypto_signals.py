import os, json, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

COINS = ["BTC", "ETH", "SOL", "XAUT"]
DIGITAL_GOLD = {"PAXG", "XAUT"}
CHANNEL_V = "B"
RESET_ID = "2026-12-11"
STATE_FILE = "crypto_state.json"
SWING_N = 2
MAX_AGE = 192
MAX_GAP = 60
IMPULSE_ATR = 1.2
SL_BUFFER_ATR = 0.25
MAX_R_ATR = 4.0
EMA_N = 50
MAX_SEND = 3
CONFIRM_BARS = 6
WIDE_SL_ATR = 0.6
MAX_PER_DAY = 12
UTC = timezone.utc


def utcnow():
    return datetime.now(UTC)


def http_get(url):
    for attempt in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 0:
                time.sleep(2)
                continue
            raise


def http_post(url, data):
    req = urllib.request.Request(url, data=json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def send_bale(text):
    url = "https://tapi.bale.ai/bot%s/sendMessage" % os.environ["BALE_TOKEN"]
    r = http_post(url, {"chat_id": os.environ["BALE_CHAT_ID"], "text": text})
    return bool(r.get("ok"))


def send_report(text):
    token = os.environ.get("REPORT_BALE_TOKEN") or os.environ["BALE_TOKEN"]
    chat = os.environ.get("REPORT_CHAT_ID") or os.environ["BALE_CHAT_ID"]
    url = "https://tapi.bale.ai/bot%s/sendMessage" % token
    try:
        r = http_post(url, {"chat_id": chat, "text": text})
        print("report resp:", str(r)[:200])
        return bool(r.get("ok"))
    except Exception as e:
        print("report send failed:", str(e)[:100])
        return False


def cd(ts, o, h, l, c):
    return {"t": datetime.fromtimestamp(float(ts), UTC), "o": float(o),
            "h": float(h), "l": float(l), "c": float(c)}


def k_binance(host):
    def f(coin):
        d = http_get("https://%s/api/v3/klines?symbol=%sUSDT&interval=15m&limit=500" % (host, coin))
        return [cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
    return f


def k_okx(coin):
    d = http_get("https://www.okx.com/api/v5/market/candles?instId=%s-USDT&bar=15m&limit=300" % coin)
    if d.get("code") != "0":
        raise ValueError("okx " + str(d.get("msg", ""))[:60])
    rows = [cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d["data"]]
    return rows[::-1]


def k_bybit(coin):
    d = http_get("https://api.bybit.com/v5/market/kline?category=spot&symbol=%sUSDT&interval=15&limit=500" % coin)
    if d.get("retCode") != 0:
        raise ValueError("bybit " + str(d.get("retMsg", ""))[:60])
    rows = [cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d["result"]["list"]]
    return rows[::-1]


def k_kucoin(coin):
    d = http_get("https://api.kucoin.com/api/v1/market/candles?type=15min&symbol=%s-USDT" % coin)
    if d.get("code") != "200000":
        raise ValueError("kucoin " + str(d.get("msg", ""))[:60])
    rows = [cd(x[0], x[1], x[3], x[4], x[2]) for x in d["data"]]
    return rows[::-1]


SOURCES = [
    ("binance-vision", k_binance("data-api.binance.vision")),
    ("binance", k_binance("api.binance.com")),
    ("okx", k_okx),
    ("bybit", k_bybit),
    ("kucoin", k_kucoin),
]
dead = {}
errors = {}


def fetch_coin(coin):
    for name, fn in SOURCES:
        if dead.get(name, 0) >= 3:
            continue
        try:
            cs = fn(coin)
            cs.sort(key=lambda x: x["t"])
            if len(cs) >= 250:
                return coin, name, cs
        except urllib.error.HTTPError as e:
            errors.setdefault(name, "HTTP %d" % e.code)
            if e.code in (403, 418, 451):
                dead[name] = dead.get(name, 0) + 3
            elif e.code not in (400, 404):
                dead[name] = dead.get(name, 0) + 1
        except Exception as e:
            errors.setdefault(name, type(e).__name__ + " " + str(e)[:50])
            dead[name] = dead.get(name, 0) + 1
    return coin, None, None


def flip(cs):
    return [{"t": x["t"], "o": -x["o"], "h": -x["l"], "l": -x["h"], "c": -x["c"]} for x in cs]


def calc_atr(cs, n=14):
    trs = []
    for i in range(1, len(cs)):
        p = cs[i - 1]["c"]
        x = cs[i]
        trs.append(max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p)))
    last = trs[-n:]
    return sum(last) / len(last)


def h1_trend(c):
    buckets = {}
    for x in c:
        buckets.setdefault(x["t"].replace(minute=0, second=0), []).append(x)
    hs = [buckets[k][-1]["c"] for k in sorted(buckets) if len(buckets[k]) == 4]
    if len(hs) < EMA_N + 5:
        return 0
    ema = sum(hs[:EMA_N]) / EMA_N
    kf = 2 / (EMA_N + 1)
    for p in hs[EMA_N:]:
        ema = p * kf + ema * (1 - kf)
    return 1 if hs[-1] > ema else -1


def find_bull(c, cur, a):
    n = SWING_N
    L = len(c)
    found = {}
    for s in range(L - n - 1, n - 1, -1):
        hs = c[s]["h"]
        if not all(c[j]["h"] < hs for j in range(s - n, s)):
            continue
        if not all(c[j]["h"] <= hs for j in range(s + 1, s + n + 1)):
            continue
        k = None
        for t in range(s + n + 1, min(L, s + n + 1 + MAX_GAP)):
            if c[t]["c"] > hs:
                k = t
                break
        if k is None or k < L - MAX_AGE:
            continue
        lw = min(range(s, k + 1), key=lambda t: c[t]["l"])
        j = None
        for t in range(lw, max(-1, lw - 4), -1):
            if c[t]["c"] < c[t]["o"]:
                j = t
                break
        if j is None or j in found:
            continue
        top = max(c[t]["h"] for t in range(lw, k + 1))
        if top - c[lw]["l"] < IMPULSE_ATR * a:
            continue
        lo, hi = c[j]["l"], c[j]["h"]
        fresh = True
        for t in range(k + 1, L):
            if c[t]["c"] < lo or c[t]["l"] <= hi:
                fresh = False
                break
        if not fresh:
            continue
        if cur["l"] <= hi and cur["c"] >= lo:
            found[j] = {"lo": lo, "hi": hi, "time": c[j]["t"]}
    return list(found.values())


def build_signals(coin, c, cur, a, flipped):
    cts = cur["t"].isoformat()
    res = []
    for z in find_bull(c, cur, a):
        entry = cur["c"]
        sl = z["lo"] - SL_BUFFER_ATR * a
        r = entry - sl
        if r <= 0 or r > MAX_R_ATR * a:
            continue
        tps = [entry + r * m for m in (1, 2, 3)]
        lo, hi = z["lo"], z["hi"]
        if flipped:
            entry, sl, tps, lo, hi = -entry, -sl, [-x for x in tps], -hi, -lo
        res.append({
            "coin": coin, "dir": "SELL" if flipped else "BUY",
            "key": "%s-%s-%s" % ("S" if flipped else "B", coin, z["time"].isoformat()),
            "entry": entry, "sl": sl, "tps": tps, "lo": lo, "hi": hi, "ct": cts,
        })
    return res


def fmt(p):
    a = abs(p)
    if a >= 1000:
        d = 2
    elif a >= 10:
        d = 3
    elif a >= 1:
        d = 4
    elif a >= 0.1:
        d = 5
    elif a >= 0.01:
        d = 6
    else:
        d = 8
    return ("%." + str(d) + "f") % p


def h4_trend(c):
    b = {}
    for x in c:
        b.setdefault((x["t"].date(), x["t"].hour // 4), []).append(x)
    cl = [b[k][-1]["c"] for k in sorted(b) if len(b[k]) == 16]
    if len(cl) < 25:
        return 0
    ema = sum(cl[:21]) / 21
    kf = 2 / 22
    for p in cl[21:]:
        ema = p * kf + ema * (1 - kf)
    return 1 if cl[-1] > ema else -1


def ema_series(vals, n):
    if len(vals) < n:
        return []
    e = sum(vals[:n]) / n
    k = 2 / (n + 1)
    out = [e]
    for p in vals[n:]:
        e = p * k + e * (1 - k)
        out.append(e)
    return out


def fast_trend(c):
    """Faster H1 trend: price vs EMA50, EMA21 vs EMA50, EMA50 slope over the last 6 hours."""
    b = {}
    for x in c:
        b.setdefault(x["t"].replace(minute=0, second=0), []).append(x)
    hs = [b[k][-1]["c"] for k in sorted(b) if len(b[k]) == 4]
    e50 = ema_series(hs, 50)
    e21 = ema_series(hs, 21)
    if len(e50) < 8:
        return 0
    p = hs[-1]
    a50, a21 = e50[-1], e21[-1]
    slope = a50 - e50[-7]
    if p > a50 and a21 > a50 and slope > 0:
        return 1
    if p < a50 and a21 < a50 and slope < 0:
        return -1
    return 0


def fetch_btc_h1():
    """BTC 1h candles (needed for the EMA200 / ADX market regime). Returns None on failure."""
    urls = [
        ("https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=400", "bn"),
        ("https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=400", "bn"),
        ("https://api.bybit.com/v5/market/kline?category=spot&symbol=BTCUSDT&interval=60&limit=400", "by"),
    ]
    for url, kind in urls:
        try:
            d = http_get(url)
            if kind == "bn":
                rows = [cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
            else:
                rows = [cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d["result"]["list"]][::-1]
            rows.sort(key=lambda x: x["t"])
            if len(rows) >= 250:
                return rows
        except Exception as e:
            print("btc h1 fetch failed:", type(e).__name__, str(e)[:60])
    return None


def rma(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    e = sum(vals[:n]) / n
    out[n - 1] = e
    for i in range(n, len(vals)):
        e = (e * (n - 1) + vals[i]) / n
        out[i] = e
    return out


def adx_last(rows, n=14):
    if len(rows) < 3 * n:
        return None
    tr, pdm, mdm = [rows[0]["h"] - rows[0]["l"]], [0.0], [0.0]
    for i in range(1, len(rows)):
        p = rows[i - 1]
        x = rows[i]
        tr.append(max(x["h"] - x["l"], abs(x["h"] - p["c"]), abs(x["l"] - p["c"])))
        up, dn = x["h"] - p["h"], p["l"] - x["l"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
    a, ps, ms = rma(tr, n), rma(pdm, n), rma(mdm, n)
    dx = []
    for i in range(len(rows)):
        if a[i] in (None, 0) or ps[i] is None:
            continue
        pdi, mdi = 100 * ps[i] / a[i], 100 * ms[i] / a[i]
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0)
    r = rma(dx, n)
    return r[-1] if r and r[-1] is not None else None


def btc_regime(h1, t):
    """(ADX, long-term trend) from BTC 1h bars fully completed before candle time t."""
    lim = t.replace(minute=0, second=0) - timedelta(hours=1)
    bars = [x for x in h1 if x["t"] <= lim]
    if len(bars) < 210:
        return None, 0
    c = [x["c"] for x in bars]
    e50 = ema_series(c, 50)[-1]
    e200 = ema_series(c, 200)[-1]
    if c[-1] > e200 and e50 > e200:
        tr = 1
    elif c[-1] < e200 and e50 < e200:
        tr = -1
    else:
        tr = 0
    return adx_last(bars), tr


def rejection_signal(z, a, cur, price):
    """Signal on the zone-touch candle itself, only if it closed back out of the zone in signal direction."""
    buy = z["dir"] == "BUY"
    if buy and not (cur["c"] > z["hi"] and cur["c"] > cur["o"]):
        return None
    if (not buy) and not (cur["c"] < z["lo"] and cur["c"] < cur["o"]):
        return None
    if abs(cur["c"] - z["sl"]) > MAX_R_ATR * a:
        return None
    sg = final_signal({"coin": z["coin"], "dir": z["dir"], "key": z["key"], "lo": z["lo"],
                       "hi": z["hi"], "atr": a}, cur)
    if not sg:
        return None
    r = abs(sg["entry"] - sg["sl"])
    if abs(price - sg["entry"]) > 0.5 * r:
        return None
    return sg


def final_signal(p, x):
    buy = p["dir"] == "BUY"
    entry = x["c"]
    sl = (p["lo"] - WIDE_SL_ATR * p["atr"]) if buy else (p["hi"] + WIDE_SL_ATR * p["atr"])
    r = abs(entry - sl)
    if r <= 0 or r > MAX_R_ATR * 1.3 * p["atr"]:
        return None
    if (buy and entry <= sl) or ((not buy) and entry >= sl):
        return None
    sg = 1 if buy else -1
    return {"coin": p["coin"], "dir": p["dir"], "key": p["key"], "entry": entry, "sl": sl,
            "tps": [entry + sg * r * m for m in (1, 2, 3)], "lo": p["lo"], "hi": p["hi"],
            "ct": x["t"].isoformat()}


def format_msg(s, now):
    buy = s["dir"] == "BUY"
    tehran = (now + timedelta(hours=3, minutes=30)).strftime("%H:%M")
    risk = abs(s["entry"] - s["sl"]) / s["entry"] * 100
    text = (
        "🪙 کریپتو | %s سیگنال %s %s/USDT - M15\n\n"
        "📍 ورود: %s\n"
        "🛑 حد ضرر: %s (%.1f٪ فاصله)\n"
        "🎯 TP1: %s\n"
        "🎯 TP2: %s\n"
        "🎯 TP3: %s\n\n"
        "📦 ناحیه Order Block: %s تا %s\n"
        "✔️ تأییدشده: کندل ناحیه در جهت سیگنال بسته شد\n"
        "⏰ ساعت تهران: %s\n\n"
    ) % ("🟢" if buy else "🔴", "خرید" if buy else "فروش", s["coin"],
         fmt(s["entry"]), fmt(s["sl"]), risk, fmt(s["tps"][0]), fmt(s["tps"][1]),
         fmt(s["tps"][2]), fmt(s["lo"]), fmt(s["hi"]), tehran)
    if s["coin"] in DIGITAL_GOLD:
        text += "ℹ️ این طلای دیجیتاله و قیمتش با XAUUSD متاتریدر چند دلار فرق داره.\n"
    lev = max(1, min(10, int(20 / max(risk, 0.05))))
    text += "⚙️ اهرم پیشنهادی: %dx (ایزوله / Isolated)\n" % lev
    text += "💥 اگر حد ضرر بخوره، حدود %d٪ از مارجین همین معامله از دست می‌ره.\n\n" % round(ris
