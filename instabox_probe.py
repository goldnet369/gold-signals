import os, json, urllib.request

BASE = "https://api.instabox.sh"
NAME = "happy-cedar-3767"
KEY = os.environ.get("INSTABOX_API_KEY", "")


def redact(o):
    if isinstance(o, dict):
        return {k: ("***" if any(w in k.lower() for w in ("token", "key", "secret", "password")) else redact(v))
                for k, v in o.items()}
    if isinstance(o, list):
        return [redact(x) for x in o]
    return o


def call(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method,
                                 headers={"X-API-Key": KEY, "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()[:6000]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:600]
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


def show(label, st, body):
    try:
        body = json.dumps(redact(json.loads(body)), ensure_ascii=False)
    except Exception:
        pass
    return "%s: %s\n%s" % (label, st, body[:1500])


def main():
    if not KEY:
        send("⚠️ کلید INSTABOX_API_KEY پیدا نشد.")
        return
    parts = ["🔌 آزمایش API اینستابکس (فقط خواندن)"]
    st, b = call("/v1/machines")
    parts.append(show("۱) فهرست ماشین‌ها", st, b))
    st, b = call("/v1/machines/" + NAME)
    parts.append(show("۲) ماشین با اسم", st, b))
    send("\n\n".join(parts))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        send("⚠️ آزمایش API خطا داد: %s %s" % (type(e).__name__, str(e)[:120]))
