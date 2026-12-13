import os, json, time
import toobit_trader as t

COIN = "SOL"
QTY = "0.01"


def j(x, n=380):
    return (json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x)[:n]


def cid(tag):
    return "gp1%s%d" % (tag, int(time.time() * 1000))


def main():
    if os.environ.get("CONFIRM") != "yes":
        t.say("⚠️ آزمایش واقعی توبیت اجرا نشد: تأیید «yes» داده نشده.")
        return
    S = t.sym(COIN)
    A, B = [], []
    A.append("🧪 آزمایش واقعی کوچک توبیت: %s، مقدار %s (حدود ۱ دلار)، ایزوله، اهرم ۳" % (S, QTY))
    st, r = t.call("/api/v1/futures/marginType", {"symbol": S, "marginType": "ISOLATED"}, signed=True, method="POST")
    A.append("۱) نوع حاشیه ایزوله: %s %s" % (st, j(r, 160)))
    st, r = t.call("/api/v1/futures/leverage", {"symbol": S, "leverage": 3}, signed=True, method="POST")
    A.append("۲) اهرم ۳: %s %s" % (st, j(r, 160)))
    if st != 200:
        A.append("⛔ ادامه داده نشد.")
        t.say("\n".join(A))
        return
    px = t.price_of(COIN, 0)
    A.append("۳) قیمت: %s" % px)
    if not px:
        A.append("⛔ قیمت خوانده نشد؛ ادامه داده نشد.")
        t.say("\n".join(A))
        return
    sl = round(px * 0.95, 2)
    opened = False
    try:
        st, r = t.call("/api/v1/futures/order", {"symbol": S, "side": "BUY_OPEN", "type": "MARKET", "quantity": QTY,
                                                  "newClientOrderId": cid("o"),
                                                  "stopLoss": "%.8g" % sl, "slTriggerBy": "market_price",
                                                  "slOrderType": "MARKET"}, signed=True, method="POST")
        A.append("۴) باز کردن خرید با حد ضرر %s: %s %s" % (sl, st, j(r, 300)))
        opened = st == 200
        if opened:
            time.sleep(4)
            st, r = t.call("/api/v1/futures/positions", {"side": "LONG"}, signed=True)
            B.append("۵) پوزیشن: %s %s" % (st, j(r, 600)))
            st, r = t.call("/api/v1/futures/openOrders", {"symbol": S}, signed=True)
            B.append("۶) سفارش‌های باز: %s %s" % (st, j(r, 500)))
            st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
            B.append("۷) سفارش‌های شرطی: %s %s" % (st, j(r, 500)))
            st, r = t.call("/api/v1/futures/position/trading-stop",
                           {"symbol": S, "side": "LONG", "stopLoss": "%.8g" % round(px * 0.96, 2),
                            "slTriggerBy": "market_price"}, signed=True, method="POST")
            B.append("۸) جابه‌جایی حد ضرر به %s: %s %s" % (round(px * 0.96, 2), st, j(r, 300)))
            time.sleep(2)
            st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
            B.append("۹) سفارش‌های شرطی بعد از جابه‌جایی: %s %s" % (st, j(r, 500)))
    finally:
        if opened:
            st, r = t.call("/api/v1/futures/order", {"symbol": S, "side": "SELL_CLOSE", "type": "MARKET",
                                                      "quantity": QTY, "newClientOrderId": cid("c")},
                           signed=True, method="POST")
            B.append("۱۰) بستن پوزیشن: %s %s" % (st, j(r, 300)))
            time.sleep(3)
            st, r = t.call("/api/v1/futures/positions", {"side": "LONG"}, signed=True)
            B.append("۱۱) پوزیشن بعد از بستن: %s %s" % (st, j(r, 300)))
            st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
            B.append("۱۲) سفارش شرطی باقی‌مانده: %s %s" % (st, j(r, 400)))
            bal = t.balance()
            B.append("۱۳) موجودی: %s" % (bal,))
    t.say("\n".join(A))
    if B:
        t.say("\n".join(B))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        t.say("⚠️ آزمایش واقعی توبیت خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
