import os, json, time, urllib.request

BASE = "https://api.instabox.sh"
NAME = "happy-cedar-3767"
KEY = os.environ.get("INSTABOX_API_KEY", "")


def call(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-API-Key": KEY, "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    if method == "POST":
        headers["Idempotency-Key"] = "watch-%d" % int(time.time())
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()[:3000]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]
    except Exception as e:
        return 0, "%s %s" % (type(e).__name__, str(e)[:100])


def send(text):
    token = os.environ.get("REPORT_BALE_TOKEN")
    chat = os.environ.get("BALE_CHAT_ID")
    if not token or not chat:
        print(text)
        return
    data = json.dumps({"chat_id": chat, "text": text[:3900]}).encode()
    req = urllib.request.Request("https://tapi.bale.ai/bot%s/sendMessage" % token, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        print("send failed", str(e)[:80])


def main():
    if not KEY:
        send("⚠️ نگهبان اینستابکس: کلید INSTABOX_API_KEY پیدا نشد.")
        return
    st, b = call("/v1/machines/" + NAME)
    if st != 200:
        if time.gmtime().tm_min < 10:
            send("⚠️ نگهبان اینستابکس: خواندن وضعیت ماشین ناموفق بود (کد %s)\n%s" % (st, b[:300]))
        return
    m = json.loads(b)
    state = m.get("state")
    print("state", state, "desired", m.get("desiredState"))
    if state == "running":
        return
    old = "وضعیت: %s | وضعیت مطلوب: %s | آخرین شروع: %s | cooldown: %s" % (
        state, m.get("desiredState"), m.get("runStartedAt"), m.get("cooldownUntil"))
    st2, b2 = call("/v1/machines/%s/start" % m["id"], "POST", {})
    time.sleep(25)
    st3, b3 = call("/v1/machines/" + NAME)
    new = "نامشخص"
    ok = False
    try:
        m2 = json.loads(b3)
        new = "%s | آخرین شروع: %s" % (m2.get("state"), m2.get("runStartedAt"))
        ok = m2.get("state") == "running"
    except Exception:
        pass
    if ok or time.gmtime().tm_min < 10:
        send("🔁 نگهبان اینستابکس: ماشین روشن نبود\nقبل: %s\nدستور روشن‌شدن: کد %s\n%s\nبعد از ۲۵ ثانیه: %s" % (
            old, st2, b2[:250] if st2 not in (200, 202) else "", new))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        send("⚠️ نگهبان اینستابکس خطا داد: %s %s" % (type(e).__name__, str(e)[:120]))
