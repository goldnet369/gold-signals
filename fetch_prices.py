import json, re, time, urllib.request
from datetime import datetime, timezone

UA = {'User-Agent': 'Mozilla/5.0'}


def get(url, t=25):
    err = None
    for _ in range(2):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=t).read().decode())
        except Exception as e:
            err = e
            time.sleep(2)
    raise err


def num(x):
    try:
        return float(re.sub(r'[^0-9.]', '', str(x)))
    except Exception:
        return None


def wallex():
    d = get('https://api.wallex.ir/v1/markets')
    return num(d['result']['symbols']['USDTTMN']['stats']['lastPrice'])


def nobitex():
    d = get('https://api.nobitex.ir/market/stats?srcCurrency=usdt&dstCurrency=rls')
    return num(d['stats']['usdt-rls']['latest']) / 10


def ounce():
    d = get('https://xaus.com/api/v1/spot')
    return num(d['spot_usd_oz'])


def ounce2():
    d = get('https://api.bitunix.com/api/v1/futures/market/tickers?symbols=XAUTUSDT')
    return num(d['data'][0]['lastPrice'])


def first(fns):
    for f in fns:
        try:
            v = f()
            if v:
                return v
        except Exception as e:
            print('fail', f.__name__, e)
    return None


def walk(o, out, name=None):
    if isinstance(o, dict):
        p = o.get('p', o.get('price'))
        nm = name or o.get('slug') or o.get('key') or o.get('name')
        if p is not None and nm and not isinstance(p, (dict, list)):
            v = num(p)
            if v:
                out.setdefault(str(nm).lower(), v)
        for k, v in o.items():
            if isinstance(v, (dict, list)):
                walk(v, out, k if isinstance(v, dict) else None)
    elif isinstance(o, list):
        for v in o:
            walk(v, out)


RULES = {
    'dollar': (['price_dollar_rl', 'price_dollar'], []),
    'g18': (['geram18', 'gold_18', 'ge18'], []),
    'g24': (['geram24', 'gold_24', 'ge24'], []),
    'coin': (['sekee', 'sekeh', 'sekke', 'sekee_emami', 'coin_emami'], ['emami']),
    'bahar': (['sekeb', 'sekebahar', 'coin_azadi', 'bahar'], ['azadi', 'bahar']),
    'nim': (['nim', 'sekeh_nim', 'coin_half', 'nim_sekee'], ['half', 'nim']),
    'rob': (['rob', 'sekeh_rob', 'coin_quarter', 'rob_sekee'], ['quarter', 'rob_']),
    'gerami': (['gerami', 'sekeh_gerami', 'coin_gram', 'gerami_sekee'], ['gerami']),
}


def pick(m, name):
    exact, fuzzy = RULES[name]
    for k in exact:
        if k in m:
            return k, m[k]
    for k, v in m.items():
        if any(f in k for f in fuzzy):
            if name in ('coin',) and any(x in k for x in ('nim', 'rob', 'gerami', 'sekeb', 'bahar')):
                continue
            return k, v
    return None, None


def tgju():
    m = {}
    for url in ('https://call4.tgju.org/ajax.json',):
        try:
            walk(get(url), m)
        except Exception as e:
            print('tgju fail', url, e)
    tg, used = {}, {}
    for n in RULES:
        k, v = pick(m, n)
        if v:
            tg[n] = round(v / 10)
            used[n] = k
    if 'g24' not in tg and tg.get('g18'):
        tg['g24'] = round(tg['g18'] / 0.75)
        used['g24'] = 'est'
    dbg = sorted(k for k in m if re.search(r'sek|nim|rob|ger|geram|mesq|coin|gold', k))[:60]
    print('used', used)
    print('keys', dbg)
    return tg, used, dbg


def main():
    now = datetime.now(timezone.utc).isoformat()
    try:
        old = json.load(open('docs/prices.json'))
    except Exception:
        old = {}
    P = dict(old)
    u = first([nobitex, wallex])
    if u:
        P['usdt'], P['t_usdt'] = round(u), now
    o = first([ounce, ounce2])
    if o:
        P['ounce'], P['t_ounce'] = o, now
    tg, used, dbg = tgju()
    if tg:
        P['tg'] = dict(old.get('tg') or {}, **tg)
    P['dbg'] = {'used': used, 'keys': dbg}
    P['t'] = now
    json.dump(P, open('docs/prices.json', 'w'), ensure_ascii=False)


if __name__ == '__main__':
    main()
