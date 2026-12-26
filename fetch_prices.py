import json, urllib.request
from datetime import datetime, timezone

OUT = "docs/prices.json"
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def num(x):
    return float(str(x).replace(",", "").strip())


def wallex():
    d = get("https://api.wallex.ir/v1/markets")
    return num(d["result"]["symbols"]["USDTTMN"]["stats"]["lastPrice"]), "والکس"


def nobitex():
    d = get("https://api.nobitex.ir/market/stats?srcCurrency=usdt&dstCurrency=rls")
    return num(list(d["stats"].values())[0]["latest"]) / 10, "نوبیتکس"


def tgju(key):
    def f():
        d = get("https://call4.tgju.org/ajax.json")["current"]
        return num(d[key]["p"]) / 10, "tgju"
    return f


def ounce():
    try:
        d = get("https://xaus.com/api/v1/spot")
        return float(d["spot_usd_oz"]), "xaus"
    except Exception:
        d = get("https://fapi.bitunix.com/api/v1/futures/market/tickers?symbols=XAUTUSDT")
        return float(d["data"][0]["lastPrice"]), "XAUT"


def first(fns):
    last = None
    for fn in fns:
        try:
            return fn()
        except Exception as e:
            last = e
            print("src failed", getattr(fn, "__name__", "f"), type(e).__name__, str(e)[:80])
    raise last


def main():
    try:
        old = json.load(open(OUT))
    except Exception:
        old = {}
    new = dict(old)
    jobs = (
        ("usdt", [wallex, nobitex], "irt"),
        ("ounce", [ounce], "usd"),
        ("dollar", [tgju("price_dollar_rl")], "irt"),
        ("g18", [tgju("geram18")], "irt"),
        ("coin", [tgju("sekee")], "irt"),
    )
    for key, fns, field in jobs:
        try:
            v, src = first(fns)
            new[key] = {field: v, "src": src}
            new["t_" + key] = datetime.now(timezone.utc).isoformat()
        except Exception as e:
            print("failed", key)
    ts = [new[k] for k in ("t_usdt", "t_ounce") if k in new]
    new["t"] = min(ts) if ts else datetime.now(timezone.utc).isoformat()
    json.dump(new, open(OUT, "w"), ensure_ascii=False)
    print(json.dumps(new, ensure_ascii=False))


if __name__ == "__main__":
    main()
