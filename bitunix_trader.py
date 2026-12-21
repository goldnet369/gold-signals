import os, json, time
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_DOWN
import bitunix_test as bx
import bitunix_ctrl as ctl

LIVE = os.environ.get("TRADE_LIVE", "") == "1"
SRC_STATE = "goldplus1_state.json"
STATE_FILE = "bitunix_state.json"
CORE = ["BTC", "ETH", "SOL", "XAUT"]
ALL_COINS = True
MARGIN = 3.0
MAX_MARGIN = 5.0
MAX_LEV = 10
RISK_PCT_OF_MARGIN = 20
MAX_OPEN = 3
STALE_MIN = 70
STOP_FRAC = 0.70
UTC = timezone.utc
say = bx.say


def sym(coin):
    return coin + "USDT"


def norm(c):
    return c.upper().replace("/USDT", "").replace("USDT", "").replace("-", "")


def post(path, body):
    return bx.call(path, body=body, signed=True, method="POST")


def ok(st, d):
    return st == 200 and isinstance(d, dict) and d.get("code") == 0


def specs():
    st, d = bx.call("/api/v1/futures/market/trading_pairs")
    out = {}
    try:
        for x in d["data"]:
            out[x["symbol"]] = (Decimal(str(x["minTradeVolume"])), int(x["basePrecision"]), int(x["quotePrecision"]))
    except Exception:
        pass
    return out


def last_price(coin, fallback):
    st, d = bx.call("/api/v1/futures/market/tickers", {"symbols": sym(coin)})
    try:
        return float(d["data"][0]["lastPrice"])
    except Exception:
        return fallback


def account():
    st, d = bx.call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
    try:
        a = d["data"]
        avail = float(a["available"])
        eq = avail + float(a.get("frozen", 0)) + float(a.get("margin", 0)) + float(a.get("crossUnrealizedPNL", 0)) + float(a.get("isolationUnrealizedPNL", 0))
        return eq, avail
    except Exception:
        return None


def find_pos(coin, d):
    st, r = bx.call("/api/v1/futures/position/get_pending_positions", {"symbol": sym(coin)}, signed=True)
    try:
        for p in r["data"]:
            if p.get("symbol") == sym(coin) and p.get("side") == ("BUY" if d == 1 else "SELL"):
                return str(p["positionId"])
    except Exception:
        pass
    return None


def set_sl(coin, pid, price, qp):
    return post("/api/v1/futures/tpsl/position/place_order",
                {"symbol": sym(coin), "positionId": pid, "slPrice": "%.*f" % (qp, price), "slStopType": "MARK_PRICE"})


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
    return now <= datetime.fromisoformat(pos["t"]) + timedelta(hours=4, minutes=STALE_MIN)


def open_trade(state, coin, pos, sp, now):
    d = pos["d"]
    s = sp.get(sym(coin))
    head = "🤖 ربات خودکار | %s %s" % ("خرید" if d == 1 else "فروش", coin)
    if not s:
        say("⚠️ %s\nقرارداد %s پیدا نشد." % (head, sym(coin)))
        state["skipped"].append(coin + ":" + pos["t"])
        return
    minq, bp, qp = s
    px = last_price(coin, pos["entry"])
    pct = pos["risk"] / pos["entry"] * 100
    lev = max(1, min(MAX_LEV, int(RISK_PCT_OF_MARGIN / max(pct, 0.05))))
    step = Decimal(1).scaleb(-bp)
    qty = (Decimal(str(MARGIN * lev / px)) / step).to_integral_value(rounding=ROUND_DOWN) * step
    margin = MARGIN
    if qty < minq:
        need = float(minq) * px / lev
        if need > MAX_MARGIN:
            say("⚠️ %s\nحداقل مقدار %s حاشیه‌ی %.1f دلار می‌خواهد (سقف %.0f)؛ رد شد." % (head, minq, need, MAX_MARGIN))
            state["skipped"].append(coin + ":" + pos["t"])
            return
        qty, margin = minq, need
    sl = pos.get("sl_sent", pos["sl0"])
    if not LIVE:
        say("%s\n🧪 حالت آزمایشی (سفارش ثبت نشد)\nمقدار: %s | اهرم %dx ایزوله | حاشیه %.1f دلار\nقیمت: %.6g | حد ضرر: %.6g (%.1f٪ فاصله)" % (
            head, qty, lev, margin, px, sl, pct))
        state["open"][coin] = {"d": d, "qty": str(qty), "sl": sl, "t": pos["t"], "dry": True, "pid": None}
        return
    post("/api/v1/futures/account/change_margin_mode", {"symbol": sym(coin), "marginCoin": "USDT", "marginMode": "ISOLATION"})
    st, r = post("/api/v1/futures/account/change_leverage", {"symbol": sym(coin), "marginCoin": "USDT", "leverage": lev})
    if not ok(st, r):
        say("%s\n❌ تنظیم اهرم ناموفق: %s %s" % (head, st, str(r)[:200]))
        return
    st, r = post("/api/v1/futures/trade/place_order", {
        "symbol": sym(coin), "qty": str(qty), "side": "BUY" if d == 1 else "SELL", "tradeSide": "OPEN",
        "orderType": "MARKET", "slPrice": "%.*f" % (qp, sl), "slStopType": "MARK_PRICE", "slOrderType": "MARKET",
        "clientId": "gp1%s%d" % (coin, int(time.time()))})
    if not ok(st, r):
        say("%s\n❌ سفارش ثبت نشد: %s %s" % (head, st, str(r)[:250]))
        state["skipped"].append(coin + ":" + pos["t"])
        return
    time.sleep(3)
    pid = find_pos(coin, d)
    state["open"][coin] = {"d": d, "qty": str(qty), "sl": sl, "t": pos["t"], "dry": False, "pid": pid}
    note = ""
    if not pid:
        note = "\n⚠️ شناسه‌ی پوزیشن هنوز پیدا نشد؛ دفعه‌ی بعد دوباره بررسی می‌شود."
    say("%s\n✅ سفارش ثبت شد\nمقدار: %s | اهرم %dx ایزوله | حاشیه %.1f دلار\nحد ضرر روی صرافی: %.6g%s" % (
        head, qty, lev, margin, sl, note))


def sync_sl(state, coin, pos, sp):
    o = state["open"][coin]
    want = pos.get("sl_sent", pos["sl0"])
    if abs(want - o["sl"]) < 1e-12:
        return
    head = "🤖 ربات خودکار | حد ضرر جدید %s" % coin
    if o.get("dry") or not LIVE:
        say("%s\n🧪 آزمایشی: %.6g ← %.6g" % (head, o["sl"], want))
        o["sl"] = want
        return
    if not o.get("pid"):
        o["pid"] = find_pos(coin, o["d"])
    if not o.get("pid"):
        return
    st, r = set_sl(coin, o["pid"], want, sp.get(sym(coin), (0, 0, 4))[2])
    if ok(st, r):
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
    pid = find_pos(coin, o["d"])
    if pid:
        st, r = post("/api/v1/futures/trade/place_order", {
            "symbol": sym(coin), "qty": o["qty"], "side": "SELL" if o["d"] == 1 else "BUY", "tradeSide": "CLOSE",
            "orderType": "MARKET", "positionId": pid, "clientId": "gp1c%s%d" % (coin, int(time.time()))})
        say("%s\n%s با قیمت بازار بسته شد. %s" % (head, "✅" if ok(st, r) else "❌", "" if ok(st, r) else str(r)[:150]))
        if not ok(st, r):
            return
    else:
        say("%s\n✅ معامله روی صرافی بسته شده است (حد ضرر یا دستی)." % head)
    del state["open"][coin]


def main(now=None):
    now = now or datetime.now(UTC)
    if not bx.KEY or not bx.SEC:
        return
    state = load()
    try:
        with open(SRC_STATE) as f:
            raw = json.load(f).get("pos", {})
    except Exception:
        raw = None
    pos_all = {norm(k): v for k, v in (raw or {}).items() if ALL_COINS or norm(k) in CORE}
    try:
        ctl.handle(state, LIVE, pos_all)
    except Exception as e:
        print("ctl error", type(e).__name__, str(e)[:100])
    if raw is None:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
        return
    if not state["announced"]:
        say("🤖 ربات خودکار بیتیونیکس فعال شد.\nحالت: %s\n%s | اهرم خودکار تا %dx ایزوله | حاشیه هر معامله حدود %.0f دلار | حداکثر %d معامله" % (
            "واقعی" if LIVE else "آزمایشی (سفارشی ثبت نمی‌شود)",
            "همه‌ی ارزهای گلد پلاس ۱" if ALL_COINS else "فقط BTC، ETH، SOL و XAUT", MAX_LEV, MARGIN, MAX_OPEN))
        state["announced"] = True
    acc = account()
    if acc and state["start"] is None:
        state["start"] = acc[0]
    if acc and state["start"] and acc[0] < state["start"] * STOP_FRAC and not state["paused"]:
        state["paused"] = True
        say("⛔ ربات خودکار متوقف شد: موجودی از ۷۰٪ شروع کمتر شد. معامله‌ی جدید باز نمی‌شود.")
    sp = specs()
    for coin in list(state["open"]):
        p = pos_all.get(coin)
        if p and p["t"] == state["open"][coin]["t"]:
            sync_sl(state, coin, p, sp)
        else:
            close_if_gone(state, coin)
    for coin, p in pos_all.items():
        key = coin + ":" + p["t"]
        if coin in state["open"] or key in state["skipped"] or state["paused"] or not state.get("enabled", True):
            continue
        if not fresh(p, now):
            state["skipped"].append(key)
            continue
        if len(state["open"]) >= MAX_OPEN:
            say("🤖 ربات خودکار: سقف %d معامله پر است؛ %s رد شد." % (MAX_OPEN, coin))
            state["skipped"].append(key)
            continue
        if acc and acc[1] < MARGIN * 1.2:
            say("🤖 ربات خودکار: موجودی آزاد کافی نیست؛ %s رد شد." % coin)
            state["skipped"].append(key)
            continue
        open_trade(state, coin, p, sp, now)
    state["skipped"] = state["skipped"][-60:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        say("⚠️ ربات خودکار بیتیونیکس خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
