import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

UTC = timezone.utc
STATE_FILE = "gold_night_state.json"
ENTRY_HOUR = 19          # کندل ۱ ساعته‌ی ۱۹:۰۰ UTC که ساعت ۲۰:۰۰ UTC (۲۳:۳۰ تهران) بسته می‌شود
SL_ATR = 2.0
WINDOW_MIN = 45          # تا ۴۵ دقیقه بعد از ساعت سیگنال تلاش می‌کند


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


def fetch_rows(now):
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "1h", "outputsize": 2200,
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


def ema(vals, n):
    k = 2.0 / (n + 1)
    e = None
    for v in vals:
        e = v if e is None else e + k * (v - e)
    return e


def atr14(rows):
    trs = []
    for i in range(1, len(rows)):
        p = rows[i - 1]["c"]
        x = rows[i]
        trs.append(max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p)))
    a = sum(trs[:14]) / 14
    for t in trs[14:]:
        a = (a * 13 + t) / 14
    return a


def load():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"sent": []}


def build_msg(d, entry, sl, tps, risk_pct, now):
    buy = d == 1
    friday = now.weekday() == 4
    t = ("🌙 سیگنال شبانه‌ی طلا (XAUUSD) | %s %s\n"
         "هم‌جهت با روند بلندمدت طلا\n\n"
         "📍 ورود: حدود %.2f\n"
         "🛑 حد ضرر: %.2f (%.2f٪ فاصله)\n"
         "🎯 TP1: %.2f\n🎯 TP2: %.2f\n🎯 TP3: %.2f\n\n"
         "⏱ از هر هدف یک‌سوم ببند. اگر تا ۱۲ ساعت بعد (حدود ساعت ۱۱:۳۰ صبح فردا) به هدف یا حد ضرر نخورد، با قیمت بازار ببند."
         ) % ("🟢" if buy else "🔴", "خرید" if buy else "فروش", entry, sl, risk_pct, tps[0], tps[1], tps[2])
    if friday:
        t += "\n⚠️ امشب جمعه است: بازار فارکس ساعت ۰۱:۳۰ بامداد بسته می‌شود. قبل از آن ببند و تا دوشنبه نگه نداری."
    t += "\n\n⏰ ساعت تهران: %s\n⚠️ سود هر معامله کوچک است و حدود نیمی از آن‌ها ضرر می‌دهد. با حجم کم وارد شو. سیگنال تضمینی نیست." % (
        (now + timedelta(hours=3, minutes=30)).strftime("%H:%M"))
    return t


def main(now=None, rows=None):
    now = now or utcnow()
    start = now.replace(hour=ENTRY_HOUR + 1, minute=0, second=0, microsecond=0)
    if not (start <= now <= start + timedelta(minutes=WINDOW_MIN)):
        return
    if now.weekday() >= 5:
        return
    key = "night-" + start.date().isoformat()
    state = load()
    if key in state["sent"]:
        return
    if rows is None:
        rows = fetch_rows(now)
    if len(rows) < 1300:
        print("not enough bars", len(rows))
        return
    last = rows[-1]
    if last["t"].hour != ENTRY_HOUR or last["t"].date() != start.date():
        print("last bar not ready:", last["t"])
        return
    closes = [x["c"] for x in rows]
    e = ema(closes, 1200)
    d = 1 if last["c"] > e else -1
    a = atr14(rows)
    risk = SL_ATR * a
    entry = last["c"]
    sl = entry - d * risk
    tps = [entry + d * risk * m for m in (1, 2, 3)]
    if send(build_msg(d, entry, sl, tps, risk / entry * 100, now)):
        state["sent"].append(key)
        state["sent"] = state["sent"][-60:]
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
        print("night signal sent", key)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
        raise SystemExit(1)
