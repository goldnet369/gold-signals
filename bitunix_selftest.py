import os, json, time
import bitunix_test as t

SYM = "SOLUSDT"
QTY = "0.1"


def pos_id():
    st, d = t.call("/api/v1/futures/position/get_pending_positions", {"symbol": SYM}, signed=True)
    try:
        for p in d["data"]:
            if p.get("symbol") == SYM:
                return str(p.get("positionId")), (st, d)
    except Exception:
        pass
    return None, (st, d)


def main():
    if os.environ.get("CONFIRM") != "yes":
        t.say("⚠️ آزمایش واقعی بیتیونیکس اجرا نشد: تأیید «yes» داده نشده.")
        return
    A, B = [], []
    A.append("🧪 آزمایش واقعی کوچک بیتیونیکس: %s، مقدار %s (حدود ۶ دلار)، ایزوله، اهرم ۳" % (SYM, QTY))
    st, d = t.call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
    try:
        avail = float(d["data"]["available"])
    except Exception:
        avail = None
    A.append("۱) موجودی آزاد: %s" % avail)
    if avail is None or avail < 3:
        t.say("\n".join(A + ["⛔ موجودی کافی نیست (حداقل ۳ دلار). ادامه داده نشد."]))
        return
    st, d = t.call("/api/v1/futures/account/change_margin_mode",
                   body={"symbol": SYM, "marginCoin": "USDT", "marginMode": "ISOLATION"}, signed=True, method="POST")
    A.append("۲) ایزوله: %s %s" % (st, t.j(d, 120)))
    st, d = t.call("/api/v1/futures/account/change_leverage",
                   body={"symbol": SYM, "marginCoin": "USDT", "leverage": 3}, signed=True, method="POST")
    A.append("۳) اهرم ۳: %s %s" % (st, t.j(d, 120)))
    st, d = t.call("/api/v1/futures/market/tickers", {"symbols": SYM})
    try:
        px = float(d["data"][0]["lastPrice"])
    except Exception:
        px = 0
    A.append("۴) قیمت: %s" % px)
    if not px:
        t.say("\n".join(A + ["⛔ قیمت خوانده نشد."]))
        return
    sl = "%.2f" % (px * 0.95)
    st, d = t.call("/api/v1/futures/trade/place_order",
                   body={"symbol": SYM, "qty": QTY, "side": "BUY", "tradeSide": "OPEN", "orderType": "MARKET",
                         "slPrice": sl, "slStopType": "MARK_PRICE", "slOrderType": "MARKET",
                         "clientId": "gp1t%d" % int(time.time())}, signed=True, method="POST")
    A.append("۵) باز کردن خرید با حد ضرر %s: %s %s" % (sl, st, t.j(d, 300)))
    t.say("\n".join(A))
    ok = st == 200 and isinstance(d, dict) and d.get("code") == 0
    if not ok:
        return
    pid = None
    try:
        time.sleep(4)
        pid, (st, d) = pos_id()
        B.append("۶) پوزیشن: id=%s %s" % (pid, t.j(d, 500)))
        st, d = t.call("/api/v1/futures/tpsl/get_pending_orders", {"symbol": SYM}, signed=True)
        B.append("۷) حد ضرر/سود ثبت‌شده: %s %s" % (st, t.j(d, 500)))
        if pid:
            sl2 = "%.2f" % (px * 0.96)
            st, d = t.call("/api/v1/futures/tpsl/position/modify_order",
                           body={"symbol": SYM, "positionId": pid, "slPrice": sl2, "slStopType": "MARK_PRICE"},
                           signed=True, method="POST")
            B.append("۸) جابه‌جایی حد ضرر به %s (modify): %s %s" % (sl2, st, t.j(d, 250)))
            if not (isinstance(d, dict) and d.get("code") == 0):
                st, d = t.call("/api/v1/futures/tpsl/position/place_order",
                               body={"symbol": SYM, "positionId": pid, "slPrice": sl2, "slStopType": "MARK_PRICE"},
                               signed=True, method="POST")
                B.append("۸ب) جابه‌جایی با place_order: %s %s" % (st, t.j(d, 250)))
            time.sleep(2)
            st, d = t.call("/api/v1/futures/tpsl/get_pending_orders", {"symbol": SYM}, signed=True)
            B.append("۹) حد ضرر بعد از جابه‌جایی: %s %s" % (st, t.j(d, 500)))
    finally:
        if not pid:
            pid, _ = pos_id()
        if pid:
            st, d = t.call("/api/v1/futures/trade/place_order",
                           body={"symbol": SYM, "qty": QTY, "side": "SELL", "tradeSide": "CLOSE", "orderType": "MARKET",
                                 "positionId": pid, "clientId": "gp1c%d" % int(time.time())},
                           signed=True, method="POST")
            B.append("۱۰) بستن پوزیشن: %s %s" % (st, t.j(d, 250)))
        else:
            B.append("۱۰) پوزیشن پیدا نشد؛ در اپ بیتیونیکس دستی بررسی کن.")
        time.sleep(3)
        p2, (st, d) = pos_id()
        B.append("۱۱) پوزیشن بعد از بستن: %s" % (p2 or "ندارد ✅"))
        st, d = t.call("/api/v1/futures/tpsl/get_pending_orders", {"symbol": SYM}, signed=True)
        B.append("۱۲) حد ضرر باقی‌مانده: %s %s" % (st, t.j(d, 300)))
        st, d = t.call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
        B.append("۱۳) حساب: %s" % t.j(d, 300))
        t.say("\n".join(B))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        t.say("⚠️ آزمایش واقعی بیتیونیکس خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
