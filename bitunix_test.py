import os, json, time, hashlib, uuid, urllib.request, urllib.parse, urllib.error

BASE = "https://fapi.bitunix.com"
KEY = os.environ.get("BITUNIX_API_KEY", "")
SEC = os.environ.get("BITUNIX_API_SECRET", "")
TOK = os.environ.get("GP1_BALE_TOKEN", "")
CHAT = os.environ.get("GP1_CHAT_ID", "")
COINS = ["BTC", "ETH", "SOL", "XAUT"]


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


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def call(path, params=None, body=None, signed=False, method="GET"):
    p = dict(params or {})
    q = urllib.parse.urlencode(p)
    data = None
    headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "language": "en-US"}
    if signed:
        nonce = uuid.uuid4().hex
        ts = str(int(time.time() * 1000))
        qs = "".join("%s%s" % (k, p[k]) for k in sorted(p))
        bs = json.dumps(body, separators=(",", ":")) if body is not None else ""
        sign = sha(sha(nonce + ts + KEY + qs + bs) + SEC)
        headers.update({"api-key": KEY, "nonce": nonce, "timestamp": ts, "sign": sign})
        data = bs.encode() if body is not None else None
    elif body is not None:
        data = json.dumps(body, separators=(",", ":")).encode()
    req = urllib.request.Request(BASE + path + ("?" + q if q else ""), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]
    except Exception as e:
        return 0, str(e)[:200]


def j(x, n=300):
    return (json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x)[:n]


def main():
    L = ["🔌 آزمایش بیتیونیکس (بدون پول: فقط خواندن و یک سفارش که باید رد شود)"]
    if not KEY or not SEC:
        say("⚠️ رازهای BITUNIX_API_KEY یا BITUNIX_API_SECRET پیدا نشد.")
        return
    st, d = call("/api/v1/futures/market/trading_pairs")
    ok = st == 200 and isinstance(d, dict) and isinstance(d.get("data"), list)
    L.append("۱) فهرست قراردادها: %s" % ("✅ %d مورد" % len(d["data"]) if ok else "❌ %s %s" % (st, j(d, 150))))
    if ok:
        for x in d["data"]:
            if x.get("symbol") in [c + "USDT" for c in COINS]:
                L.append("   %s" % j({k: x.get(k) for k in ("symbol", "minTradeVolume", "basePrecision", "quotePrecision", "maxLeverage", "minLeverage")}, 200))
    st, d = call("/api/v1/futures/market/tickers", {"symbols": "SOLUSDT"})
    L.append("۲) قیمت SOL: %s %s" % (st, j(d, 200)))
    st, d = call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
    L.append("۳) حساب فیوچرز: %s %s" % ("✅" if st == 200 else "❌ کد %s" % st, j(d, 350)))
    avail = None
    try:
        avail = float(d["data"]["available"])
    except Exception:
        pass
    st, d = call("/api/v1/futures/position/get_pending_positions", signed=True)
    L.append("۴) پوزیشن‌های باز: %s %s" % (st, j(d, 150)))
    st, d = call("/api/v1/futures/account/change_margin_mode",
                 body={"symbol": "SOLUSDT", "marginCoin": "USDT", "marginMode": "ISOLATION"}, signed=True, method="POST")
    L.append("۵) حاشیه ایزوله: %s %s" % (st, j(d, 200)))
    st, d = call("/api/v1/futures/account/change_leverage",
                 body={"symbol": "SOLUSDT", "marginCoin": "USDT", "leverage": 3}, signed=True, method="POST")
    L.append("۶) اهرم ۳: %s %s" % (st, j(d, 200)))
    if avail is not None and avail < 50:
        st, d = call("/api/v1/futures/trade/place_order",
                     body={"symbol": "SOLUSDT", "qty": "100", "side": "BUY", "tradeSide": "OPEN",
                           "orderType": "MARKET", "clientId": "gp1test" + str(int(time.time()))},
                     signed=True, method="POST")
        L.append("۷) سفارش بزرگ آزمایشی (باید به‌خاطر موجودی رد شود): %s %s" % (st, j(d, 300)))
    else:
        L.append("۷) سفارش آزمایشی انجام نشد (موجودی خوانده نشد یا بیش از ۵۰ دلار است).")
    say("\n".join(L))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        say("⚠️ آزمایش بیتیونیکس خطا داد: %s %s" % (type(e).__name__, str(e)[:150]))
