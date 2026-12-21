import os, json, time, urllib.request
import bitunix_test as bx

TOK = os.environ.get("GP1_BALE_TOKEN", "")
OWNERS = {x for x in (os.environ.get("GP1_CHAT_ID", ""), os.environ.get("BITUNIX_OWNER_ID", "")) if x}
B_ON = "🟢 روشن"
B_OFF = "🔴 خاموش"
B_YES = "✅ بله، خاموش کن و همه را ببند"
B_NO = "❌ لغو"
MAIN_KB = [[{"text": B_ON}, {"text": B_OFF}]]
CONF_KB = [[{"text": B_YES}], [{"text": B_NO}]]
CONFIRM_MIN = 60


def api(method, payload):
    req = urllib.request.Request("https://tapi.bale.ai/bot%s/%s" % (TOK, method),
                                 data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print("bale api failed", method, str(e)[:100])
        return {}


def reply(chat, text, kb):
    p = {"chat_id": chat, "text": text[:3900]}
    if kb:
        p["reply_markup"] = {"keyboard": kb, "resize_keyboard": True}
    api("sendMessage", p)


def ok(st, d):
    return st == 200 and isinstance(d, dict) and d.get("code") == 0


def positions():
    st, r = bx.call("/api/v1/futures/position/get_pending_positions", signed=True)
    if not ok(st, r):
        return None, "%s %s" % (st, str(r)[:150])
    return r.get("data") or [], ""


def close_all(live):
    if not live:
        return ["🧪 حالت آزمایشی: چیزی روی صرافی بسته نشد."], 0
    rows, err = positions()
    if rows is None:
        return ["❌ خواندن پوزیشن‌ها ناموفق: " + err], -1
    lines = []
    for p in rows:
        sym = p.get("symbol")
        st, r = bx.call("/api/v1/futures/trade/place_order", body={
            "symbol": sym, "qty": str(p.get("qty")), "side": "SELL" if p.get("side") == "BUY" else "BUY",
            "tradeSide": "CLOSE", "orderType": "MARKET", "positionId": str(p.get("positionId")),
            "clientId": "off%s%d" % (sym, int(time.time()))}, signed=True, method="POST")
        good = ok(st, r)
        lines.append("%s %s %s" % ("✅" if good else "❌", sym, "" if good else str(r)[:100]))
    time.sleep(3)
    rest, err = positions()
    return lines, (len(rest) if rest is not None else -1)


def status(state, live):
    return "وضعیت: %s | حالت: %s | معامله‌ی باز ثبت‌شده: %d" % (
        "🟢 روشن" if state.get("enabled", True) else "🔴 خاموش",
        "واقعی" if live else "آزمایشی", len(state.get("open", {})))


WARN = ("⚠️ مطمئنی؟ اگر خاموش کنی:\n"
        "• همه‌ی معامله‌های باز در Bitunix با قیمت بازار بسته می‌شوند (با سود یا ضرر فعلی، و حتی معامله‌هایی که دستی باز کرده‌ای).\n"
        "• تا وقتی دوباره «روشن» نزنی، معامله‌ی جدید باز نمی‌شود.\n"
        "• سیگنال‌هایی که الان باز هستند دوباره باز نمی‌شوند؛ فقط سیگنال‌های تازه.\n\n"
        "برای ادامه تأیید را بزن.")


def handle(state, live, pos_all):
    if not TOK:
        return
    state.setdefault("enabled", True)
    state.setdefault("upd", 0)
    state.setdefault("confirm", 0)
    resp = api("getUpdates", {"offset": state["upd"], "timeout": 0, "limit": 50})
    for u in resp.get("result") or []:
        state["upd"] = max(state["upd"], u["update_id"] + 1)
        m = u.get("message") or {}
        text = (m.get("text") or "").strip()
        chat = str((m.get("chat") or {}).get("id", ""))
        uid = str((m.get("from") or {}).get("id", ""))
        if not text or not chat:
            continue
        if chat not in OWNERS and uid not in OWNERS:
            reply(chat, "این ربات خصوصی است. شناسه‌ی شما: %s" % uid, None)
            continue
        if text == B_ON:
            state["enabled"] = True
            state["confirm"] = 0
            reply(chat, "🟢 ترید خودکار روشن شد؛ هر ۳۱ ارز گلد پلاس ۱ فعال است.\n" + status(state, live), MAIN_KB)
        elif text == B_OFF:
            state["confirm"] = time.time()
            reply(chat, WARN, CONF_KB)
        elif text == B_YES:
            if state["confirm"] and time.time() - state["confirm"] <= CONFIRM_MIN * 60:
                lines, rest = close_all(live)
                state["enabled"] = False
                state["open"] = {}
                state["confirm"] = 0
                for coin, p in (pos_all or {}).items():
                    state["skipped"].append(coin + ":" + p["t"])
                msg = "🔴 ترید خودکار خاموش شد.\n" + "\n".join(lines or ["معامله‌ی بازی نبود."])
                if rest != 0:
                    msg += "\n⚠️ بررسی کن: ممکن است هنوز پوزیشن باز مانده باشد (%s). در اپ Bitunix ببین." % rest
                reply(chat, msg, MAIN_KB)
            else:
                reply(chat, "تأیید منقضی شد. دوباره «خاموش» را بزن.", MAIN_KB)
        elif text == B_NO:
            state["confirm"] = 0
            reply(chat, "لغو شد؛ ترید همان‌طور که بود ماند.\n" + status(state, live), MAIN_KB)
        else:
            reply(chat, "منوی ربات ترید خودکار\n" + status(state, live), MAIN_KB)
