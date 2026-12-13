import os, json, time
import toobit_trader as t

COIN = "SOL"
QTY = "0.01"


def j(x, n=380):
    return (json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x)[:n]


def cid(tag):
    return "gp1%s%d" % (tag, int(time.time() * 1000))


def variants(px, close):
    up = round(px * (0.99 if close else 1.01), 2)
    return [
        ("A) LIMIT + priceType=MARKET", {"type": "LIMIT", "priceType": "MARKET"}),
        ("B) MARKET + priceType=MARKET", {"type": "MARKET", "priceType": "MARKET"}),
        ("C) MARKET ساده", {"type": "MARKET"}),
        ("D) LIMIT فوری IOC", {"type": "LIMIT", "price": "%.8g" % up, "priceType": "INPUT", "timeInForce": "IOC"}),
    ]


def place(S, side, px, close, extra=None):
    out = []
    for name, v in variants(px, close):
        o = {"symbol": S, "side": side, "quantity": QTY, "newClientOrderId": cid("x")}
        o.update(v)
        o.update(extra or {})
        st, r = t.call("/api/v1/futures/order", o, signed=True, method="POST")
        out.append("   %s: %s %s" % (name, st, j(r, 200)))
        if st == 200:
            return v, out
    return None, out


def main():
    if os.environ.get("CONFIRM") != "yes":
        t.say("⚠️ آزمایش واقعی توبیت اجرا نشد: تأیید «yes» داده نشده.")
        return
    S = t.sym(COIN)
    A, B = [], []
    A.append("🧪 آزمایش واقعی کوچک توبیت: %s، مقدار %s (حدود ۱ دلار)، ایزوله، اهرم ۳" % (S, QTY))
    st, r = t.call("/api/v1/futures/marginType", {"symbol": S, "marginType": "ISOLATED"}, signed=True, method="POST")
    A.append("۱) نوع حاشیه ایزوله: %s %s" % (st, j(r, 120)))
    st, r = t.call("/api/v1/futures/leverage", {"symbol": S, "leverage": 3}, signed=True, method="POST")
    A.append("۲) اهرم ۳: %s %s" % (st, j(r, 120)))
    if st != 200:
        t.say("\n".join(A + ["⛔ ادامه داده نشد."]))
        return
    px = t.price_of(COIN, 0)
    A.append("۳) قیمت: %s" % px)
    if not px:
        t.say("\n".join(A + ["⛔ قیمت خوانده نشد."]))
        return
    A.append("۴) باز کردن خرید (چند قالب، تا اولین موفقیت):")
    v, out = place(S, "BUY_OPEN", px, False)
    A += out
    if not v:
        A.append("⛔ هیچ قالبی قبول نشد؛ سفارشی باز نشد.")
        t.say("\n".join(A))
        return
    A.append("✅ قالب موفق: %s" % j(v, 150))
    t.say("\n".join(A))
    try:
        time.sleep(4)
        st, r = t.call("/api/v1/futures/positions", {"side": "LONG"}, signed=True)
        B.append("۵) پوزیشن: %s %s" % (st, j(r, 600)))
        sl = round(px * 0.95, 2)
        st, r = t.call("/api/v1/futures/position/trading-stop",
                       {"symbol": S, "side": "LONG", "stopLoss": "%.8g" % sl, "slTriggerBy": "market_price"},
                       signed=True, method="POST")
        B.append("۶) ثبت حد ضرر %s: %s %s" % (sl, st, j(r, 300)))
        time.sleep(2)
        st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
        B.append("۷) سفارش‌های شرطی: %s %s" % (st, j(r, 500)))
        st, r = t.call("/api/v1/futures/openOrders", {"symbol": S}, signed=True)
        B.append("۸) سفارش‌های باز: %s %s" % (st, j(r, 400)))
        sl2 = round(px * 0.96, 2)
        st, r = t.call("/api/v1/futures/position/trading-stop",
                       {"symbol": S, "side": "LONG", "stopLoss": "%.8g" % sl2, "slTriggerBy": "market_price"},
                       signed=True, method="POST")
        B.append("۹) جابه‌جایی حد ضرر به %s: %s %s" % (sl2, st, j(r, 300)))
        time.sleep(2)
        st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
        B.append("۱۰) سفارش‌های شرطی بعد از جابه‌جایی: %s %s" % (st, j(r, 500)))
    finally:
        o = {"symbol": S, "side": "SELL_CLOSE", "quantity": QTY, "newClientOrderId": cid("c")}
        o.update(v)
        if v.get("price"):
            o["price"] = "%.8g" % round(px * 0.99, 2)
        st, r = t.call("/api/v1/futures/order", o, signed=True, method="POST")
        B.append("۱۱) بستن پوزیشن: %s %s" % (st, j(r, 300)))
        time.sleep(3)
        st, r = t.call("/api/v1/futures/positions", {"side": "LONG"}, signed=True)
        B.append("۱۲) پوزیشن بعد از بستن: %s %s" % (st, j(r, 300)))
        st, r = t.call("/api/v2/futures/open-algo-orders", {"symbol": S}, signed=True)
        B.append("۱۳) سفارش شرطی باقی‌مانده: %s %s" % (st, j(r, 400)))
        B.append("۱۴) موجودی: %s" % (t.balance(),))
        t.say("\n".join(B))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        t.say("⚠️ آزمایش واقعی توبیت خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
