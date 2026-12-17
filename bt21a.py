import math
import crypto_signals as cs
import backtest7 as b7
import backtest16 as b16
import backtest18 as b18
from concurrent.futures import ThreadPoolExecutor

MODES = {"t3": ("fix3", 48), "tp2": ("tp2", 48), "tr": ("trail", 72)}
MODE_FA = {"t3": "۳ هدف ۱/۲/۳", "tp2": "یک هدف ۲ برابر", "tr": "حد ضرر متحرک"}
STRAT_FA = {
    "ema200": "روند EMA200", "ema2050": "EMA20 بالای 50", "ema50200": "EMA50 بالای 200",
    "macd": "مکدی", "rsi50": "RSI14 بالای ۵۰", "mom24": "مومنتوم ۲۴ساعته",
    "mom72": "مومنتوم ۷۲ساعته", "contra24": "برگشت از حرکت ۲۴ساعته",
    "brk24": "شکست سقف/کف ۲۴ساعته", "pdb": "شکست سقف/کف دیروز",
    "rsipb": "پولبک RSI در روند", "rsi5": "RSI۵ حدی در روند (گلد پلاس)",
    "bbtrend": "بولینگر برگشتی در روند", "bbany": "بولینگر برگشتی ساده",
    "vote4": "رأی ۴ از ۵ اندیکاتور", "vote3": "رأی ۳ از ۵ اندیکاتور", "agree3": "EMA200+مکدی+RSI هم‌نظر",
}


def ema(v, n):
    k = 2.0 / (n + 1)
    out, e = [], None
    for x in v:
        e = x if e is None else e + k * (x - e)
        out.append(e)
    return out


def rsi(c, n):
    out = [None] * len(c)
    if len(c) <= n:
        return out
    g = sum(max(c[i] - c[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(c[i - 1] - c[i], 0) for i in range(1, n + 1)) / n
    for i in range(n, len(c)):
        if i > n:
            d = c[i] - c[i - 1]
            g = (g * (n - 1) + max(d, 0)) / n
            l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def feats(rows):
    n = len(rows)
    c = [r["c"] for r in rows]
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    m = [a - b for a, b in zip(ema(c, 12), ema(c, 26))]
    mh = [a - b for a, b in zip(m, ema(m, 9))]
    r14, r5 = rsi(c, 14), rsi(c, 5)
    tr = [rows[0]["h"] - rows[0]["l"]] + [
        max(rows[i]["h"] - rows[i]["l"], abs(rows[i]["h"] - c[i - 1]), abs(rows[i]["l"] - c[i - 1])) for i in range(1, n)]
    A = [None] * n
    s = 0.0
    for i in range(n):
        s += tr[i]
        if i >= 56:
            s -= tr[i - 56]
        if i >= 55:
            A[i] = 2.0 * s / 56
    F = {"c": c, "e20": e20, "e50": e50, "e200": e200, "mh": mh, "r14": r14, "r5": r5, "A": A,
         "mom24": [None] * n, "mom72": [None] * n, "hh": [None] * n, "ll": [None] * n,
         "bl": [None] * n, "bu": [None] * n, "pdh": [None] * n, "pdl": [None] * n}
    day_hi, day_lo, prev_hi, prev_lo, cur_day = None, None, None, None, None
    for i in range(n):
        d = int(rows[i]["t"].timestamp()) // 86400
        if d != cur_day:
            prev_hi, prev_lo = day_hi, day_lo
            cur_day, day_hi, day_lo = d, rows[i]["h"], rows[i]["l"]
        else:
            day_hi, day_lo = max(day_hi, rows[i]["h"]), min(day_lo, rows[i]["l"])
        F["pdh"][i], F["pdl"][i] = prev_hi, prev_lo
        if i >= 24:
            F["mom24"][i] = c[i] / c[i - 24] - 1
            F["hh"][i] = max(rows[k]["h"] for k in range(i - 24, i))
            F["ll"][i] = min(rows[k]["l"] for k in range(i - 24, i))
        if i >= 72:
            F["mom72"][i] = c[i] / c[i - 72] - 1
        if i >= 20:
            w = c[i - 19:i + 1]
            mu = sum(w) / 20
            sd = math.sqrt(sum((x - mu) ** 2 for x in w) / 20)
            F["bl"][i], F["bu"][i] = mu - 2 * sd, mu + 2 * sd
    return F


def sgn(x):
    return 1 if x > 0 else -1


def votes(F, i):
    return [sgn(F["c"][i] - F["e200"][i]), sgn(F["e20"][i] - F["e50"][i]), sgn(F["mh"][i]),
            sgn(F["r14"][i] - 50), sgn(F["mom24"][i])]


def sig(name, F, i):
    c = F["c"][i]
    if i < 210 or F["A"][i] is None or F["mom72"][i] is None or F["pdh"][i] is None or F["bl"][i] is None:
        return 0
    if name == "ema200":
        return sgn(c - F["e200"][i])
    if name == "ema2050":
        return sgn(F["e20"][i] - F["e50"][i])
    if name == "ema50200":
        return sgn(F["e50"][i] - F["e200"][i])
    if name == "macd":
        return sgn(F["mh"][i])
    if name == "rsi50":
        return sgn(F["r14"][i] - 50)
    if name == "mom24":
        return sgn(F["mom24"][i])
    if name == "mom72":
        return sgn(F["mom72"][i])
    if name == "contra24":
        return -sgn(F["mom24"][i])
    if name == "brk24":
        return 1 if c > F["hh"][i] else (-1 if c < F["ll"][i] else 0)
    if name == "pdb":
        return 1 if c > F["pdh"][i] else (-1 if c < F["pdl"][i] else 0)
    if name == "rsipb":
        if c > F["e200"][i] and F["r14"][i] < 40:
            return 1
        if c < F["e200"][i] and F["r14"][i] > 60:
            return -1
        return 0
    if name == "rsi5":
        if c > F["e200"][i] and F["r5"][i] < 20:
            return 1
        if c < F["e200"][i] and F["r5"][i] > 80:
            return -1
        return 0
    if name == "bbtrend":
        if c < F["bl"][i] and c > F["e200"][i]:
            return 1
        if c > F["bu"][i] and c < F["e200"][i]:
            return -1
        return 0
    if name == "bbany":
        return 1 if c < F["bl"][i] else (-1 if c > F["bu"][i] else 0)
    v = votes(F, i)
    s = sum(v)
    if name == "vote4":
        return 1 if s >= 3 else (-1 if s <= -3 else 0)
    if name == "vote3":
        return 1 if s >= 1 else -1
    if name == "agree3":
        a = (v[0], v[2], v[3])
        return a[0] if a[0] == a[1] == a[2] else 0
    return 0
