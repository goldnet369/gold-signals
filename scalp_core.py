import os, json, time, hmac, hashlib, random, string, urllib.request, urllib.parse
from decimal import Decimal

BASE = "https://fapi.bitunix.com"
KEY = os.environ.get("SC_KEY", "")
SEC = os.environ.get("SC_SECRET", "")
TOK = os.environ.get("SC_BALE_TOKEN", "")
OWNER = os.environ.get("SC_CHAT_ID", "")


def call(path, params=None, body=None, signed=False, method="GET"):
    params = {k: str(v) for k, v in (params or {}).items()}
    b = json.dumps(body, separators=(",", ":")) if body is not None else ""
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    h = {"Content-Type": "application/json", "language": "en-US", "User-Agent": "Mozilla/5.0"}
    if signed:
        nonce = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(32))
        ts = str(int(time.time() * 1000))
        qp = "".join(k + params[k] for k in sorted(params))
        d = hashlib.sha256((nonce + ts + KEY + qp + b).encode()).hexdigest()
        h.update({"api-key": KEY, "nonce": nonce, "timestamp": ts, "sign": hashlib.sha256((d + SEC).encode()).hexdigest()})
    req = urllib.request.Request(url, data=b.encode() if method == "POST" else None, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": type(e).__name__}


def ok(st, d):
    return st == 200 and isinstance(d, dict) and d.get("code") == 0


def bale(method, payload):
    req = urllib.request.Request("https://tapi.bale.ai/bot%s/%s" % (TOK, method),
                                 data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print("bale failed", method, str(e)[:80])
        return {}


def say(chat, text, kb=None):
    p = {"chat_id": chat, "text": text[:3900]}
    if kb:
        p["reply_markup"] = {"keyboard": kb, "resize_keyboard": True}
    bale("sendMessage", p)


def specs():
    st, d = call("/api/v1/futures/market/trading_pairs")
    out = {}
    try:
        for x in d["data"]:
            out[x["symbol"]] = (Decimal(str(x["minTradeVolume"])), int(x["basePrecision"]), int(x["quotePrecision"]))
    except Exception:
        pass
    return out


def prices(syms):
    st, d = call("/api/v1/futures/market/tickers", {"symbols": ",".join(syms)})
    out = {}
    try:
        for x in d["data"]:
            out[x["symbol"]] = float(x["lastPrice"])
    except Exception:
        pass
    if len(out) < len(syms) // 2:          # fallback: one by one
        for s in syms:
            st, d = call("/api/v1/futures/market/tickers", {"symbols": s})
            try:
                out[s] = float(d["data"][0]["lastPrice"])
            except Exception:
                pass
    return out


def positions():
    st, r = call("/api/v1/futures/position/get_pending_positions", signed=True)
    return (r.get("data") or []) if ok(st, r) else None


def balance():
    st, d = call("/api/v1/futures/account", {"marginCoin": "USDT"}, signed=True)
    try:
        return float(d["data"]["available"]), ""
    except Exception:
        return None, "%s %s" % (st, str(d)[:150])


def post(path, body):
    return call(path, body=body, signed=True, method="POST")


def close_pos(p, qty):
    return post("/api/v1/futures/trade/place_order", {
        "symbol": p["symbol"], "qty": str(qty), "side": "SELL" if p.get("side") == "BUY" else "BUY",
        "tradeSide": "CLOSE", "orderType": "MARKET", "positionId": str(p.get("positionId")),
        "clientId": "sc%s%d" % (p["symbol"], int(time.time()))})
