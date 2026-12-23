import sys
import scalp_bt as m

_orig = m.load


def load(key, days):
    ts, B = _orig(key, days)
    k = [i for i, t in enumerate(ts) if t.weekday() < 5]
    return [ts[i] for i in k], [B[i] for i in k]


m.load = load
try:
    m.main()
except Exception as e:
    m.send('بک‌تست اسکلپ (آخر هفته حذف) خطا داد: %s' % str(e)[:500])
    sys.exit(1)
