import json, time, urllib.request
from datetime import datetime, timezone

OUT = "docs/prices.json"
UA = {"User-Agent": "Mozilla/5.0"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def usdt_irt():
    d = get("https://api.nobitex.ir/market/stats?srcCurrency=usdt&dstCurrency=rls")
    st = d["stats"]
    v = st.get("usdt-rls") or next(iter(st.values()))
    return float(v["latest"]) / 10, "نوبیتکس"


def ounce_usd():
    try:
        d = get("https://xaus.com/api/v1/spot")
        return float(d["spot_usd_oz"]), "xaus"
    except Exception:
        d = get("https://fapi.bitunix.com/api/v1/futures/market/tickers?symbols=XAUTUSDT")
        return float(d["data"][0]["lastPrice"]), "XAUT"


def main():
    try:
        old = json.load(open(OUT))
    except Exception:
        old = {}
    new = dict(old)
    for key, fn, field in (("usdt", usdt_irt, "irt"), ("ounce", ounce_usd, "usd")):
        try:
            v, src = fn()
            new[key] = {field: v, "src": src}
            new["t_" + key] = datetime.now(timezone.utc).isoformat()
        except Exception as e:
            print("failed", key, type(e).__name__, str(e)[:100])
    new["t"] = min(new.get("t_usdt", ""), new.get("t_ounce", "")) or datetime.now(timezone.utc).isoformat()
    json.dump(new, open(OUT, "w"), ensure_ascii=False)
    print(json.dumps(new, ensure_ascii=False))


if __name__ == "__main__":
    main()
