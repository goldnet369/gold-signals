import json, time
from decimal import Decimal, ROUND_DOWN
from scalp_core import ok, bale, say, OWNER, TOK, specs, prices, positions, balance, post, close_pos

COINS = "BTC ETH SOL XRP DOGE BNB ADA AVAX LINK DOT LTC BCH TRX NEAR APT ARB OP SUI INJ ATOM FIL AAVE UNI ETC HBAR TON PEPE WIF SEI TIA RENDER".split()
LEV = 20
MARGIN = 2.5          # margin per trade (USDT)
MAX_POS = 2
LOSS_USD = 1.0        # max loss per trade (stop is set so that the loss is about this)
RR = 2.0              # take-profit = RR x stop distance (about +2$)
DAY_LOSS = 2.0        # total loss that stops the whole session
R5, R15 = 0.5, 0.8    # entry: momentum over ~5 and ~15 minutes, %
HOLD_MIN = 45
COOL_MIN = 30
HOURS = 24
FEE = 0.0006          # per side, estimate
ST = "scalp_state.json"
B_GO, B_STOP, B_REP = "▶️ شروع", "🔴 توقف و بستن همه", "📊 گزارش"
KB = [[{"text": B_GO}, {"text": B_REP}], [{"text": B_STOP}]]


def load():
    try:
        return json.load(open(ST))
    except Exception:
        return {"run": False, "upd": 0, "open": {}, "done": [], "cool": {}, "t0": 0, "last_rep": 0, "hist": {}}


def ret_at(h, now, sec):
    best = None
    for t, p in h[:-1]:
        age = now - t
        if abs(age - sec) <= 0.4 * sec and (best is None or abs(age - sec) < abs(best[0] - sec)):
            best = (age, p)
    return None if best is None else (h[-1][1] / best[1] - 1) * 100


def signal(h, now):
    r5, r15 = ret_at(h, now, 300), ret_at(h, now, 900)
    if r5 is None or r15 is None or abs(r5) > 4:
        return 0
    ps = [p for t, p in h]
    if r5 >= R5 and r15 >= R15 and h[-1][1] >= max(ps) * 0.999:
        return 1
    if r5 <= -R5 and r15 <= -R15 and h[-1][1] <= min(ps) * 1.001:
        return -1
    return 0


def total(s):
    return sum(x["pnl"] for x in s["done"] if x["t"] >= s["t0"]) + sum(o["est"] for o in s["open"].values())


def report(s):
    d = [x for x in s["done"] if x["t"] >= s["t0"]]
    w = sum(1 for x in d if x["pnl"] > 0)
    return "📊 گزارش (تخمینی، با کارمزد)\nبسته‌شده: %d | برد: %d | باخت: %d\nسود/زیان کل: %+.2f$\nباز: %d | مانده‌ی زمان: %.1f ساعت" % (
        len(d), w, len(d) - w, total(s), len(s["open"]), max(0, HOURS - (time.time() - s["t0"]) / 3600))


def stop_all(chat, s, why):
    rows = positions()
    if rows is None:
        say(chat, "❌ خواندن پوزیشن‌ها ناموفق؛ دوباره «توقف» را بزن یا در اپ Bitunix ببند.", KB)
        return
    mine = {c + "USDT" for c in s["open"]}
    lines = []
    for p in rows:
        if p["symbol"] in mine:
            st, r = close_pos(p, p.get("qty"))
            lines.append("%s %s" % ("✅" if ok(st, r) else "❌", p["symbol"]))
    for c, o in list(s["open"].items()):
        s["done"].append({"t": time.time(), "coin": c, "pnl": o["est"]})
    s["open"] = {}
    s["run"] = False
    say(chat, "🔴 %s\n%s\n\n%s" % (why, "\n".join(lines) or "معامله‌ی بازی نبود.", report(s)), KB)


def enter(chat, s, coin, d, px, sp):
    minq, bp, qp = sp[coin + "USDT"]
    step = Decimal(1).scaleb(-bp)
    qty = (Decimal(str(MARGIN * LEV / px)) / step).to_integral_value(rounding=ROUND_DOWN) * step
    s["cool"][coin] = time.time() + COOL_MIN * 60
    if qty < minq:
        return
    notional = float(qty) * px
    sl_pct = max(0.5, min(3.5, (LOSS_USD - 2 * FEE * notional) / notional * 100))
    sym = coin + "USDT"
    post("/api/v1/futures/account/change_margin_mode", {"symbol": sym, "marginCoin": "USDT", "marginMode": "ISOLATION"})
    st, r = post("/api/v1/futures/account/change_leverage", {"symbol": sym, "marginCoin": "USDT", "leverage": LEV})
    if not ok(st, r):
        return
    sl = px * (1 - sl_pct / 100 * d)
    st, r = post("/api/v1/futures/trade/place_order", {
        "symbol": sym, "qty": str(qty), "side": "BUY" if d == 1 else "SELL", "tradeSide": "OPEN", "orderType": "MARKET",
        "slPrice": "%.*f" % (qp, sl), "slStopType": "MARK_PRICE", "slOrderType": "MARKET",
        "clientId": "sc%s%d" % (coin, int(time.time()))})
    if not ok(st, r):
        print("order failed", coin, st, str(r)[:150])
        return
    s["open"][coin] = {"d": d, "entry": px, "qty": str(qty), "t": time.time(), "be": False, "qp": qp, "est": 0.0,
                       "sl": sl_pct, "tp": sl_pct * RR}
    say(chat, "🟢 %s %s | قیمت %.6g | SL %.6g (ضرر ≈ %.1f$) | هدف +%.2f٪ (≈ +%.1f$) | %dx ایزوله" % (
        "لانگ" if d == 1 else "شورت", coin, px, sl, LOSS_USD, sl_pct * RR, LOSS_USD * RR, LEV))


def manage(chat, s, px, rows):
    live = {p["symbol"]: p for p in rows}
    for coin, o in list(s["open"].items()):
        sym, p, d = coin + "USDT", live.get(coin + "USDT"), o["d"]
        last, q = px.get(sym), float(o["qty"])
        mv = ((last / o["entry"] - 1) * 100 * d) if last else 0.0
        if last:
            o["est"] = (last - o["entry"]) * d * q - 2 * FEE * o["entry"] * q
        if not p:
            if o["be"] and o["est"] < 0:
                o["est"] = -2 * FEE * o["entry"] * q
            elif mv <= -0.8 * o["sl"]:
                o["est"] = -LOSS_USD
            s["done"].append({"t": time.time(), "coin": coin, "pnl": o["est"]})
            del s["open"][coin]
            say(chat, "%s %s روی صرافی بسته شد (حد ضرر/سود) ≈ %+.2f$" % ("✅" if o["est"] > 0 else "🔻", coin, o["est"]))
            continue
        why = None
        if mv >= o["tp"]:
            why = "هدف سود"
        elif o["est"] <= -LOSS_USD:
            why = "سقف ضرر"
        elif time.time() - o["t"] > HOLD_MIN * 60:
            why = "زمان"
        if why:
            st, r = close_pos(p, p.get("qty"))
            if ok(st, r):
                s["done"].append({"t": time.time(), "coin": coin, "pnl": o["est"]})
                del s["open"][coin]
                say(chat, "%s %s بسته شد (%s) ≈ %+.2f$" % ("✅" if o["est"] > 0 else "🔻", coin, why, o["est"]))
        elif mv >= o["sl"] and not o["be"]:
            o["be"] = True
            post("/api/v1/futures/tpsl/position/place_order", {
                "symbol": sym, "positionId": str(p.get("positionId")),
                "slPrice": "%.*f" % (o["qp"], o["entry"] * (1 + 0.0006 * d)), "slStopType": "MARK_PRICE"})


def poll(s):
    for u in bale("getUpdates", {"offset": s["upd"], "timeout": 0, "limit": 30}).get("result") or []:
        s["upd"] = max(s["upd"], u["update_id"] + 1)
        m = u.get("message") or {}
        t, chat = (m.get("text") or "").strip(), str((m.get("chat") or {}).get("id", ""))
        if not t or not chat:
            continue
        if chat != OWNER:
            say(chat, "این ربات خصوصی است. شناسه‌ی شما: %s" % chat)
        elif t == B_GO and not s["run"]:
            av, err = balance()
            if av is None:
                say(chat, "❌ اتصال به Bitunix ناموفق: " + err, KB)
            else:
                s.update(run=True, t0=time.time(), last_rep=time.time(), open={}, cool={})
                say(chat, "▶️ شروع شد؛ ۲۴ ساعت، %d ارز، اهرم %dx ایزوله، حاشیه‌ی هر معامله %.1f$.\nموجودی آزاد: %.2f$\nضرر هر معامله ≈ %.1f$ | سقف ضرر کل: %.1f$ (بعدش خودکار می‌ایستد)\nاولین معامله حداقل ۱۵ دقیقه‌ی دیگر ممکن است." % (
                    len(COINS), LEV, MARGIN, av, LOSS_USD, DAY_LOSS), KB)
        elif t == B_GO:
            say(chat, "از قبل روشن است.\n" + report(s), KB)
        elif t == B_STOP:
            stop_all(chat, s, "توقف دستی")
        elif t == B_REP:
            say(chat, report(s) if s["t0"] else "هنوز شروع نشده.", KB)
        else:
            say(chat, "دکمه‌ها را بزن.", KB)


def whoami():
    for u in bale("getUpdates", {"offset": 0, "timeout": 0, "limit": 5}).get("result") or []:
        c = str(((u.get("message") or {}).get("chat") or {}).get("id", ""))
        if c:
            say(c, "شناسه‌ی شما: %s\nاین را به‌عنوان SC_CHAT_ID بگذار." % c)
            return


def main():
    if TOK and not OWNER:
        return whoami()
    if not (OWNER and TOK):
        print("SC_BALE_TOKEN / SC_CHAT_ID not set")
        return
    s = load()
    s.setdefault("hist", {})
    poll(s)
    sp = specs()
    coins = [c for c in COINS if c + "USDT" in sp]
    px = prices([c + "USDT" for c in coins])
    now = time.time()
    for sym, p in px.items():
        h = s["hist"].setdefault(sym[:-4], [])
        h.append([now, p])
        del h[:-6]
    if s["run"] and px:
        rows = positions()
        if rows is not None:
            manage(OWNER, s, px, rows)
            if total(s) <= -DAY_LOSS:
                stop_all(OWNER, s, "سقف ضرر (%.1f$) رسید؛ ربات متوقف شد." % DAY_LOSS)
            elif now - s["t0"] > HOURS * 3600:
                stop_all(OWNER, s, "۲۴ ساعت تمام شد.")
            else:
                for c in coins:
                    if len(s["open"]) >= MAX_POS:
                        break
                    if c in s["open"] or s["cool"].get(c, 0) > now or any(p["symbol"] == c + "USDT" for p in rows):
                        continue
                    d = signal(s["hist"].get(c, []), now) if len(s["hist"].get(c, [])) > 3 else 0
                    if d:
                        enter(OWNER, s, c, d, px[c + "USDT"], sp)
                if s["run"] and now - s["last_rep"] > 3600:
                    s["last_rep"] = now
                    say(OWNER, report(s), KB)
    s["done"] = s["done"][-200:]
    json.dump(s, open(ST, "w"))


if __name__ == "__main__":
    main()
