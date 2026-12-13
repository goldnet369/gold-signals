import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
import sigs15 as sg

UTC = timezone.utc
STATE_FILE = "goldplusfxtp_state.json"
H4 = timedelta(hours=4)
RSI_P = 5
RSI_LO = 25
HOLD_BARS = 150
FEE = 0.0004
GIVE_UP_MIN = 40
TPS = [1, 2, 3]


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
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "1h", "outputsize": 3000,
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


def to_4h(rows):
    b = {}
    for x in rows:
        k = x["t"].replace(hour=(x["t"].hour // 4) * 4, minute=0, second=0)
        b.setdefault(k, []).append(x)
    out = []
    for k in sorted(b):
        g = b[k]
        if len(g) == 4:
            out.append({"t": k, "o": g[0]["o"], "h": max(x["h"] for x in g),
                        "l": min(x["l"] for x in g), "c": g[-1]["c"]})
    return out


def last_boundary(now):
    return now.replace(hour=(now.hour // 4) * 4, minute=0, second=0, microsecond=0)


def bar_expected(exp):
    # Forex gold trades Mon-Fri; Friday 20:00 bar is partial, weekend bars do not exist.
    wd = exp.weekday()
    if wd >= 5:
        return False
    if wd == 4 and exp.hour >= 20:
        return False
    return True


def find_signal(rows):
    c = [x["c"] for x in rows]
    r = sg.rsi_list(c, RSI_P)
    e = sg.ema(c, 200)
    i = len(rows) - 1
    if i < 210 or r[i] is None or e[i] is None:
        return None
    if r[i] < RSI_LO and c[i] > e[i]:
        return 1, r[i]
    if r[i] > 100 - RSI_LO and c[i] < e[i]:
        return -1, r[i]
    return None


def replay(pos, rows):
    d = pos["d"]
    entry, risk = pos["entry"], pos["risk"]
    sl = entry - d * risk
    t0 = datetime.fromisoformat(pos["t"])
    n = 0
    hits = 0
    real = 0.0
    fee = FEE * entry / risk
    nt = len(TPS)
    for x in rows:
        if x["t"] <= t0:
            continue
        n += 1
        if (x["l"] <= sl) if d == 1 else (x["h"] >= sl):
            real += (nt - hits) / nt * d * (sl - entry) / risk
            return {"done": True, "r": real - fee, "hits": hits, "why": "SL"}
        while hits < nt:
            tp = entry + d * risk * TPS[hits]
            if (x["h"] >= tp) if d == 1 else (x["l"] <= tp):
                real += TPS[hits] / nt
                hits += 1
            else:
                break
        if hits == nt:
            return {"done": True, "r": real - fee, "hits": hits, "why": "TP3"}
        if n >= HOLD_BARS:
            real += (nt - hits) / nt * d * (x["c"] - entry) / risk
            return {"done": True, "r": real - fee, "hits": hits, "why": "EXP"}
    return {"done": False, "hits": hits}


def tehran(now):
    return (now + timedelta(hours=3, minutes=30)).strftime("%H:%M")


def signal_msg(d, rsi, entry, sl, risk, now):
    buy = d == 1
    why = ("RSI(۵) = %d (زیر ۲۵) و قیمت بالای EMA200: افت تند در روند صعودی" % round(rsi)) if buy else \
          ("RSI(۵) = %d (بالای ۷۵) و قیمت زیر EMA200: پرش تند در روند نزولی" % round(rsi))
    tps = [entry + d * risk * m for m in TPS]
    return ("🥇 گلد پلاس فارکس | %s %s XAUUSD (۴ ساعته)\n%s\n\n"
            "📍 ورود: حدود %.2f\n"
            "🛑 حد ضرر: %.2f (%.1f دلار فاصله)\n"
            "🎯 TP1: %.2f\n🎯 TP2: %.2f\n🎯 TP3: %.2f\n\n"
            "⏱ از هر هدف یک‌سوم ببند. اگر تا ۲۵ روز کاری بعد به هدف یا حد ضرر نخورد، با قیمت بازار ببند.\n"
            "ℹ️ این معامله ممکن است چند روز باز بماند، حتی از آخر هفته رد شود.\n\n"
            "⏰ ساعت تهران: %s\n\n"
            "⚠️ حدود نیمی از معامله‌ها ضرر کوچک می‌دهند. حدود یک سیگنال هر دو هفته. سیگنال تضمینی نیست، حجم کم.") % (
        "🟢" if buy else "🔴", "خرید" if buy else "فروش", why, entry, sl, risk,
        tps[0], tps[1], tps[2], tehran(now))


def tp_msg(pos, hits):
    return ("🎯 گلد پلاس فارکس | %s XAUUSD | TP%d خورد ✅\n"
            "یک‌سوم معامله را ببند. حد ضرر همان می‌ماند.\n⏰ %s تهران") % (
        "خرید" if pos["d"] == 1 else "فروش", hits, tehran(utcnow()))


def exit_msg(pos, res, st):
    win = res["r"] > 0
    why = {"SL": "حد ضرر خورد", "TP3": "هر سه هدف خورد", "EXP": "بعد از ۲۵ روز کاری با قیمت بازار بسته شد"}[res["why"]]
    lines = ["%s گلد پلاس فارکس | XAUUSD (%s) | %s | %+.2f واحد ریسک" % (
        "✅" if win else "❌", "خرید" if pos["d"] == 1 else "فروش", "سود" if win else "ضرر", res["r"]), why]
    for k in range(3):
        lines.append("🎯 TP%d: %s" % (k + 1, "خورد ✅" if res["hits"] > k else "نخورد ❌"))
    lines += ["", "📊 آمار گلد پلاس فارکس (معامله‌ی مجازی): %d معامله | سودده %d | مجموع %+.1f واحد ریسک" % (st["n"], st["w"], st["r"]),
              "🎯 TP1: %d بار | TP2: %d بار | TP3: %d بار" % (st["tp"][0], st["tp"][1], st["tp"][2])]
    return "\n".join(lines)


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("last", "")
    s.setdefault("pos", None)
    s.setdefault("stats", {"n": 0, "w": 0, "r": 0.0, "tp": [0, 0, 0]})
    s["stats"].setdefault("tp", [0, 0, 0])
    s.setdefault("sent", [])
    if not s.get("init"):
        s["announce"] = True
    return s


def process(state, rows, now):
    st = state["stats"]
    pos = state["pos"]
    if pos:
        res = replay(pos, rows)
        if res["done"]:
            st["n"] += 1
            st["w"] += 1 if res["r"] > 0 else 0
            st["r"] = round(st["r"] + res["r"], 3)
            for k in range(res["hits"]):
                st["tp"][k] += 1
            send(exit_msg(pos, res, st))
            print("closed", res)
            state["pos"] = None
        else:
            if res["hits"] > pos.get("hits_sent", 0):
                if send(tp_msg(pos, res["hits"])):
                    pos["hits_sent"] = res["hits"]
            return
    sgl = find_signal(rows)
    if not sgl:
        return
    d, rsi = sgl
    i = len(rows) - 1
    sid = "XAU:%s" % rows[i]["t"].isoformat()
    if sid in state["sent"]:
        return
    atr = sg.atr_list(rows)[i]
    if not atr:
        return
    entry = rows[i]["c"]
    risk = 2 * atr
    sl = entry - d * risk
    if send(signal_msg(d, rsi, entry, sl, risk, now)):
        state["sent"].append(sid)
        state["pos"] = {"d": d, "entry": entry, "risk": risk, "t": rows[i]["t"].isoformat()}
        print("signal", sid)


def main(now=None):
    now = now or utcnow()
    exp = last_boundary(now) - H4
    exp_s = exp.isoformat()
    state = load()
    if state.pop("announce", False):
        if send("🥇 ربات گلد پلاس فارکس فعال شد (معامله‌ی مجازی).\nطلای فارکس (XAUUSD) روی ۴ ساعته: برگشت به میانگین در جهت روند (RSI۵ + EMA200).\nبا حد ضرر و ۳ هدف (TP1 و TP2 و TP3).\nحدود یک سیگنال هر دو هفته."):
            state["init"] = True
    if state["last"] != exp_s:
        if not bar_expected(exp):
            state["last"] = exp_s
        else:
            giveup = now > last_boundary(now) + timedelta(minutes=GIVE_UP_MIN)
            try:
                rows = to_4h(fetch_1h(now))
            except Exception as e:
                print("fetch failed:", str(e)[:100])
                rows = []
            if rows and rows[-1]["t"] >= exp:
                try:
                    process(state, rows, now)
                    state["last"] = exp_s
                except Exception as e:
                    print("error", type(e).__name__, str(e)[:100])
            elif giveup:
                state["last"] = exp_s
    state["sent"] = state["sent"][-100:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
        raise SystemExit(1)
