import os, json, time, hmac, hashlib, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_DOWN

BASE = "https://api.toobit.com"
KEY = os.environ.get("TOOBIT_API_KEY", "")
SEC = os.environ.get("TOOBIT_API_SECRET", "")
TOK = os.environ.get("GP1_BALE_TOKEN", "")
CHAT = os.environ.get("GP1_CHAT_ID", "")
LIVE = os.environ.get("TRADE_LIVE", "") == "1"
SRC_STATE = "goldplus1_state.json"
STATE_FILE = "toobit_state.json"
CORE = ["BTC", "ETH", "SOL", "XAUT"]
MARGIN = 3.0
MAX_LEV = 10
RISK_PCT_OF_MARGIN = 20
MAX_OPEN = 3
STALE_MIN = 70
STOP_FRAC = 0.70
UTC = timezone.utc


def say(text):
    print(text)
    if not TOK or not CHAT:
        return
    try:
        req = urllib.request.Request("https://tapi.bale.ai/bot%s/sendMessage" % TOK,
                                     data=json.dumps({"chat_id": CHAT, "text": text[:3900]}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        print("say failed", str(e)[:80])


def call(path, params=None, signed=False, method="GET"):
    p = dict(params or {})
    headers = {"User-Agent": "Mozilla/5.0"}
    if signed:
        p["timestamp"] = int(time.time() * 1000)
        q = urllib.parse.urlencode(p)
        q += "&signature=" + hmac.new(SEC.encode(), q.encode(), hashlib.sha256).hexdigest()
        headers["X-BB-APIKEY"] = KEY
    else:
        q = urllib.parse.urlencode(p)
    req = urllib.request.Request(BASE + path + ("?" + q if q else ""), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]
    except Exception as e:
        return 0, str(e)[:200]


def sym(coin):
    return "%s-SWAP-USDT" % coin


def norm(c):
    return c.upper().replace("/USDT", "").replace("USDT", "").replace("-", "")


def lot(info, coin):
    for c in info.get("contracts") or []:
        if c.get("symbol") == sym(coin):
            for f in c.get("filters", []):
                if f.get("filterType") == "LOT_SIZE":
                    return Decimal(str(f["minQty"])), Decimal(str(f["stepSize"]))
    return None


def price_of(coin, fallback):
    st, d = call("/quote/v1/contract/ticker/price", {"symbol": sym(coin)})
    try:
        x = d[0] if isinstance(d, list) else d
        for k in ("p", "price", "lastPrice"):
            if k in x:
                return float(x[k])
    except Exception:
        pass
    return fallback


def balance():
    st, d = call("/api/v1/futures/balance", signed=True)
    if st != 200 or not isinstance(d, list):
        return None
    for a in d:
        if a.get("asset") == "USDT":
            return float(a.get("balance", 0)), float(a.get("availableBalance", 0))
    return None


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("open", {})
    s.setdefault("skipped", [])
    s.setdefault("paused", False)
    s.setdefault("start", None)
    s.setdefault("announced", False)
    return s


def fresh(pos, now):
    t = datetime.fromisoformat(pos["t"])
    return now <= t + timedelta(hours=4, minutes=STALE_MIN)


def open_trade(state, coin, pos, info, now):
    d = pos["d"]
    lt = lot(info, coin)
    if not lt:
        say("⚠️ ربات خودکار: قرارداد %s پیدا نشد." % sym(coin))
        return
    px = price_of(coin, pos["entry"])
    pct = pos["risk"] / pos["entry"] * 100
    lev = max(1, min(MAX_LEV, int(RISK_PCT_OF_MARGIN / max(pct, 0.05))))
    qty = (Decimal(str(MARGIN * lev / px)) / lt[1]).to_integral_value(rounding=ROUND_DOWN) * lt[1]
    if qty < lt[0]:
        say("⚠️ ربات خودکار: مقدار %s کمتر از حداقل %s است؛ %s رد شد." % (qty, lt[0], coin))
        state["skipped"].append(coin + ":" + pos["t"])
        return
    sl = pos.get("sl_sent", pos["sl0"])
    side = "BUY_OPEN" if d == 1 else "SELL_OPEN"
    order = {"symbol": sym(coin), "side": side, "type": "MARKET", "quantity": str(qty),
             "stopLoss": ("%.8g" % sl), "slTriggerBy": "market_price", "slOrderType": "MARKET"}
    head = "🤖 ربات خودکار | %s %s" % ("خرید" if d == 1 else "فروش", coin)
    if not LIVE:
        say("%s\n🧪 حالت آزمایشی (سفارش ثبت نشد)\nمقدار: %s | اهرم %dx ایزوله | حاشیه %.1f دلار\nقیمت: %.6g | حد ضرر: %.6g (%.1f٪ فاصله)" % (
            head, qty, lev, MARGIN, px, sl, pct))
        state["open"][coin] = {"d": d, "qty": str(qty), "sl": sl, "t": pos["t"], "dry": True}
        return
    call("/api/v1/futures/marginType", {"symbol": sym(coin), "marginType": "ISOLATED"}, signed=True, method="POST")
    st, r = call("/api/v1/futures/leverage", {"symbol": sym(coin), "leverage": lev}, signed=True, method="POST")
    if st != 200:
        say("%s\n❌ تنظیم اهرم ناموفق: %s %s" % (head, st, str(r)[:200]))
        return
    st, r = call("/api/v1/futures/order", order, signed=True, method="POST")
    if st != 200:
        say("%s\n❌ سفارش ثبت نشد: %s %s" % (head, st, str(r)[:250]))
        state["skipped"].append(coin + ":" + pos["t"])
        return
    state["open"][coin] = {"d": d, "qty": str(qty), "sl": sl, "t": pos["t"], "dry": False}
    say("%s\n✅ سفارش ثبت شد\nمقدار: %s | اهرم %dx ایزوله | حاشیه %.1f دلار\nحد ضرر روی صرافی: %.6g\n%s" % (
        head, qty, lev, MARGIN, sl, str(r)[:150]))


def sync_sl(state, coin, pos):
    o = state["open"][coin]
    want = pos.get("sl_sent", pos["sl0"])
    if abs(want - o["sl"]) < 1e-12:
        return
    head = "🤖 ربات خودکار | حد ضرر جدید %s" % coin
    if o.get("dry") or not LIVE:
        say("%s\n🧪 آزمایشی: %.6g ← %.6g" % (head, o["sl"], want))
        o["sl"] = want
        return
    st, r = call("/api/v1/futures/position/trading-stop",
                 {"symbol": sym(coin), "side": "LONG" if o["d"] == 1 else "SHORT",
                  "stopLoss": "%.8g" % want, "slTriggerBy": "market_price"}, signed=True, method="POST")
    if st == 200:
        say("%s\n✅ %.6g ← %.6g" % (head, o["sl"], want))
        o["sl"] = want
    else:
        say("%s\n❌ جابه‌جایی ناموفق: %s %s" % (head, st, str(r)[:200]))


def close_if_gone(state, coin):
    o = state["open"][coin]
    head = "🤖 ربات خودکار | بسته شدن %s" % coin
    if o.get("dry") or not LIVE:
        say("%s\n🧪 آزمایشی: سیگنال بسته شد." % head)
        del state["open"][coin]
        return
    side = "LONG" if o["d"] == 1 else "SHORT"
    st, r = call("/api/v1/futures/positions", {"side": side}, signed=True)
    alive = st == 200 and isinstance(r, list) and any(
        p.get("symbol") == sym(coin) and float(p.get("position", p.get("quantity", 0)) or 0) != 0 for p in r)
    if alive:
        st, r = call("/api/v1/futures/order", {"symbol": sym(coin), "side": "SELL_CLOSE" if o["d"] == 1 else "BUY_CLOSE",
                                                "type": "MARKET", "quantity": o["qty"]}, signed=True, method="POST")
        say("%s\n%s با قیمت بازار بسته شد. %s" % (head, "✅" if st == 200 else "❌", str(r)[:150]))
        if st != 200:
            return
    else:
        say("%s\n✅ معامله روی صرافی بسته شده است (حد ضرر یا دستی)." % head)
    del state["open"][coin]


def main(now=None):
    now = now or datetime.now(UTC)
    if not KEY or not SEC:
        return
    state = load()
    try:
        with open(SRC_STATE) as f:
            pos_all = json.load(f).get("pos", {})
    except Exception:
        return
    pos_all = {norm(k): v for k, v in pos_all.items() if norm(k) in CORE}
    if not state["announced"]:
        say("🤖 ربات خودکار توبیت فعال شد.\nحالت: %s\nفقط BTC، ETH، SOL و XAUT | اهرم خودکار تا %dx ایزوله | حاشیه هر معامله %.0f دلار | حداکثر %d معامله" % (
            "واقعی" if LIVE else "آزمایشی (سفارشی ثبت نمی‌شود)", MAX_LEV, MARGIN, MAX_OPEN))
        state["announced"] = True
    bal = balance()
    if bal and state["start"] is None:
        state["start"] = bal[0]
    if bal and state["start"] and bal[0] < state["start"] * STOP_FRAC and not state["paused"]:
        state["paused"] = True
        say("⛔ ربات خودکار متوقف شد: موجودی از ۷۰٪ شروع کمتر شد. معامله‌ی جدید باز نمی‌شود.")
    for coin in list(state["open"]):
        p = pos_all.get(coin)
        if p and p["t"] == state["open"][coin]["t"]:
            sync_sl(state, coin, p)
        else:
            close_if_gone(state, coin)
    st, info = call("/api/v1/exchangeInfo")
    if st != 200 or not isinstance(info, dict):
        info = {}
    for coin, p in pos_all.items():
        key = coin + ":" + p["t"]
        if coin in state["open"] or key in state["skipped"] or state["paused"]:
            continue
        if not fresh(p, now):
            state["skipped"].append(key)
            continue
        if len(state["open"]) >= MAX_OPEN:
            say("🤖 ربات خودکار: سقف %d معامله پر است؛ %s رد شد." % (MAX_OPEN, coin))
            state["skipped"].append(key)
            continue
        if bal and bal[1] < MARGIN * 1.2:
            say("🤖 ربات خودکار: موجودی آزاد کافی نیست؛ %s رد شد." % coin)
            state["skipped"].append(key)
            continue
        open_trade(state, coin, p, info, now)
    state["skipped"] = state["skipped"][-60:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        say("⚠️ ربات خودکار توبیت خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
