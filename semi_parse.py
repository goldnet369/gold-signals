import re

TR = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫٬", "0123456789.,")
N = r"(\d+(?:\.\d+)?)"
SKIP = {"BUY", "SELL", "LONG", "SHORT", "ENTRY", "STOP", "LOSS", "TARGET", "LIMIT", "NOW", "AT", "TP", "SL",
        "CLOSE", "LIST", "CANCEL", "MARKET", "CMP", "THE", "AND", "FOR", "USD"}
GOLD = {"XAUUSD", "XAU", "GOLD"}


def norm(t):
    t = t.translate(TR)
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    return t.upper().replace("\u200c", "")


def parse_signal(text, bases):
    """returns dict(d, coin, lo, hi, kind, sl, tps) or an error string"""
    u = norm(text)
    coin = None
    for m in re.finditer(r"[#$]?\b([A-Z]{2,10})\s*[/-]?\s*USDT", u):
        if m.group(1) in bases:
            coin = m.group(1)
            break
    if not coin:
        for w in re.findall(r"[A-Z]{2,10}", u):
            if w in bases and w not in SKIP:
                coin = w
                break
    if not coin:
        if any(w in GOLD for w in re.findall(r"[A-Z]{2,10}", u)):
            return "gold"
        return "ارز پیدا نشد (باید در Bitunix باشد)."
    m = re.search(r"\b(BUY|LONG|SELL|SHORT)\b", u)
    if m:
        d = 1 if m.group(1) in ("BUY", "LONG") else -1
    elif "لانگ" in text or "خرید" in text:
        d = 1
    elif "شورت" in text or "فروش" in text:
        d = -1
    else:
        return "جهت (BUY/SELL یا LONG/SHORT) پیدا نشد."
    s = re.search(r"(?:\bSL\b|STOP\s*LOSS|STOPLOSS|(?<!BUY )(?<!SELL )\bSTOP\b)[^0-9]{0,12}" + N, u)
    if not s:
        return "حد ضرر (SL) پیدا نشد."
    tps = [float(x) for x in re.findall(r"(?:\bTP|\bTARGET|\bT(?=\d))\s*(?:\d{1,2}(?![\d.]))?[^0-9]{0,8}" + N, u)]
    lo = hi = None
    e = re.search(r"(?:ENTRY|ENTER|ENTRIES|\bAT\b|@)[^0-9]{0,15}" + N + r"(?:\s*[-~–/]\s*" + N + ")?", u)
    if not e:
        e = re.search(r"\b(?:BUY|SELL|LONG|SHORT)\b\s*(?:LIMIT|STOP)?\s*(?:" + coin + r"(?:\s*[/-]?\s*USDT)?)?\s*[@:]?\s*" + N
                      + r"(?:\s*[-~–/]\s*" + N + ")?", u)
    if e and not re.search(r"\b(NOW|MARKET|CMP)\b", u):
        a = float(e.group(1))
        b = float(e.group(2)) if e.group(2) else a
        lo, hi = min(a, b), max(a, b)
    kind = "STOP" if re.search(r"\b(?:BUY|SELL)\s*STOP\b", u) else "LIMIT"
    seen = []
    for t in sorted(set(tps), reverse=(d == -1)):
        seen.append(t)
    return dict(d=d, coin=coin, lo=lo, hi=hi, kind=kind, sl=float(s.group(1)), tps=seen[:10])


def parse_compact(text, bases):
    """short form: COIN buy ENTRY SL TP1 TP2 ... ; '+500' = previous TP plus 500; 'm' = market entry"""
    u = norm(text)
    d = 1 if ("لانگ" in text or "خرید" in text) else (-1 if ("شورت" in text or "فروش" in text) else None)
    coin = None
    nums = []
    for t in u.replace("\n", " ").split():
        c = t.replace("USDT", "").replace("/", "").replace("#", "").replace("$", "")
        if coin is None and c in bases:
            coin = c
        elif t in ("BUY", "LONG", "B", "L"):
            d = 1
        elif t in ("SELL", "SHORT", "S", "SH"):
            d = -1
        elif t in ("M", "NOW", "MARKET", "CMP"):
            nums.append(("M", False))
        elif re.fullmatch(r"\+\d+(?:\.\d+)?", t):
            nums.append((float(t[1:]), True))
        elif re.fullmatch(r"\d+(?:\.\d+)?", t):
            nums.append((float(t), False))
    if not coin:
        return "gold" if any(w in GOLD for w in u.split()) else "ارز پیدا نشد (باید در Bitunix باشد)."
    if d is None:
        return "جهت (buy/sell) پیدا نشد."
    if len(nums) < 2 or nums[1][0] == "M" or nums[1][1]:
        return "فرمت کوتاه: ارز جهت ورود حدضرر TPها. مثال: btc buy 95000 94000 96000 +500 +500"
    entry = None if nums[0][0] == "M" else nums[0][0]
    if nums[0][1]:
        return "ورود نمی‌تواند با + شروع شود (برای بازار m بنویس)."
    prev, tps = entry, []
    for v, rel in nums[2:]:
        if v == "M":
            continue
        if rel:
            if prev is None:
                return "برای TP نسبی (+) اول یک TP کامل یا قیمت ورود لازم است."
            v = prev + v * d
        tps.append(v)
        prev = v
    tps = sorted(set(tps), reverse=(d == -1))[:10]
    return dict(d=d, coin=coin, lo=entry, hi=entry, kind="LIMIT", sl=nums[1][0], tps=tps)
