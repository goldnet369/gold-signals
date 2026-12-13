import os, json, urllib.request
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import crypto_signals as cs
import sigs15 as sg

UTC = timezone.utc
CORE = ["BTC", "ETH", "SOL", "XAUT"]
COINS = ["BTC", "ETH", "BNB", "SOL", "XRP", "DOGE", "ADA", "AVAX", "LINK", "TON",
         "TRX", "DOT", "LTC", "BCH", "NEAR", "APT", "ARB", "OP", "ATOM", "UNI",
         "SUI", "INJ", "FIL", "ETC", "XLM", "HBAR", "AAVE", "PEPE", "SHIB",
         "PAXG", "XAUT"]
DIGITAL_GOLD = {"PAXG", "XAUT"}
STATE_FILE = "goldplustp_state.json"
H4 = timedelta(hours=4)
RSI_P = 5
RSI_LO = 20
HOLD_BARS = 150
FEE = 0.0008
GIVE_UP_MIN = 40
TPS = [1, 2, 3]


def utcnow():
    return datetime.now(UTC)


def post(token, chat, text):
    if not token or not chat:
        print("no token/chat")
        return False
    url = "https://tapi.bale.ai/bot%s/sendMessage" % token
    try:
        req = urllib.request.Request(url, data=json.dumps({"chat_id": chat, "text": text}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception as e:
        print("send failed:", str(e)[:100])
        return False


def send(text):
    tok = os.environ.get("GP31_BALE_TOKEN") or os.environ.get("BALE_TOKEN")
    chat = os.environ.get("GP31_CHAT_ID") or os.environ.get("BALE_CHAT_ID")
    return post(tok, chat, text)


def _bin(host):
    def f(coin):
        d = cs.http_get("https://%s/api/v3/klines?symbol=%sUSDT&interval=4h&limit=500" % (host, coin))
        return [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d]
    return f


def _bybit(coin):
    d = cs.http_get("https://api.bybit.com/v5/market/kline?category=spot&symbol=%sUSDT&interval=240&limit=500" % coin)
    if d.get("retCode") != 0:
        raise ValueError("bybit")
    return [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d["result"]["list"]][::-1]


def _okx(coin):
    d = cs.http_get("https://www.okx.com/api/v5/market/candles?instId=%s-USDT&bar=4H&limit=300" % coin)
    if d.get("code") != "0":
        raise ValueError("okx")
    return [cs.cd(int(x[0]) / 1000, x[1], x[2], x[3], x[4]) for x in d["data"]][::-1]


SRC = [("binance-vision", _bin("data-api.binance.vision")), ("binance", _bin("api.binance.com")),
       ("bybit", _bybit), ("okx", _okx)]


def fetch_coin(coin):
    for name, fn in SRC:
        try:
            rows = fn(coin)
            rows.sort(key=lambda x: x["t"])
            if len(rows) >= 260:
                return coin, rows
        except Exception as e:
            print(coin, name, "failed", type(e).__name__, str(e)[:50])
    return coin, None


def last_boundary(now):
    return now.replace(hour=(now.hour // 4) * 4, minute=0, second=0, microsecond=0)


def closed_only(rows, now):
    return [x for x in rows if x["t"] + H4 <= now]


def find_signal(rows, coin):
    c = [x["c"] for x in rows]
    r = sg.rsi_list(c, RSI_P)
    e = sg.ema(c, 200)
    i = len(rows) - 1
    if i < 210 or r[i] is None or e[i] is None:
        return None
    if r[i] < RSI_LO and c[i] > e[i] and coin in CORE:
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


def signal_msg(coin, d, rsi, entry, sl, risk, now):
    buy = d == 1
    pct = risk / entry * 100
    why = ("RSI(۵) = %d (زیر ۲۰) و قیمت بالای EMA200: افت تند در روند صعودی" % round(rsi)) if buy else \
          ("RSI(۵) = %d (بالای ۸۰) و قیمت زیر EMA200: پرش تند در روند نزولی" % round(rsi))
    tps = [entry + d * risk * m for m in TPS]
    t = ("🥇 گلد پلاس | %s %s %s/USDT (۴ ساعته)\n%s\n\n"
         "📍 ورود: حدود %s\n"
         "🛑 حد ضرر: %s (%.1f٪ فاصله)\n"
         "🎯 TP1: %s\n🎯 TP2: %s\n🎯 TP3: %s\n\n"
         "⏱ از هر هدف یک‌سوم ببند. اگر تا ۲۵ روز بعد به هدف یا حد ضرر نخورد، با قیمت بازار ببند.\n\n"
         "⏰ ساعت تهران: %s\n") % (
        "🟢" if buy else "🔴", "خرید" if buy else "فروش", coin, why,
        cs.fmt(entry), cs.fmt(sl), pct, cs.fmt(tps[0]), cs.fmt(tps[1]), cs.fmt(tps[2]), tehran(now))
    if coin in DIGITAL_GOLD:
        t += "ℹ️ این طلای دیجیتاله و قیمتش با XAUUSD متاتریدر چند دلار فرق داره.\n"
    lev = max(1, min(10, int(20 / max(pct, 0.05))))
    t += "⚙️ اهرم پیشنهادی: %dx (ایزوله)\n" % lev
    t += "\n⚠️ حدود ۶۰٪ معامله‌ها ضرر کوچک می‌دهند. سیگنال تضمینی نیست، حجم کم."
    return t


def tp_msg(coin, pos, hits):
    return ("🎯 گلد پلاس | %s %s | TP%d خورد ✅\n"
            "یک‌سوم معامله را ببند. حد ضرر همان می‌ماند.\n⏰ %s تهران") % (
        coin, "خرید" if pos["d"] == 1 else "فروش", hits, tehran(utcnow()))


def exit_msg(coin, pos, res, st):
    win = res["r"] > 0
    why = {"SL": "حد ضرر خورد", "TP3": "هر سه هدف خورد", "EXP": "بعد از ۲۵ روز با قیمت بازار بسته شد"}[res["why"]]
    lines = ["%s گلد پلاس | %s/USDT (%s) | %s | %+.2f واحد ریسک" % (
        "✅" if win else "❌", coin, "خرید" if pos["d"] == 1 else "فروش", "سود" if win else "ضرر", res["r"]), why]
    for k in range(3):
        lines.append("🎯 TP%d: %s" % (k + 1, "خورد ✅" if res["hits"] > k else "نخورد ❌"))
    lines += ["", "📊 آمار گلد پلاس (معامله‌ی مجازی): %d معامله | سودده %d | مجموع %+.1f واحد ریسک" % (st["n"], st["w"], st["r"]),
              "🎯 TP1: %d بار | TP2: %d بار | TP3: %d بار" % (st["tp"][0], st["tp"][1], st["tp"][2])]
    return "\n".join(lines)


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("last", {})
    s.setdefault("pos", {})
    s.setdefault("stats", {"n": 0, "w": 0, "r": 0.0, "tp": [0, 0, 0]})
    s["stats"].setdefault("tp", [0, 0, 0])
    s.setdefault("sent", [])
    if not s.get("init"):
        s["announce"] = True
    return s


def process(state, coin, rows, now):
    st = state["stats"]
    pos = state["pos"].get(coin)
    if pos:
        res = replay(pos, rows)
        if res["done"]:
            st["n"] += 1
            st["w"] += 1 if res["r"] > 0 else 0
            st["r"] = round(st["r"] + res["r"], 3)
            for k in range(res["hits"]):
                st["tp"][k] += 1
            send(exit_msg(coin, pos, res, st))
            print("closed", coin, res)
            del state["pos"][coin]
        else:
            sent_hits = pos.get("hits_sent", 0)
            if res["hits"] > sent_hits:
                if send(tp_msg(coin, pos, res["hits"])):
                    pos["hits_sent"] = res["hits"]
            return
    sgl = find_signal(rows, coin)
    if not sgl:
        return
    d, rsi = sgl
    i = len(rows) - 1
    sid = "%s:%s" % (coin, rows[i]["t"].isoformat())
    if sid in state["sent"]:
        return
    atr = sg.atr_list(rows)[i]
    if not atr:
        return
    entry = rows[i]["c"]
    risk = 2 * atr
    sl = entry - d * risk
    if send(signal_msg(coin, d, rsi, entry, sl, risk, now)):
        state["sent"].append(sid)
        state["pos"][coin] = {"d": d, "entry": entry, "risk": risk, "t": rows[i]["t"].isoformat()}
        print("signal", sid)


def main(now=None):
    now = now or utcnow()
    exp = last_boundary(now) - H4
    exp_s = exp.isoformat()
    giveup = now > last_boundary(now) + timedelta(minutes=GIVE_UP_MIN)
    state = load()
    if state.pop("announce", False):
        if send("🥇 ربات گلد پلاس فعال شد (معامله‌ی مجازی).\n۳۱ ارز روی ۴ ساعته: برگشت به میانگین در جهت روند (RSI۵ + EMA200).\nBTC، ETH، SOL و XAUT: خرید و فروش. ۲۷ ارز دیگر: فقط فروش.\nبا حد ضرر و ۳ هدف (TP1 و TP2 و TP3).\nحدود ۹ سیگنال در هفته."):
            state["init"] = True
    todo = [c for c in COINS if state["last"].get(c) != exp_s]
    print("todo:", todo, "expected bar", exp_s)
    if todo:
        with ThreadPoolExecutor(max_workers=6) as ex:
            res = list(ex.map(fetch_coin, todo))
        for coin, rows in res:
            if not rows:
                if giveup:
                    state["last"][coin] = exp_s
                continue
            rows = closed_only(rows, now)
            if not rows or rows[-1]["t"] < exp:
                if giveup:
                    state["last"][coin] = exp_s
                continue
            try:
                process(state, coin, rows, now)
                state["last"][coin] = exp_s
            except Exception as e:
                print("error", coin, type(e).__name__, str(e)[:100])
    state["sent"] = state["sent"][-200:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
        raise SystemExit(1)
