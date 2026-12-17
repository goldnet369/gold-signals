import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

UTC = timezone.utc
STATE_FILE = "gold_morning_state.json"
HOLD_BARS = 72
FEE = 0.0006
MIN_MOVE_ATR = 1.0


def utcnow():
    return datetime.now(UTC)


def http_json(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def send(text):
    token, chat = os.environ.get("BALE_TOKEN"), os.environ.get("BALE_CHAT_ID")
    if not token or not chat:
        print("no token/chat")
        return False
    try:
        r = http_json("https://tapi.bale.ai/bot%s/sendMessage" % token, {"chat_id": chat, "text": text})
        return bool(r.get("ok"))
    except Exception as e:
        print("send failed:", str(e)[:100])
        return False


def fetch_1h(now):
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "1h", "outputsize": 400,
                                "timezone": "UTC", "order": "ASC", "apikey": os.environ["TWELVE_KEY"]})
    d = http_json("https://api.twelvedata.com/time_series?" + q)
    if d.get("status") == "error" or "values" not in d:
        raise RuntimeError("twelve data: " + str(d.get("message", d))[:100])
    rows = []
    for v in d["values"]:
        rows.append({"t": datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC),
                     "o": float(v["open"]), "h": float(v["high"]), "l": float(v["low"]), "c": float(v["close"])})
    rows.sort(key=lambda x: x["t"])
    return [x for x in rows if x["t"] + timedelta(hours=1) <= now]


def unit(rows):
    i = len(rows) - 1
    s = 0.0
    for k in range(i - 55, i + 1):
        x, p = rows[k], rows[k - 1]["c"]
        s += max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p))
    return 2.0 * s / 56


def tehran(now):
    return (now + timedelta(hours=3, minutes=30)).strftime("%H:%M")


def replay(pos, rows):
    d, entry, atr, risk = pos["d"], pos["entry"], pos["atr"], pos["risk"]
    sl, ext = entry - d * risk, entry
    t0 = datetime.fromisoformat(pos["t"])
    n = 0
    fee = FEE * entry / risk
    for x in rows:
        if x["t"] <= t0:
            continue
        n += 1
        if (x["l"] <= sl) if d == 1 else (x["h"] >= sl):
            return {"done": True, "r": d * (sl - entry) / risk - fee, "why": "SL"}
        ext = max(ext, x["h"]) if d == 1 else min(ext, x["l"])
        ns = ext - d * 3 * atr
        sl = max(sl, ns) if d == 1 else min(sl, ns)
        if n >= HOLD_BARS:
            return {"done": True, "r": d * (x["c"] - entry) / risk - fee, "why": "EXP"}
    return {"done": False, "sl": sl, "now_r": d * (rows[-1]["c"] - entry) / risk}


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("pos", [])
    s.setdefault("stats", {"n": 0, "w": 0, "r": 0.0})
    for k in ("pre", "sig", "miss", "trk"):
        s.setdefault(k, "")
    return s


def track(state, rows, now):
    st, keep = state["stats"], []
    for pos in state["pos"]:
        res = replay(pos, rows)
        side = "خرید" if pos["d"] == 1 else "فروش"
        if res["done"]:
            st["n"] += 1
            st["w"] += 1 if res["r"] > 0 else 0
            st["r"] = round(st["r"] + res["r"], 3)
            why = "حد ضرر متحرک زده شد" if res["why"] == "SL" else "بعد از ۳ روز بسته شد"
            send("%s سیگنال روزانه‌ی طلا | %s XAUUSD بسته شد | %+.2f واحد ریسک\n(%s)\n\n"
                 "📊 آمار سیگنال روزانه‌ی طلا (معامله‌ی مجازی): %d معامله | سودده %d | مجموع %+.1f واحد ریسک" % (
                     "✅" if res["r"] > 0 else "❌", side, res["r"], why, st["n"], st["w"], st["r"]))
            continue
        old = pos.get("sl_sent", pos["sl0"])
        if abs(res["sl"] - old) >= MIN_MOVE_ATR * pos["atr"] and ((res["sl"] > old) == (pos["d"] == 1)):
            if send("🔔 سیگنال روزانه‌ی طلا | حد ضرر جدید | %s XAUUSD\nحد ضرر را به %.2f ببر (قبلی: %.2f)\n"
                    "سود فعلی حدود %+.1f واحد ریسک\n⏰ %s تهران" % (side, res["sl"], old, res["now_r"], tehran(now))):
                pos["sl_sent"] = res["sl"]
        keep.append(pos)
    state["pos"] = keep


def signal(state, rows, now):
    i = len(rows) - 1
    if i < 80 or now - rows[-1]["t"] > timedelta(hours=3):
        return False
    c = rows[i]["c"]
    m = c / rows[i - 72]["c"] - 1
    if m == 0:
        return False
    d = 1 if m > 0 else -1
    a = unit(rows)
    risk = 2 * a
    sl = c - d * risk
    state["pos"].append({"d": d, "entry": c, "atr": a, "risk": risk, "sl0": sl, "t": rows[-1]["t"].isoformat()})
    buy = d == 1
    send("🌅 سیگنال روزانه‌ی طلا | %s %s XAUUSD\n"
         "روش: مومنتوم ۷۲ ساعته (قیمت نسبت به ۳ روز قبل %+.2f٪)\n\n"
         "📍 ورود: حدود %.2f\n🛑 حد ضرر اولیه: %.2f (%.1f دلار فاصله)\n"
         "🎯 هدف ثابت ندارد؛ با حد ضرر متحرک.\nوقتی ربات «حد ضرر جدید» فرستاد، همان را جابه‌جا کن.\n\n"
         "⏰ ساعت تهران: %s\nℹ️ ممکن است تا ۳ روز باز بماند.\n\n"
         "⚠️ کمی کمتر از نیمی از معامله‌ها برنده است. این روش در دوره‌ی صعودی طلا آزمایش شده و "
         "اگر روند عوض شود ممکن است بدتر شود. سیگنال تضمینی نیست، حجم کم." % (
             "🟢" if buy else "🔴", "خرید" if buy else "فروش", m * 100, c, sl, risk, tehran(now)))
    return True


def main():
    now = utcnow()
    state = load()
    day = now.strftime("%Y-%m-%d")
    hhmm = now.hour * 60 + now.minute
    wk = now.weekday() < 5
    if wk and 420 <= hhmm < 450 and state["pre"] != day:
        if send("⏳ یک ساعت دیگر (ساعت ۱۱:۳۰ تهران) سیگنال روزانه‌ی طلا می‌آید. آماده باش."):
            state["pre"] = day
    rows = None
    need_sig = wk and 480 <= hhmm < 510 and state["sig"] != day
    need_trk = state["pos"] and now.minute < 12 and state["trk"] != now.strftime("%Y-%m-%d %H")
    if need_sig or need_trk:
        rows = fetch_1h(now)
        if need_trk:
            track(state, rows, now)
            state["trk"] = now.strftime("%Y-%m-%d %H")
        if need_sig and signal(state, rows, now):
            state["sig"] = day
    if wk and 510 <= hhmm < 540 and state["sig"] != day and state["miss"] != day:
        send("ℹ️ امروز سیگنال روزانه‌ی طلا نیامد: داده‌ی تازه‌ی بازار نرسید یا بازار بسته است.")
        state["miss"] = day
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
