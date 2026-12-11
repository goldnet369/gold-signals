import math


def ema(v, n):
    out = [None] * len(v)
    if len(v) < n:
        return out
    e = sum(v[:n]) / n
    out[n - 1] = e
    k = 2 / (n + 1)
    for i in range(n, len(v)):
        e = v[i] * k + e * (1 - k)
        out[i] = e
    return out


def atr_list(rows, n=14):
    out = [None] * len(rows)
    tr = [rows[0]["h"] - rows[0]["l"]]
    for i in range(1, len(rows)):
        p = rows[i - 1]["c"]
        x = rows[i]
        tr.append(max(x["h"] - x["l"], abs(x["h"] - p), abs(x["l"] - p)))
    if len(rows) <= n:
        return out
    a = sum(tr[1:n + 1]) / n
    out[n] = a
    for i in range(n + 1, len(rows)):
        a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


def rsi_list(c, p):
    out = [None] * len(c)
    if len(c) <= p:
        return out
    g = l = 0.0
    for i in range(1, p + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    g, l = g / p, l / p
    out[p] = 100 - 100 / (1 + g / l) if l else 100
    for i in range(p + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (p - 1) + max(d, 0)) / p
        l = (l * (p - 1) + max(-d, 0)) / p
        out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


def flips(st):
    out = []
    for i in range(1, len(st)):
        if st[i] and st[i] != st[i - 1]:
            out.append((i, st[i]))
    return out


def ok_trend(cx, i, d, filt):
    if not filt:
        return True
    e = cx["e200"][i]
    return e is not None and ((d == 1 and cx["c"][i] > e) or (d == -1 and cx["c"][i] < e))


def f_don(N, filt):
    def f(cx):
        h, l, c = cx["h"], cx["l"], cx["c"]
        out = []
        for i in range(N + 1, len(c)):
            if c[i] > max(h[i - N:i]) and ok_trend(cx, i, 1, filt):
                out.append((i, 1))
            elif c[i] < min(l[i - N:i]) and ok_trend(cx, i, -1, filt):
                out.append((i, -1))
        return out
    return f


def f_tsmom(L):
    def f(cx):
        c = cx["c"]
        st = [0] * len(c)
        for i in range(L, len(c)):
            st[i] = 1 if c[i] > c[i - L] else -1
        return flips(st)
    return f


def f_emax(a, b):
    def f(cx):
        c = cx["c"]
        ea, eb = ema(c, a), ema(c, b)
        st = [0] * len(c)
        for i in range(len(c)):
            if ea[i] is not None and eb[i] is not None:
                st[i] = 1 if ea[i] > eb[i] else -1
        return flips(st)
    return f


def f_super(p, m):
    def f(cx):
        rows, at = cx["rows"], atr_list(cx["rows"], p)
        st = [0] * len(rows)
        fu = fl = None
        tr = 1
        for i in range(len(rows)):
            if at[i] is None:
                continue
            x = rows[i]
            hl2 = (x["h"] + x["l"]) / 2
            bu, bl = hl2 + m * at[i], hl2 - m * at[i]
            pc = rows[i - 1]["c"]
            fu = bu if fu is None or bu < fu or pc > fu else fu
            fl = bl if fl is None or bl > fl or pc < fl else fl
            if tr == 1 and x["c"] < fl:
                tr = -1
            elif tr == -1 and x["c"] > fu:
                tr = 1
            st[i] = tr
        return flips(st)
    return f


def f_kc(N, k):
    def f(cx):
        c, at = cx["c"], cx["atr"]
        e = ema(c, N)
        out = []
        for i in range(N + 1, len(c)):
            if at[i] is None or e[i - 1] is None or at[i - 1] is None:
                continue
            if c[i] > e[i] + k * at[i] and c[i - 1] <= e[i - 1] + k * at[i - 1]:
                out.append((i, 1))
            elif c[i] < e[i] - k * at[i] and c[i - 1] >= e[i - 1] - k * at[i - 1]:
                out.append((i, -1))
        return out
    return f


def bands(c, N, k):
    m, s = [None] * len(c), [None] * len(c)
    for i in range(N - 1, len(c)):
        w = c[i - N + 1:i + 1]
        mu = sum(w) / N
        m[i] = mu
        s[i] = math.sqrt(sum((x - mu) ** 2 for x in w) / N) * k
    return m, s


def f_bbbreak(N, k, filt):
    def f(cx):
        c = cx["c"]
        m, s = bands(c, N, k)
        out = []
        for i in range(N + 1, len(c)):
            if c[i] > m[i] + s[i] and c[i - 1] <= m[i - 1] + s[i - 1] and ok_trend(cx, i, 1, filt):
                out.append((i, 1))
            elif c[i] < m[i] - s[i] and c[i - 1] >= m[i - 1] - s[i - 1] and ok_trend(cx, i, -1, filt):
                out.append((i, -1))
        return out
    return f


def f_bbrev(N, k, filt):
    def f(cx):
        c = cx["c"]
        m, s = bands(c, N, k)
        out = []
        for i in range(N + 1, len(c)):
            if c[i] < m[i] - s[i] and ok_trend(cx, i, 1, filt):
                out.append((i, 1))
            elif c[i] > m[i] + s[i] and ok_trend(cx, i, -1, filt):
                out.append((i, -1))
        return out
    return f


def f_rsirev(p, lo, filt):
    def f(cx):
        r = rsi_list(cx["c"], p)
        out = []
        for i in range(p + 2, len(r)):
            if r[i] is None:
                continue
            if r[i] < lo and ok_trend(cx, i, 1, filt):
                out.append((i, 1))
            elif r[i] > 100 - lo and ok_trend(cx, i, -1, filt):
                out.append((i, -1))
        return out
    return f


def f_rsimom(lv):
    def f(cx):
        r = rsi_list(cx["c"], 14)
        out = []
        for i in range(16, len(r)):
            if r[i] is None or r[i - 1] is None:
                continue
            if r[i] > lv and r[i - 1] <= lv:
                out.append((i, 1))
            elif r[i] < 100 - lv and r[i - 1] >= 100 - lv:
                out.append((i, -1))
        return out
    return f


def f_pullback(N):
    def f(cx):
        c, l, h = cx["c"], cx["l"], cx["h"]
        e = ema(c, N)
        out = []
        for i in range(N + 1, len(c)):
            e2 = cx["e200"][i]
            if e[i] is None or e2 is None:
                continue
            if c[i] > e2 and l[i] <= e[i] < c[i] and c[i] > cx["o"][i]:
                out.append((i, 1))
            elif c[i] < e2 and h[i] >= e[i] > c[i] and c[i] < cx["o"][i]:
                out.append((i, -1))
        return out
    return f


def f_inside(filt):
    def f(cx):
        h, l, c = cx["h"], cx["l"], cx["c"]
        out = []
        for i in range(3, len(c)):
            if h[i - 1] <= h[i - 2] and l[i - 1] >= l[i - 2]:
                if c[i] > h[i - 1] and ok_trend(cx, i, 1, filt):
                    out.append((i, 1))
                elif c[i] < l[i - 1] and ok_trend(cx, i, -1, filt):
                    out.append((i, -1))
        return out
    return f


def f_engulf(filt):
    def f(cx):
        o, c = cx["o"], cx["c"]
        out = []
        for i in range(2, len(c)):
            if c[i - 1] < o[i - 1] and c[i] > o[i] and c[i] > o[i - 1] and o[i] < c[i - 1] and ok_trend(cx, i, 1, filt):
                out.append((i, 1))
            elif c[i - 1] > o[i - 1] and c[i] < o[i] and c[i] < o[i - 1] and o[i] > c[i - 1] and ok_trend(cx, i, -1, filt):
                out.append((i, -1))
        return out
    return f


def f_psar(af0, afm):
    def f(cx):
        h, l = cx["h"], cx["l"]
        st = [0] * len(h)
        up, sar, ep, af = True, l[0], h[0], af0
        for i in range(1, len(h)):
            sar = sar + af * (ep - sar)
            if up:
                sar = min(sar, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
                if l[i] < sar:
                    up, sar, ep, af = False, ep, l[i], af0
                elif h[i] > ep:
                    ep, af = h[i], min(af + af0, afm)
            else:
                sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
                if h[i] > sar:
                    up, sar, ep, af = True, ep, h[i], af0
                elif l[i] < ep:
                    ep, af = l[i], min(af + af0, afm)
            st[i] = 1 if up else -1
        return flips(st)
    return f


def f_aroon(N):
    def f(cx):
        h, l = cx["h"], cx["l"]
        st = [0] * len(h)
        for i in range(N, len(h)):
            wh, wl = h[i - N:i + 1], l[i - N:i + 1]
            au = 100 * (N - wh[::-1].index(max(wh))) / N
            ad = 100 * (N - wl[::-1].index(min(wl))) / N
            st[i] = 1 if au > ad and au > 70 else (-1 if ad > au and ad > 70 else st[i - 1])
        return flips(st)
    return f


def f_ha(K):
    def f(cx):
        o, h, l, c = cx["o"], cx["h"], cx["l"], cx["c"]
        hc = [(o[0] + h[0] + l[0] + c[0]) / 4]
        ho = [(o[0] + c[0]) / 2]
        for i in range(1, len(c)):
            hc.append((o[i] + h[i] + l[i] + c[i]) / 4)
            ho.append((ho[-1] + hc[-2]) / 2)
        st = [0] * len(c)
        for i in range(K, len(c)):
            ups = all(hc[j] > ho[j] for j in range(i - K + 1, i + 1))
            dns = all(hc[j] < ho[j] for j in range(i - K + 1, i + 1))
            st[i] = 1 if ups else (-1 if dns else st[i - 1])
        return flips(st)
    return f


def registry():
    R = []
    for N in (10, 20, 30, 40, 55, 80, 100):
        for fl in (0, 1):
            R.append(("دانچیان %d%s" % (N, " + EMA200" if fl else ""), f_don(N, fl)))
    for L in (10, 20, 40, 60, 90, 120):
        R.append(("مومنتوم %d کندل" % L, f_tsmom(L)))
    for a, b in ((5, 20), (8, 21), (10, 30), (12, 26), (20, 50), (21, 55), (50, 100), (50, 200)):
        R.append(("تقاطع EMA %d/%d" % (a, b), f_emax(a, b)))
    for p in (7, 10, 14, 20):
        for m in (2, 3, 4):
            R.append(("سوپرترند %d/%d" % (p, m), f_super(p, m)))
    for N in (20, 50):
        for k in (1.5, 2, 3):
            R.append(("شکست کلتنر %d/%.1f" % (N, k), f_kc(N, k)))
    for N, k in ((20, 2), (20, 2.5), (50, 2)):
        for fl in (0, 1):
            R.append(("شکست بولینگر %d/%.1f%s" % (N, k, " + EMA200" if fl else ""), f_bbbreak(N, k, fl)))
    for k in (2, 2.5, 3):
        for fl in (0, 1):
            R.append(("برگشت بولینگر 20/%.1f%s" % (k, " + EMA200" if fl else ""), f_bbrev(20, k, fl)))
    for p in (2, 5, 14):
        for lo in (10, 20, 30):
            for fl in (0, 1):
                R.append(("برگشت RSI%d زیر %d%s" % (p, lo, " + EMA200" if fl else ""), f_rsirev(p, lo, fl)))
    for lv in (55, 60, 70):
        R.append(("مومنتوم RSI14 بالای %d" % lv, f_rsimom(lv)))
    for N in (10, 21, 50):
        R.append(("پولبک به EMA%d در روند" % N, f_pullback(N)))
    for fl in (0, 1):
        R.append(("شکست اینساید‌بار%s" % (" + EMA200" if fl else ""), f_inside(fl)))
        R.append(("انگلفینگ%s" % (" + EMA200" if fl else ""), f_engulf(fl)))
    R.append(("پارابولیک SAR", f_psar(0.02, 0.2)))
    R.append(("پارابولیک SAR کند", f_psar(0.01, 0.1)))
    for N in (25, 50):
        R.append(("آرون %d" % N, f_aroon(N)))
    for K in (2, 3):
        R.append(("هیکن‌آشی %d کندل" % K, f_ha(K)))
    return R
