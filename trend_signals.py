import os, json, time, urllib.request, urllib.error, urllib.parse
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import crypto_signals as cs
import backtest3 as b3
import backtest7 as b7

UTC = timezone.utc
STATE_FILE = "trend_state.json"
H4 = timedelta(hours=4)
WIN = 6
HOLD_BARS = 150
FEE = {"crypto": 0.0008, "gold": 0.0003}
GIVE_UP_MIN = 40
MIN_MOVE_ATR = 1.0
MIN_NAMES = {"crypto": 2, "gold": 1}

CRYPTO_SET = [("سوپرترند", b7.s_super), ("پولبک RSI", b7.s_rsipb), ("کلتنر", b7.s_keltner),
              ("دانچیان ۵۵", b7.s_don55), ("دانچیان ۲۰", b7.s_don20), ("پولبک EMA21", b7.s_ema21pb)]
GOLD_SET = [("MACD", b7.s_macd), ("پولبک EMA21", b7.s_ema21pb), ("کلتنر", b7.s_keltner),
            ("دانچیان ۲۰", b7.s_don20), ("فشردگی بولینگر", b7.s_squeeze)]


def utcnow():
    return datetime.now(UTC)


def post(token, chat, text):
    if not token or not chat:
        print("no token/chat for message")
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


def send(kind, text):
    if kind == "gold":
        return post(os.environ.get("GOLD_TOKEN"), os.environ.get("GOLD_CHAT"), text)
    return post(os.environ.get("CRYPTO_TOKEN"), os.environ.get("CRYPTO_CHAT"), text)


# ---------------- data ----------------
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


def fetch_crypto(coin):
    for name, fn in SRC:
        try:
            rows = fn(coin)
            rows.sort(key=lambda x: x["t"])
            if len(rows) >= 260:
                return coin, rows
        except Exception as e:
            print(coin, name, "failed", type(e).__name__, str(e)[:50])
    return coin, None


def fetch_gold():
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "1h", "outputsize": 2200,
                                "timezone": "UTC", "order": "ASC", "apikey": os.environ["TWELVE_KEY"]})
    d = cs.http_get("https://api.twelvedata.com/time_series?" + q)
    if d.get("status") == "error" or "values" not in d:
        raise RuntimeError("twelve data: " + str(d.get("message", d))[:100])
    rows = []
    for v in d["values"]:
        rows.append({"t": datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC),
                     "o": float(v["open"]), "h": float(v["high"]), "l": float(v["low"]), "c": float(v["close"])})
    rows.sort(key=lambda x: x["t"])
    now = utcnow()
    rows = [x for x in rows if x["t"] + timedelta(hours=1) <= now]
    return b7.to_4h(rows)


# ---------------- logic ----------------
def last_boundary(now):
    return now.replace(hour=(now.hour // 4) * 4, minute=0, second=0, microsecond=0)


def closed_only(rows, now):
    return [x for x in rows if x["t"] + H4 <= now]


def find_signal(rows, fns):
    i = len(rows) - 1
    if i < 220:
        return None
    ev = {}
    for name, fn in fns:
        for j, d in fn(rows):
            if j >= i - WIN:
                ev.setdefault((j, d), set()).add(name)
    for d in (1, -1):
        if (i, d) in ev:
            names = set()
            for j in range(i - WIN, i + 1):
                names |= ev.get((j, d), set())
            return d, sorted(names)
    return None


def replay(pos, rows):
    d = pos["d"]
    entry, atr, risk = pos["entry"], pos["atr"], pos["risk"]
    sl = entry - d * risk
    ext = entry
    t0 = datetime.fromisoformat(pos["t"])
    n = 0
    fee = FEE[pos["kind"]] * entry / risk
    for x in rows:
        if x["t"] <= t0:
            continue
        n += 1
        hit = (x["l"] <= sl) if d == 1 else (x["h"] >= sl)
        if hit:
            return {"done": True, "r": d * (sl - entry) / risk - fee, "sl": sl, "why": "SL", "n": n}
        ext = max(ext, x["h"]) if d == 1 else min(ext, x["l"])
        ns = ext - d * 3 * atr
        sl = max(sl, ns) if d == 1 else min(sl, ns)
        if n >= HOLD_BARS:
            return {"done": True, "r": d * (x["c"] - entry) / risk - fee, "sl": sl, "why": "EXP", "n": n}
    px = rows[-1]["c"]
    return {"done": False, "sl": sl, "now_r": d * (px - entry) / risk, "n": n}


def label(kind, sym):
    return "طلا (XAUUSD)" if kind == "gold" else "%s/USDT" % sym


def fp(kind, v):
    return "%.2f" % v if kind == "gold" else cs.fmt(v)


def tehran(now):
    return (now + timedelta(hours=3, minutes=30)).strftime("%H:%M")


def signal_msg(kind, sym, d, names, entry, sl, risk, now):
    buy = d == 1
    stars = "⭐" * min(3, len(names))
    qual = {1: "معمولی", 2: "خوب", 3: "قوی"}[min(3, len(names))]
    pct = risk / entry * 100
    t = ("📈 سیگنال روندی | %s %s %s (۴ ساعته)\n"
         "کیفیت: %s (%d استراتژی هم‌نظر: %s)\n\n"
         "📍 ورود: حدود %s\n"
         "🛑 حد ضرر اولیه: %s (%.1f٪ فاصله)\n"
         "🎯 هدف ثابت ندارد؛ با حد ضرر متحرک.\n"
         "هر ۴ ساعت ربات «حد ضرر جدید» می‌فرستد؛ همان را جابه‌جا کن.\n\n"
         "⏰ ساعت تهران: %s\n") % (
        "🟢" if buy else "🔴", "خرید" if buy else "فروش", label(kind, sym),
        "%s %s" % (stars, qual), len(names), "، ".join(names),
        fp(kind, entry), fp(kind, sl), pct, tehran(now))
    if kind == "crypto":
        lev = max(1, min(10, int(20 / max(pct, 0.05))))
        t += "⚙️ اهرم پیشنهادی: %dx (ایزوله)\n" % lev
    t += "\n⚠️ حدود ۶۰٪ معامله‌ها ضرر کوچک می‌دهند و سود از چند معامله‌ی بزرگ می‌آید. سیگنال تضمینی نیست، حجم کم."
    return t


def update_msg(kind, sym, pos, old_sl, new_sl, now_r):
    return ("🔔 حد ضرر جدید | %s %s\n"
            "حد ضرر را به %s ببر (قبلی: %s)\n"
            "سود فعلی حدود %+.1f واحد ریسک\n"
            "⏰ %s تهران") % (label(kind, sym), "خرید" if pos["d"] == 1 else "فروش",
                              fp(kind, new_sl), fp(kind, old_sl), now_r, tehran(utcnow()))


def exit_msg(kind, sym, pos, res, stats):
    win = res["r"] > 0
    why = {"SL": "حد ضرر متحرک زده شد", "EXP": "بعد از ۲۵ روز بسته شد"}[res["why"]]
    return ("%s %s %s بسته شد | %+.2f واحد ریسک\n(%s)\n\n"
            "📊 آمار این بخش (معامله‌ی مجازی): %d معامله | سودده %d | مجموع %+.1f واحد ریسک") % (
        "✅" if win else "❌", label(kind, sym), "خرید" if pos["d"] == 1 else "فروش", res["r"], why,
        stats["n"], stats["w"], stats["r"])


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("last", {})
    s.setdefault("pos", {})
    s.setdefault("stats", {"crypto": {"n": 0, "w": 0, "r": 0.0}, "gold": {"n": 0, "w": 0, "r": 0.0}})
    s.setdefault("sent", [])
    return s


def process(state, kind, sym, rows, now):
    fns = GOLD_SET if kind == "gold" else CRYPTO_SET
    key = "%s:%s" % (kind, sym)
    st = state["stats"][kind]
    pos = state["pos"].get(key)
    if pos:
        res = replay(pos, rows)
        if res["done"]:
            st["n"] += 1
            st["w"] += 1 if res["r"] > 0 else 0
            st["r"] = round(st["r"] + res["r"], 3)
            send(kind, exit_msg(kind, sym, pos, res, st))
            print("closed", key, res)
            del state["pos"][key]
            pos = None
        else:
            old = pos.get("sl_sent", pos["sl0"])
            if abs(res["sl"] - old) >= MIN_MOVE_ATR * pos["atr"] and ((res["sl"] > old) == (pos["d"] == 1)):
                if send(kind, update_msg(kind, sym, pos, old, res["sl"], res["now_r"])):
                    pos["sl_sent"] = res["sl"]
            return True
    sg = find_signal(rows, fns)
    if not sg:
        return True
    d, names = sg
    if len(names) < MIN_NAMES[kind]:
        return True
    i = len(rows) - 1
    sid = "%s:%s:%s" % (kind, sym, rows[i]["t"].isoformat())
    if sid in state["sent"]:
        return True
    atr = b3.atr_series(rows)[0][i]
    if not atr:
        return True
    entry = rows[i]["c"]
    risk = 2 * atr
    sl = entry - d * risk
    if send(kind, signal_msg(kind, sym, d, names, entry, sl, risk, now)):
        state["sent"].append(sid)
        state["pos"][key] = {"kind": kind, "d": d, "entry": entry, "atr": atr, "risk": risk, "sl0": sl,
                             "t": rows[i]["t"].isoformat(), "names": names}
        print("signal", sid, names)
    return True


def main(now=None):
    now = now or utcnow()
    exp = last_boundary(now) - H4
    exp_s = exp.isoformat()
    giveup = now > last_boundary(now) + timedelta(minutes=GIVE_UP_MIN)
    state = load()
    todo = []
    for coin in cs.COINS:
        if state["last"].get("crypto:" + coin) != exp_s:
            todo.append(coin)
    gold_todo = state["last"].get("gold:XAU") != exp_s
    print("todo crypto:", len(todo), "gold:", gold_todo, "expected bar", exp_s)
    if not todo and not gold_todo:
        return
    if todo:
        with ThreadPoolExecutor(max_workers=5) as ex:
            res = list(ex.map(fetch_crypto, todo))
        for coin, rows in res:
            if not rows:
                if giveup:
                    state["last"]["crypto:" + coin] = exp_s
                continue
            rows = closed_only(rows, now)
            if not rows or rows[-1]["t"] < exp:
                if giveup:
                    state["last"]["crypto:" + coin] = exp_s
                continue
            try:
                process(state, "crypto", coin, rows, now)
                state["last"]["crypto:" + coin] = exp_s
            except Exception as e:
                print("error", coin, type(e).__name__, str(e)[:100])
    if gold_todo and os.environ.get("TWELVE_KEY"):
        try:
            rows = fetch_gold()
            if rows and rows[-1]["t"] >= exp:
                process(state, "gold", "XAU", rows, now)
                state["last"]["gold:XAU"] = exp_s
            elif giveup:
                state["last"]["gold:XAU"] = exp_s
        except Exception as e:
            print("gold error", type(e).__name__, str(e)[:120])
            if giveup:
                state["last"]["gold:XAU"] = exp_s
    state["sent"] = state["sent"][-400:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e)[:200])
        raise SystemExit(1)
