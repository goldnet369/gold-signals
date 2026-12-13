import os, json, time, hmac, hashlib, urllib.request, urllib.parse, urllib.error

BASE = "https://api.toobit.com"
KEY = os.environ.get("TOOBIT_API_KEY", "")
SEC = os.environ.get("TOOBIT_API_SECRET", "")
TOK = os.environ.get("GP1_BALE_TOKEN", "")
CHAT = os.environ.get("GP1_CHAT_ID", "")
WANT = ["BTC", "ETH", "SOL", "XAUT"]


def report(text):
    print(text)
    if not TOK or not CHAT:
        return
    try:
        req = urllib.request.Request("https://tapi.bale.ai/bot%s/sendMessage" % TOK,
                                     data=json.dumps({"chat_id": CHAT, "text": text[:3900]}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        print("report failed", str(e)[:80])


def call(path, params=None, signed=False, method="GET"):
    p = dict(params or {})
    headers = {"User-Agent": "Mozilla/5.0"}
    if signed:
        p["timestamp"] = int(time.time() * 1000)
        q = urllib.parse.urlencode(p)
        sig = hmac.new(SEC.encode(), q.encode(), hashlib.sha256).hexdigest()
        q += "&signature=" + sig
        headers["X-BB-APIKEY"] = KEY
    else:
        q = urllib.parse.urlencode(p)
    url = BASE + path + ("?" + q if q else "")
    req = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]
        return e.code, body
    except Exception as e:
        return 0, str(e)[:200]


def short(x, n=400):
    s = json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x
    return s[:n]


def main():
    L = ["🔌 آزمایش اتصال به توبیت (بدون هیچ خرید و فروش)"]
    if not KEY or not SEC:
        report("⚠️ رازهای TOOBIT_API_KEY یا TOOBIT_API_SECRET پیدا نشد.")
        return
    st, d = call("/api/v1/time")
    L.append("۱) ساعت سرور: %s" % ("✅ ok" if st == 200 else "❌ کد %s: %s" % (st, short(d, 150))))
    if st != 200:
        L.append("احتمالاً توبیت اتصال از سرورهای گیت‌هاب را قبول نمی‌کند.")
        report("\n".join(L))
        return
    st, d = call("/api/v1/account/checkApiKey", signed=True)
    L.append("۲) بررسی کلید: %s" % ("✅" if st == 200 else "❌ کد %s" % st))
    L.append("   " + short(d, 300))
    st, d = call("/api/v1/futures/balance", signed=True)
    L.append("۳) موجودی فیوچرز: %s" % ("✅" if st == 200 else "❌ کد %s" % st))
    L.append("   " + short(d, 300))
    st, d = call("/api/v1/futures/positions", {"side": "LONG"}, signed=True)
    L.append("۴) پوزیشن‌های باز: %s %s" % ("✅" if st == 200 else "❌ کد %s" % st, short(d, 150)))
    st, d = call("/api/v1/exchangeInfo")
    if st == 200 and isinstance(d, dict):
        cons = d.get("contracts") or []
        L.append("۵) قراردادهای فیوچرز: %d مورد" % len(cons))
        for c in cons:
            sym = str(c.get("symbol", ""))
            if any(sym.upper().startswith(w) for w in WANT):
                f = c.get("filters", [])
                L.append("   %s | %s" % (sym, short({"filters": f, "ct": c.get("contractMultiplier"), "mq": c.get("minTradeQuantity"), "lev": c.get("maxLeverage")}, 250)))
    else:
        L.append("۵) اطلاعات قراردادها: ❌ %s" % short(d, 150))
    report("\n".join(L))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        report("⚠️ آزمایش توبیت خطا داد: %s %s" % (type(e).__name__, str(e)[:120]))
