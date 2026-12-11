import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

SYMBOL = "XAU/USD"
STATE_FILE = "gold_state.json"
SWING_N = 2
MAX_AGE = 192
MAX_GAP = 60
IMPULSE_ATR = 1.2
SL_BUFFER_ATR = 0.25
MAX_R_ATR = 4.0
EMA_N = 50
UTC = timezone.utc

CAL_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
PRE_NEWS_MIN = 15
POST_NEWS_MIN = 60
WARN_BEFORE_MIN = 60
NEWS_RANGE_ATR = 0.7
NEWS_BODY_RATIO = 0.35
NEWS_MAX_R_ATR = 6.0
CONFIRM_BARS = 6
WIDE_SL_ATR = 0.6

TITLES_FA = [
    ("non-farm", "اشتغال غیرکشاورزی (NFP)"),
    ("nonfarm", "اشتغال غیرکشاورزی (NFP)"),
    ("core cpi", "تورم هسته‌ی آمریکا (Core CPI)"),
    ("cpi", "تورم آمریکا (CPI)"),
    ("core pce", "تورم PCE هسته"),
    ("pce", "تورم PCE"),
    ("ppi", "تورم تولیدکننده (PPI)"),
    ("federal funds rate", "نرخ بهره‌ی فدرال رزرو"),
    ("fomc", "بیانیه/صورت‌جلسه‌ی فدرال رزرو (FOMC)"),
    ("powell", "سخنرانی رئیس فدرال رزرو"),
    ("unemployment claims", "بیمه‌ی بیکاری هفتگی"),
    ("unemployment rate", "نرخ بیکاری"),
    ("adp", "اشتغال بخش خصوصی (ADP)"),
    ("jolts", "فرصت‌های شغلی (JOLTS)"),
    ("ism", "شاخص ISM"),
    ("retail sales", "فروش خرده‌فروشی"),
    ("gdp", "تولید ناخالص داخلی (GDP)"),
    ("speaks", "سخنرانی مقام مهم"),
]


def http_json(url, data=None):
    req = urllib.request.Request(url)
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def fetch_candles():
    q = urllib.parse.urlencode({
        "symbol": SYMBOL, "interval": "15min", "outputsize": 600,
        "timezone": "UTC", "order": "ASC", "apikey": os.environ["TWELVE_KEY"],
    })
    d = http_json("https://api.twelvedata.com/time_series?" + q)
    if d.get("status") == "error" or "values" not in d:
        raise RuntimeError("Twelve Data error: " + str(d.get("message", d))[:200])
    out = []
    for v in d["values"]:
        out.append({
            "t": datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC),
            "o": float(v["open"]), "h": float(v["high"]),
            "l": float(v["low"]), "c": float(v["close"]),
        })
    out.sort(key=lambda x: x["t"])
    return out


def send_bale(text):
    url = "https://tapi.bale.ai/bot%s/sendMessage" % os.environ["BALE_TOKEN"]
    r = http_json(url, {"chat_id": os.environ["BALE_CHAT_ID"], "text": text})
    return bool(r.get("ok"))


def send_news(text):
    tok = os.environ.get("NEWS_BALE_TOKEN")
    chat = os.environ.get("NEWS_CHAT_ID")
    if not tok or not chat:
        return send_bale(text)
    url = "https://tapi.bale.ai/bot%s/sendMessage" % tok
    try:
        r = http_json(url, {"chat_id": chat, "text": text})
        print("news resp:", str(r)[:150])
        return bool(r.get("ok"))
    except Exception as e:
        print("news send failed:", str(e)[:100])
        return False


def fetch_calendar():
    req = urllib.request.Request(CAL_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    out = []
    for e in data:
        if e.get("country") == "USD" and e.get("impact") == "High":
            t = datetime.fromisoformat(e["date"]).astimezone(UTC)
            out.append({"title": e.get("title", ""), "t": t.isoformat()})
    return out


def get_events(state, now):
    changed = False
    cal = state.get("cal") or {}
    fetched = cal.get("fetched")
    fresh = bool(fetched) and now - datetime.fromisoformat(fetched) < timedelta(hours=6)
    tried = state.get("cal_try")
    recent = bool(tried) and now - datetime.fromisoformat(tried) < timedelta(minutes=30)
    if not fresh and not recent:
        state["cal_try"] = now.isoformat()
        changed = True
        try:
            cal = {"fetched": now.isoformat(), "events": fetch_calendar()}
            state["cal"] = cal
            print("calendar ok:", len(cal["events"]), "events")
        except Exception as e:
            print("calendar error:", str(e)[:120])
    events = []
    for e in cal.get("events", []):
        events.append((datetime.fromisoformat(e["t"]), e["title"]))
    events.sort()
    return events, changed


def title_fa(t):
    low = t.lower()
    for k, v in TITLES_FA:
        if k in low:
            return v
    return t


def tehran_hm(t):
    return (t + timedelta(hours=3, minutes=30)).strftime("%H:%M")


def active_news(events, now):
    for t, title in events:
        if t - timedelta(minutes=PRE_NEWS_MIN) <= now <= t + timedelta(minutes=POST_NEWS_MIN):
            return title_fa(title)
    return None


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


def build_signals(c, cur, a, flipped):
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
            "dir": "SELL" if flipped else "BUY",
            "key": ("S-" if flipped else "B-") + z["time"].isoformat(),
            "entry": entry, "sl": sl, "tps": tps, "lo": lo, "hi": hi,
            "ct": cur["t"].isoformat(),
        })
    return res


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

def check_pending(p, closed):
    """wait / drop / go. Confirmation = closed candle after the touch candle that closes
    beyond the zone in the signal direction."""
    buy = p["dir"] == "BUY"
    ct = datetime.fromisoformat(p["ct"])
    after = [x for x in closed if x["t"] > ct][:CONFIRM_BARS]
    for x in after:
        if buy:
            if x["c"] < p["lo"]:
                return "drop", None
            if x["c"] > p["hi"] and x["c"] > x["o"]:
                return "go", x
        else:
            if x["c"] > p["hi"]:
                return "drop", None
            if x["c"] < p["lo"] and x["c"] < x["o"]:
                return "go", x
    if len(after) >= CONFIRM_BARS:
        return "drop", None
    return "wait", None


def final_signal(p, x):
    buy = p["dir"] == "BUY"
    entry = x["c"]
    sl = (p["lo"] - WIDE_SL_ATR * p["atr"]) if buy else (p["hi"] + WIDE_SL_ATR * p["atr"])
    r = abs(entry - sl)
    if r <= 0 or r > MAX_R_ATR * 1.3 * p["atr"]:
        return None
    sg = 1 if buy else -1
    return {"dir": p["dir"], "key": p["key"], "entry": entry, "sl": sl,
            "tps": [entry + sg * r * m for m in (1, 2, 3)], "lo": p["lo"], "hi": p["hi"],
            "confirmed": True}


def news_signals(closed, cur, a, events, now, trend=0):
    res = []
    for t, title in events:
        if not (t + timedelta(minutes=15) <= now <= t + timedelta(minutes=75)):
            continue
        start = t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)
        cand = [x for x in closed if x["t"] == start]
        if not cand:
            continue
        x = cand[0]
        rng = x["h"] - x["l"]
        body = abs(x["c"] - x["o"])
        if rng < NEWS_RANGE_ATR * a or body < NEWS_BODY_RATIO * rng:
            continue
        mid = (x["h"] + x["l"]) / 2
        buy = x["c"] > x["o"]
        if (buy and trend != 1) or ((not buy) and trend != -1):
            continue
        if buy and cur["c"] < mid or (not buy) and cur["c"] > mid:
            continue
        entry = cur["c"]
        if buy:
            sl = x["l"] - SL_BUFFER_ATR * a
            r = entry - sl
        else:
            sl = x["h"] + SL_BUFFER_ATR * a
            r = sl - entry
        if r <= 0 or r > NEWS_MAX_R_ATR * a:
            continue
        sgn = 1 if buy else -1
        res.append({
            "dir": "BUY" if buy else "SELL",
            "key": "X-" + t.isoformat(),
            "entry": entry, "sl": sl,
            "tps": [entry + sgn * r * m for m in (1, 2, 3)],
            "lo": x["l"], "hi": x["h"], "news": title_fa(title), "kind": "momentum",
        })
    return res


def format_msg(s, now):
    buy = s["dir"] == "BUY"
    tehran = tehran_hm(now)
    icon = "🟢" if buy else "🔴"
    word = "خرید" if buy else "فروش"
    if s.get("kind") == "momentum":
        head = "⚡ %s سیگنال خبری %s طلا (XAUUSD) - M15\n📰 خبر: %s\n(ادامه‌ی حرکت بعد از انتشار خبر)\n\n" % (icon, word, s["news"])
        zone = "📦 کندل خبر: %.2f تا %.2f\n" % (s["lo"], s["hi"])
        warn = "⚠️ زمان خبر نوسان و اسلیپیج بالاست. حجم رو کم کن و قیمت MT5 رو چک کن. سیگنال تضمینی نیست."
    else:
        head = "%s سیگنال %s طلا (XAUUSD) - M15\n\n" % (icon, word)
        if s.get("news"):
            head = "⚡ %s سیگنال %s در زمان خبر - M15\n📰 خبر: %s\n\n" % (icon, word, s["news"])
        zone = "📦 ناحیه Order Block: %.2f تا %.2f\n" % (s["lo"], s["hi"])
        if s.get("confirmed"):
            zone += "✔️ تأییدشده: کندل بسته‌شده در جهت سیگنال\n"
        warn = "⚠️ قبل از ورود قیمت MT5 خودت رو چک کن. سیگنال تضمینی نیست، ریسک رو کم نگه دار."
        if s.get("news"):
            warn = "⚠️ الان زمان خبر مهمه و نوسان بالاست. حجم رو کم کن. سیگنال تضمینی نیست."
    return (head +
            "📍 ورود: %.2f\n🛑 حد ضرر: %.2f\n🎯 TP1: %.2f\n🎯 TP2: %.2f\n🎯 TP3: %.2f\n\n" % (
                s["entry"], s["sl"], s["tps"][0], s["tps"][1], s["tps"][2]) +
            zone + "⏰ ساعت تهران: %s\n\n" % tehran + warn)


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"sent": []}


def news_notices(state, events, now):
    out = []
    today = (now + timedelta(hours=3, minutes=30)).date()
    dkey = "D-" + today.isoformat()
    if now.hour >= 3 and dkey not in state["sent"]:
        todays = [(t, n) for t, n in events if (t + timedelta(hours=3, minutes=30)).date() == today and t > now]
        if todays:
            lines = ["📅 خبرهای مهم امروز (تأثیرگذار روی طلا):", ""]
            seen = set()
            for t, n in todays:
                row = "• ساعت %s تهران: %s" % (tehran_hm(t), title_fa(n))
                if row in seen:
                    continue
                seen.add(row)
                lines.append(row)
            lines += ["", "⚠️ نزدیک این ساعت‌ها نوسان بالاست. سیگنال‌های اون بازه با برچسب ⚡ خبری می‌آد."]
            out.append((dkey, "\n".join(lines)))
        else:
            state["sent"].append(dkey)
    groups = {}
    for t, n in events:
        names = groups.setdefault(t, [])
        fa = title_fa(n)
        if fa not in names:
            names.append(fa)
    for t in sorted(groups):
        k = "N-" + t.isoformat()
        d = t - now
        if timedelta(0) < d <= timedelta(minutes=WARN_BEFORE_MIN) and k not in state["sent"]:
            out.append((k, "⏳ تا %d دقیقه‌ی دیگه خبر مهم: %s\nساعت %s تهران.\nحرکت شدید ممکنه؛ احتیاط کن." % (
                max(1, int(d.total_seconds() // 60)), " + ".join(groups[t]), tehran_hm(t))))
    return out


def utcnow():
    return datetime.now(UTC)


def main():
    now = utcnow()
    candles = fetch_candles()
    cur = candles[-1]
    if os.environ.get("TEST_MODE") == "1":
        ok = send_bale("✅ تست ربات سیگنال طلا\nقیمت فعلی XAUUSD: %.2f" % cur["c"])
        print("test sent:", ok)
        return
    if now - cur["t"] > timedelta(minutes=30):
        print("market closed or stale data")
        return
    closed = candles[:-1]
    a = calc_atr(closed)
    trend = h1_trend(closed)
    print("price %.2f atr %.2f h1trend %d" % (cur["c"], a, trend))

    state = load_state()
    state.setdefault("sent", [])
    events, changed = get_events(state, now)

    for k, text in news_notices(state, events, now):
        if send_bale(text):
            state["sent"].append(k)
            changed = True
            print("notice sent", k)

    nw = active_news(events, now)
    h4 = h4_trend(closed)
    ok_trend = trend != 0 and h4 == trend
    print("h4trend %d aligned %s" % (h4, ok_trend))

    pend = state.setdefault("pending", [])
    signals = []
    keep = []
    for p in pend:
        what, x = check_pending(p, closed)
        if what == "wait":
            keep.append(p)
        else:
            state["sent"].append("P-" + p["key"])
            if what == "go" and ok_trend and ((p["dir"] == "BUY") == (trend == 1)):
                sg = final_signal(p, x)
                if sg:
                    if nw:
                        sg["news"] = nw
                    signals.append(sg)
    if len(keep) != len(pend):
        changed = True
    pend = keep
    if ok_trend:
        found = build_signals(closed, cur, a, False) if trend == 1 else \
            build_signals(flip(closed), flip([cur])[0], a, True)
        have = set(p["key"] for p in pend)
        for z in found:
            if z["key"] in state["sent"] or ("P-" + z["key"]) in state["sent"] or z["key"] in have:
                continue
            pend.append({"dir": z["dir"], "key": z["key"], "lo": z["lo"], "hi": z["hi"],
                         "atr": a, "ct": z["ct"]})
            changed = True
    state["pending"] = pend[-20:]
    if ok_trend:
        signals += news_signals(closed, cur, a, events, now, trend)

    for s in signals:
        if s["key"] in state["sent"]:
            continue
        is_news = bool(s.get("news")) or s.get("kind") == "momentum"
        if (send_news if is_news else send_bale)(format_msg(s, now)):
            state["sent"].append(s["key"])
            changed = True
            print("sent", s["key"])
    if changed:
        state["sent"] = state["sent"][-200:]
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
        raise SystemExit(1)
