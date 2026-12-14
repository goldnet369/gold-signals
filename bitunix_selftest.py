import os, json, time
import bitunix_test as t

SYM = "SOLUSDT"
QTY = "0.1"


def pos_id():
    st, d = t.call("/api/v1/futures/position/get_pending_positions", {"symbol": SYM}, signed=True)
    try:
        for p in d["data"]:
            if p.get("symbol") == SYM:
                return str(p.get("positionId"))
    except Exception:
        pass
    return None


def get_sl():
    st, d = t.call("/api/v1/futures/tpsl/get_pending_orders", {"symbol": SYM}, signed=True)
    try:
        x = d["data"][0]
        return x.get("id"), float(x.get("slPrice"))
    except Exception:
        return None, None


def post(path, body):
    st, d = t.call(path, body=body, signed=True, method="POST")
    return "%s %s" % (st, t.j(d, 160))


def main():
    if os.environ.get("CONFIRM") != "yes":
        t.say("⚠️ آزمایش واقعی بیتیونیکس اجرا نشد: تأیید «yes» داده نشده.")
        return
    A, B = [], []
    A.append("🧪 آزمایش ۲: جابه‌جایی حد ضرر بیتیونیکس (%s، مقدار %s، ایزوله، اهرم ۳)" % (SYM, QTY))
    st, d = t.call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
    try:
        avail = float(d["data"]["available"])
    except Exception:
        avail = None
    A.append("موجودی آزاد: %s" % avail)
    if avail is None or avail < 3:
        t.say("\n".join(A + ["⛔ موجودی کافی نیست."]))
        return
    t.call("/api/v1/futures/account/change_margin_mode",
           body={"symbol": SYM, "marginCoin": "USDT", "marginMode": "ISOLATION"}, signed=True, method="POST")
    t.call("/api/v1/futures/account/change_leverage",
           body={"symbol": SYM, "marginCoin": "USDT", "leverage": 3}, signed=True, method="POST")
    st, d = t.call("/api/v1/futures/market/tickers", {"symbols": SYM})
    try:
        px = float(d["data"][0]["lastPrice"])
    except Exception:
        px = 0
    if not px:
        t.say("\n".join(A + ["⛔ قیمت خوانده نشد."]))
        return
    sl0 = "%.2f" % (px * 0.95)
    st, d = t.call("/api/v1/futures/trade/place_order",
                   body={"symbol": SYM, "qty": QTY, "side": "BUY", "tradeSide": "OPEN", "orderType": "MARKET",
                         "slPrice": sl0, "slStopType": "MARK_PRICE", "slOrderType": "MARKET",
                         "clientId": "gp1t%d" % int(time.time())}, signed=True, method="POST")
    A.append("باز کردن با حد ضرر %s: %s %s" % (sl0, st, t.j(d, 150)))
    t.say("\n".join(A))
    if not (st == 200 and isinstance(d, dict) and d.get("code") == 0):
        return
    pid = None
    try:
        time.sleep(4)
        pid = pos_id()
        oid, cur = get_sl()
        B.append("پوزیشن %s | سفارش حد ضرر %s | حد ضرر فعلی %s" % (pid, oid, cur))
        step = 0
        done = False
        names = ["modify (positionId)", "modify بعد از ۵ ثانیه انتظار", "place_order روی همان پوزیشن",
                 "modify با شناسه‌ی سفارش (tpsl/modify_order)", "حذف سفارش و ثبت دوباره"]
        for k in range(5):
            target = round(px * (0.96 + 0.004 * k), 2)
            tgt = "%.2f" % target
            if k == 0:
                r = post("/api/v1/futures/tpsl/position/modify_order",
                         {"symbol": SYM, "positionId": pid, "slPrice": tgt, "slStopType": "MARK_PRICE"})
                time.sleep(2)
            elif k == 1:
                r = "فقط انتظار"
                time.sleep(5)
            elif k == 2:
                r = post("/api/v1/futures/tpsl/position/place_order",
                         {"symbol": SYM, "positionId": pid, "slPrice": tgt, "slStopType": "MARK_PRICE"})
                time.sleep(3)
            elif k == 3:
                oid, _ = get_sl()
                r = post("/api/v1/futures/tpsl/modify_order",
                         {"orderId": str(oid), "slPrice": tgt, "slStopType": "MARK_PRICE", "slQty": QTY})
                time.sleep(3)
            else:
                oid, _ = get_sl()
                r1 = post("/api/v1/futures/tpsl/cancel_order", {"symbol": SYM, "orderId": str(oid)})
                time.sleep(2)
                r2 = post("/api/v1/futures/tpsl/position/place_order",
                          {"symbol": SYM, "positionId": pid, "slPrice": tgt, "slStopType": "MARK_PRICE"})
                r = "cancel: %s | place: %s" % (r1, r2)
                time.sleep(3)
            oid, cur = get_sl()
            hit = cur is not None and abs(cur - target) < 0.02
            B.append("%d) %s ← هدف %s: %s | حد ضرر بعدش: %s %s" % (k + 1, names[k], tgt, r, cur, "✅ عوض شد" if hit else "❌"))
            if hit and k != 1:
                done = True
                break
            if hit:
                done = True
                break
        B.append("نتیجه: %s" % ("یک روش جواب داد ✅" if done else "هیچ روشی حد ضرر را عوض نکرد ❌"))
    finally:
        if not pid:
            pid = pos_id()
        if pid:
            st, d = t.call("/api/v1/futures/trade/place_order",
                           body={"symbol": SYM, "qty": QTY, "side": "SELL", "tradeSide": "CLOSE", "orderType": "MARKET",
                                 "positionId": pid, "clientId": "gp1c%d" % int(time.time())},
                           signed=True, method="POST")
            B.append("بستن پوزیشن: %s %s" % (st, t.j(d, 150)))
        else:
            B.append("پوزیشن پیدا نشد؛ در اپ بیتیونیکس دستی بررسی کن.")
        time.sleep(3)
        B.append("پوزیشن بعد از بستن: %s" % (pos_id() or "ندارد ✅"))
        oid, cur = get_sl()
        if oid:
            B.append("حد ضرر باقی‌مانده %s؛ حذف: %s" % (oid, post("/api/v1/futures/tpsl/cancel_order", {"symbol": SYM, "orderId": str(oid)})))
        else:
            B.append("حد ضرر باقی‌مانده: ندارد ✅")
        st, d = t.call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
        try:
            B.append("موجودی: %s" % d["data"]["available"])
        except Exception:
            pass
        t.say("\n".join(B))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        t.say("⚠️ آزمایش واقعی بیتیونیکس خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
