import math
import crypto_signals as cs
import backtest7 as b7
import backtest16 as b16
import backtest18 as b18
from concurrent.futures import ThreadPoolExecutor
from bt21a import *

def prep(rows, gold):
    F = feats(rows)
    n = len(rows)
    ts = [int(r["t"].timestamp()) for r in rows]
    hour = [(t // 3600) % 24 for t in ts]
    wd = [(t // 86400 + 3) % 7 for t in ts]
    ok = [False] * n
    for i in range(210, n - 1):
        if F["A"][i] is None:
            continue
        if ts[i + 1] - ts[i] > 7200:
            continue
        if gold:
            w = wd[i + 1]
            if w >= 5 or (w == 4 and hour[i + 1] > 12):
                continue
        ok[i] = True
    return {"rows": rows, "F": F, "ts": ts, "hour": hour, "ok": ok, "cache": {}}


def trade(P, i, d, mode, fee):
    key = (i, d, mode)
    cc = P["cache"]
    if key in cc:
        return cc[key]
    m, h = MODES[mode]
    b7.HOLD = h
    r = b7.sim(P["rows"], i, d, P["F"]["A"][i], m, fee)
    cc[key] = None if r is None else r[0]
    return cc[key]


def stats(res):
    if not res:
        return None
    rs = [x[1] for x in sorted(res)]
    n = len(rs)
    pos = sum(x for x in rs if x > 0)
    neg = -sum(x for x in rs if x < 0)
    th = [sum(rs[k * n // 3:(k + 1) * n // 3]) for k in range(3)]
    c60 = int(n * 0.6)
    return {"n": n, "mean": sum(rs) / n, "pf": pos / neg if neg > 0 else 99.0, "th": th,
            "tr": sum(rs[:c60]) / max(1, c60), "te": sum(rs[c60:]) / max(1, n - c60),
            "win": sum(1 for x in rs if x > 0) / n}


def scan(assets, fee, names):
    out = {}
    for name in names:
        for mode in MODES:
            for h in range(24):
                res = []
                for P in assets.values():
                    ts, F = P["ts"], P["F"]
                    for i in range(210, len(ts) - 1):
                        if not P["ok"][i] or P["hour"][i + 1] != h:
                            continue
                        d = sig(name, F, i)
                        if d == 0:
                            continue
                        r = trade(P, i, d, mode, fee)
                        if r is not None:
                            res.append((ts[i], r))
                st = stats(res)
                if st:
                    out[(name, mode, h)] = st
    return out


def passes(out, k, min_n, days):
    s = out[k]
    if s["n"] < min_n or s["mean"] <= 0 or s["pf"] < 1.15 or min(s["th"]) <= 0 or s["tr"] <= 0 or s["te"] <= 0:
        return False
    for dh in (-1, 1):
        nb = out.get((k[0], k[1], (k[2] + dh) % 24))
        if not nb or nb["mean"] <= 0:
            return False
    return True


def tehran(h):
    m = h * 60 + 210
    return "%02d:%02d" % ((m // 60) % 24, m % 60)


def line(k, s, days):
    return "%s | %s | ساعت %02d UTC (تهران %s)\n   %d معامله (%.2f در روز) | برد %d٪ | میانگین %+.2f | ضریب سود %.2f\n   سه بخش: %+.1f / %+.1f / %+.1f | ۶۰٪ اول %+.2f | ۴۰٪ آخر %+.2f" % (
        STRAT_FA[k[0]], MODE_FA[k[1]], k[2], tehran(k[2]), s["n"], s["n"] / days, s["win"] * 100,
        s["mean"], s["pf"], s["th"][0], s["th"][1], s["th"][2], s["tr"], s["te"])


def report(title, out, min_n, days, top=4):
    ks = [k for k in out if passes(out, k, min_n, days)]
    ks.sort(key=lambda k: -out[k]["te"])
    allm = sorted(s["mean"] for s in out.values())
    head = "%s\n%d ترکیب (روش×هدف×ساعت) آزمایش شد؛ %d تا همه‌ی شرط‌ها را گذراند (سه بخش مثبت، ضریب ≥۱٫۱۵، ۶۰/۴۰ مثبت، ساعت‌های کناری هم مثبت). میانه‌ی همه: %+.3f" % (
        title, len(out), len(ks), allm[len(allm) // 2] if allm else 0)
    if ks:
        return head + "\n\n✅ برترین‌ها:\n\n" + "\n\n".join(line(k, out[k], days) for k in ks[:top]), ks
    best = sorted([k for k in out if out[k]["n"] >= min_n], key=lambda k: -out[k]["mean"])[:3]
    return head + "\n\n❌ هیچ‌کدام قبول نشد. بهترین‌های ردشده:\n\n" + "\n\n".join(line(k, out[k], days) for k in best), []


def one_per_day(assets, key, fee, coins=None):
    name, mode, h = key
    best = {}
    for c, P in assets.items():
        if coins and c not in coins:
            continue
        ts, F = P["ts"], P["F"]
        for i in range(210, len(ts) - 1):
            if not P["ok"][i] or P["hour"][i + 1] != h:
                continue
            d = sig(name, F, i)
            if d == 0 or F["mom24"][i] is None:
                continue
            sc = abs(F["mom24"][i]) * F["c"][i] / F["A"][i]
            day = ts[i + 1] // 86400
            if day not in best or sc > best[day][0]:
                r = trade(P, i, d, mode, fee)
                if r is not None:
                    best[day] = (sc, ts[i], r, c)
    return stats([(v[1], v[2]) for v in best.values()])


def main():
    cs.send_report("🔬 آزمایش «سیگنال روزانه با ساعت ثابت» شروع شد: ۱۷ روش × ۳ نوع خروج × ۲۴ ساعت، برای کریپتو و طلای فارکس.")
    names = list(STRAT_FA)
    with ThreadPoolExecutor(max_workers=5) as ex:
        data = dict(ex.map(b7.fetch_1h, b16.COINS31))
    data = {c: r for c, r in data.items() if len(r) > 3000}
    crypto = {c: prep(r, False) for c, r in data.items()}
    del data
    msgs = []
    fee = b7.FEE_CRYPTO * 2
    out = scan(crypto, fee, names)
    m, ks = report("🪙 کریپتو، همه‌ی ۳۱ ارز با هم (هزینه ۲ برابر، %d روز)" % b7.DAYS, out, 3000, b7.DAYS)
    msgs.append(m)
    for k in ks[:2]:
        for lab, coins in (("یک ارز در روز (قوی‌ترین از ۳۱)", None), ("فقط بیت‌کوین", {"BTC"})):
            s = one_per_day(crypto, k, fee, coins)
            if s:
                msgs.append("📌 %s | %s | ساعت %02d UTC\n%s: %d معامله | میانگین %+.2f | ضریب %.2f | سه بخش %+.1f / %+.1f / %+.1f | ۴۰٪ آخر %+.2f" % (
                    STRAT_FA[k[0]], MODE_FA[k[1]], k[2], lab, s["n"], s["mean"], s["pf"], s["th"][0], s["th"][1], s["th"][2], s["te"]))
    btc = {c: P for c, P in crypto.items() if c == "BTC"}
    if btc:
        out2 = scan(btc, fee, names)
        m, _ = report("₿ فقط بیت‌کوین (هزینه ۲ برابر)", out2, 250, b7.DAYS)
        msgs.append(m)
    del crypto
    gold = []
    for sym in b18.GOLD_SYMS:
        gold = b18.fetch_y(sym)
        if gold:
            break
    if gold:
        days = max(1, (gold[-1]["t"] - gold[0]["t"]).days)
        gp = {"XAU": prep(gold, True)}
        out3 = scan(gp, b18.FEE * 2, names)
        m, _ = report("🥇 طلای فارکس (هزینه ۲ برابر، %d روز، فقط دوشنبه تا جمعه)" % days, out3, 200, days)
        msgs.append(m)
    else:
        msgs.append("⚠️ داده‌ی طلا گرفته نشد")
    for m in msgs:
        print(m)
        for k in range(0, len(m), 3800):
            cs.send_report(m[k:k + 3800])
    cs.send_report("پایان آزمایش. هشدار: با ۱۲۰۰ ترکیب، چند تا به‌صورت اتفاقی هم خوب دیده می‌شوند. فقط ترکیبی که ساعت‌های کناری‌اش هم مثبت است جدی گرفته می‌شود. هیچ نتیجه‌ای تضمینی نیست.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        try:
            cs.send_report("⚠️ آزمایش سیگنال روزانه خطا داد: %s %s" % (type(e).__name__, str(e)[:120]))
        except Exception:
            pass
        raise SystemExit(1)
