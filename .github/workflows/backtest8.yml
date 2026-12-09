import os, re, html, json, time, base64, subprocess
import urllib.request, urllib.error
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

FEEDS = {
    "بی‌بی‌سی فارسی": "https://feeds.bbci.co.uk/persian/rss.xml",
    "دویچه‌وله": "https://rss.dw.com/xml/rss-per-all",
    "رادیو فردا": "https://www.radiofarda.com/api/zrttpol-vomx-tpeoogpi",
    "ایسنا": "https://www.isna.ir/rss",
    "ایرنا": "https://www.irna.ir/rss",
    "یورونیوز فارسی": "https://parsi.euronews.com/rss?format=mrss",
}
STATIC_TEXT = ["gemini-flash-latest", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
STATIC_TTS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
PAIRS = [
    ("gemini-3.1-flash-tts-preview", "Charon"),
    ("gemini-2.5-flash-preview-tts", "Charon"),
    ("gemini-3.1-flash-tts-preview", "Kore"),
]
TARGET_WORDS = 700
BASE = "https://generativelanguage.googleapis.com/v1beta"

GEMINI_KEY = os.environ["GEMINI_KEY"]
BALE_TOKEN = os.environ["BALE_TOKEN"]
BALE_CHAT = os.environ["BALE_CHAT_ID"]

now = datetime.now(timezone.utc)
since = now - timedelta(hours=26)

ONES = ["صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده",
        "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]


def words(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return TENS[t] + (" و " + ONES[o] if o else "")
    if n < 1000:
        h, r = divmod(n, 100)
        return HUNDREDS[h] + (" و " + words(r) if r else "")
    if n < 1000000:
        th, r = divmod(n, 1000)
        s = "هزار" if th == 1 else words(th) + " هزار"
        return s + (" و " + words(r) if r else "")
    return str(n)


def ordinal(n):
    w = words(n)
    if w == "سی":
        return "سی‌ام"
    if w.endswith("سه"):
        return w[:-2] + "سوم"
    return w + "م"


def g2j(gy, gm, gd):
    gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 - 80 + gd + gdm[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]
local = now + timedelta(hours=3, minutes=30)
jy, jm, jd = g2j(local.year, local.month, local.day)
DATE_SENTENCE = "امشب %s، %s %s ماه %s" % (WEEKDAYS[local.weekday()], ordinal(jd), MONTHS[jm - 1], words(jy))


def norm(s):
    s = (s or "").replace("ي", "ی").replace("ك", "ک")
    return s.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


def clean(s, n=260):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"https?://\S+", "", s)
    return re.sub(r"\s+", " ", norm(s)).strip()[:n]


def speak(s):
    s = re.sub(r"[*#_`>\[\]]", "", s).replace("%", " درصد ")
    s = re.sub(r"\d+", lambda m: words(int(m.group())) if len(m.group()) <= 6 else m.group(), norm(s))
    return re.sub(r"[ \t]+", " ", s).strip()


FIXES = {
    "عراق": "عِراق", "اسرائیل": "اِسرائیل", "اردن": "اُردُن", "عمان": "عُمان", "کویت": "کُویت",
    "قطر": "قَطَر", "لبنان": "لُبنان", "یمن": "یَمَن", "ترکیه": "تُرکیه", "افغانستان": "اَفغانِستان",
    "عربستان": "عَرَبِستان", "امارات": "اِمارات", "بحرین": "بَحرِین", "مصر": "مِصر", "غزه": "غَزِّه",
    "نتانیاهو": "نِتانیاهو", "تحریم": "تَحریم", "تحریم‌ها": "تَحریم‌ها", "مذاکرات": "مُذاکِرات",
    "اوپک": "اوپِک", "فدرال": "فِدرال", "دلار": "دُلار", "یورو": "یورو", "بغداد": "بَغداد",
    "دمشق": "دِمَشق", "تهران": "تِهران", "اصفهان": "اِصفَهان", "شیراز": "شیراز", "اهواز": "اَهواز",
    "تبریز": "تَبریز", "مشهد": "مَشهَد", "خوزستان": "خوزِستان", "بوشهر": "بوشِهر", "هرمز": "هُرمُز",
    "روسیه": "روسیه", "اوکراین": "اوکِراین", "چین": "چین", "ژاپن": "ژاپُن", "آمریکا": "آمریکا",
    "فروند": "فَرْوَنْد",
}
MARKS = re.compile("[\u064B-\u0652\u0670]")


def strip_marks(s):
    return re.sub(r"\s+", " ", MARKS.sub("", s)).strip()


def apply_fixes(s):
    def rep(m):
        return FIXES.get(m.group(0), m.group(0))
    return re.sub(r"[\u0600-\u06FF\u200c]+", rep, s)


def add_marks(script, text_models):
    full = (
        "متن فارسی زیر قرار است توسط گوینده‌ی خبر خوانده شود. "
        "همه‌ی کلمات را با تلفظ درست «فارسی معیار ایران» "
        "اعراب‌گذاری کن (فتحه، کسره، ضمه) تا گوینده هیچ کلمه‌ای "
        "را غلط نخواند.\n"
        "قواعد:\n"
        "- کسره‌ی اضافه را هم بگذار (مثل «وزارتِ خارجه»، «رئیسِ "
        "جمهور»).\n"
        "- تشدید فقط روی کلمه‌هایی که واقعاً حرف مشدد دارند (مثل "
        "«مُحَمَّد»، «غَزِّه»، «مُدَّت»). "
        "اگر مطمئن نیستی تشدید نگذار. هرگز تشدید اضافه نگذار.\n"
        "- تنوین و سکون نگذار. «ـ» و حرف تازه اضافه نکن.\n"
        "- «و» عطف را بدون اعراب بگذار. حروف «آ» را همان‌طور که "
        "هست نگه دار.\n"
        "- هیچ حرف، کلمه، فاصله، نیم‌فاصله، نقطه یا ویرگولی را "
        "عوض نکن، چیزی اضافه یا کم نکن. "
        "فقط علامت‌های اعراب اضافه شود.\n"
        "خروجی فقط خود متن اعراب‌گذاری‌شده باشد، بدون توضیح.\n\nمتن:\n" + script
    )
    part = (
        "متن فارسی زیر قرار است توسط یک گوینده‌ی خبر خوانده شود. "
        "فقط برای کلمات دشوار یا مبهم "
        "(نام کشورها، شهرها، اشخاص، واژه‌های عربی و وام‌واژه‌ها "
        "که ممکن است غلط خوانده شوند) "
        "اعراب‌گذاری درست انجام بده (فتحه، کسره، ضمه، تشدید). "
        "بقیه‌ی کلمات را بدون اعراب بگذار.\n"
        "قواعد سخت: هیچ حرف، کلمه، نشانه‌ی نگارشی یا ترتیبی را "
        "عوض نکن، چیزی اضافه یا کم نکن. "
        "فقط علامت‌های اعراب اضافه شود. خروجی فقط خود متن باشد.\n\nمتن:\n" + script
    )
    for name, prompt in (("full", full), ("partial", part)):
        try:
            r = try_models(text_models, {"contents": [{"parts": [{"text": prompt}]}],
                                         "generationConfig": {"temperature": 0.1, "maxOutputTokens": 16000}},
                           rounds=2)
            out = r["candidates"][0]["content"]["parts"][0]["text"].strip()
            if strip_marks(out) == strip_marks(script):
                print("marks added (%s):" % name, len(MARKS.findall(out)))
                return out
            print("marks rejected (%s): text changed" % name)
        except Exception as e:
            print("marks failed (%s):" % name, str(e)[:100])
    return script


def collect():
    items = []
    for name, url in FEEDS.items():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            root = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
            got = 0
            for it in root.iter("item"):
                try:
                    d = parsedate_to_datetime(it.findtext("pubDate"))
                except Exception:
                    continue
                if d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)
                if d >= since and got < 12:
                    t = clean(it.findtext("title"), 200)
                    desc = clean(it.findtext("description"))
                    items.append("- [%s] %s. %s" % (name, t, desc if desc != t else ""))
                    got += 1
            print(name, "ok", got)
        except Exception as e:
            print(name, "error:", e)
    return items


def list_models():
    try:
        req = urllib.request.Request(BASE + "/models?pageSize=200", headers={"x-goog-api-key": GEMINI_KEY})
        d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
        out = []
        for m in d.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                out.append(m["name"].replace("models/", ""))
        print("models available:", len(out))
        return out
    except Exception as e:
        print("list models failed:", str(e)[:150])
        return []


def pick_models():
    avail = list_models()
    if not avail:
        return STATIC_TEXT, STATIC_TTS
    tts = [m for m in avail if "tts" in m]
    tts.sort(key=lambda m: (0 if "3.1" in m else 1 if "2.5-flash" in m else 2, m))
    bad = ["tts", "image", "live", "audio", "embedding", "thinking", "robotics", "computer", "gemma", "learnlm", "omni", "gemini-2.5", "gemini-2.0"]
    text = [m for m in STATIC_TEXT if m in avail]
    for m in sorted(avail):
        if "flash" in m and "lite" not in m and not any(b in m for b in bad) and m not in text:
            text.append(m)
    for m in sorted(avail):
        if "flash" in m and "lite" in m and not any(b in m for b in bad) and m not in text:
            text.append(m)
    print("text models:", text[:12])
    print("tts models:", tts)
    return (text or STATIC_TEXT), (tts or STATIC_TTS)


def gemini(model, body):
    """One attempt. 503/500 get one quick retry; other errors are raised at once."""
    url = "%s/models/%s:generateContent" % (BASE, model)
    for attempt in range(2):
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=240).read().decode())
        except urllib.error.HTTPError as e:
            print("model failed:", model, e.code, e.read().decode()[:90].replace("\n", " "))
            if e.code in (500, 503) and attempt == 0:
                time.sleep(8)
                continue
            raise
    raise RuntimeError("gemini failed: " + model)


def try_models(models, body, rounds=5):
    """Go through all models; if every one fails (server spike), wait and go round again."""
    last = None
    dead = set()
    for rnd in range(rounds):
        for m in models:
            if m in dead:
                continue
            try:
                r = gemini(m, body)
                print("model ok:", m)
                return r
            except urllib.error.HTTPError as e:
                last = e
                if e.code in (404, 400):
                    dead.add(m)
                print("skip model:", m, e.code)
            except Exception as e:
                last = e
                print("skip model:", m, str(e)[:80])
        if len(dead) >= len(models):
            break
        print("all models busy, round %d/%d, waiting 90s" % (rnd + 1, rounds))
        time.sleep(90)
    raise last


def write_script(items, text_models):
    prompt = (
        "تو سردبیر و نویسنده‌ی بولتن خبری شبانه‌ی رادیویی هستی. "
        "با توجه به خبرهای زیر، متن یک بولتن صوتی "
        "حدود %d کلمه (چهار تا پنج دقیقه گفتار) به فارسی معیار، "
        "روان، رسمی و خوانا بنویس.\n"
        "قواعد:\n"
        "- جمله‌ی اول دقیقاً این باشد: «سلام. %s. اخبار ایران و "
        "جهان را با هم مرور می‌کنیم.»\n"
        "- اول مهم‌ترین خبرهای ایران، بعد مهم‌ترین خبرهای جهان. "
        "خبرهای فرعی و کم‌اهمیت را نیاور.\n"
        "- هر خبر دو تا چهار جمله، نه خیلی کوتاه و نه خیلی "
        "طولانی. خبرهای تکراری را یکی کن.\n"
        "- همه‌ی عددها و تاریخ‌ها را با حروف فارسی بنویس، نه رقم.\n"
        "- فقط متن گفتاری را بنویس: بدون عنوان، بدون ستاره و "
        "علامت، بدون فهرست، بدون لینک، بدون نام خبرگزاری.\n"
        "- جمله‌ها کوتاه و قابل خواندن با صدا باشند. آخر بولتن "
        "یک جمله‌ی خداحافظی کوتاه بگو.\n"
        "- فقط از اطلاعات همین خبرها استفاده کن و چیزی از خودت "
        "اضافه نکن.\n\n"
        "خبرها:\n%s" % (TARGET_WORDS, DATE_SENTENCE, "\n".join(items[:70]))
    )
    r = try_models(text_models, {"contents": [{"parts": [{"text": prompt}]}],
                                 "generationConfig": {"temperature": 0.4}})
    return speak(r["candidates"][0]["content"]["parts"][0]["text"])


def split_chunks(text, limit=6000):
    sents = re.split(r"(?<=[.؟!])\s+", text)
    chunks, cur = [], ""
    for s in sents:
        if len(cur) + len(s) > limit and cur:
            chunks.append(cur.strip())
            cur = ""
        cur += s + " "
    if cur.strip():
        chunks.append(cur.strip())
    return chunks


def get_audio(r):
    try:
        for p in r["candidates"][0]["content"]["parts"]:
            if "inlineData" in p:
                return base64.b64decode(p["inlineData"]["data"])
    except (KeyError, IndexError, TypeError):
        pass
    print("no audio in response:", str(r)[:300].replace("\n", " "))
    return None


def tts(chunk, model, voice):
    style = ("Read the following Persian text aloud in fluent, natural Iranian Persian (standard Tehran "
             "pronunciation), in the voice of a professional TV news "
             "anchor: calm, clear, steady pace, "
             "correct ezafe and vowels. Speak a little slower than a "
             "normal news pace and articulate every "
             "syllable and every letter clearly. Pronounce every "
             "diacritic (vowel mark) exactly as written. "
             "Read every word exactly as written, do not skip, add or "
             "change any word. "
             "Read only the text after the colon.\n\n")
    body = {
        "contents": [{"parts": [{"text": style + chunk}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    for attempt in range(3):
        r = None
        for w in (0, 20, 40, 60):
            time.sleep(w)
            try:
                r = gemini(model, body)
                break
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 503):
                    raise
        if r is None:
            raise RuntimeError("tts busy: " + model)
        a = get_audio(r)
        if a:
            print("tts ok:", model, voice)
            return a
        time.sleep(5)
    raise RuntimeError("no audio from " + model)


def make_pcm(chunks):
    last = None
    for model, voice in PAIRS:
        try:
            pcm = b""
            for i, c in enumerate(chunks):
                pcm += tts(c, model, voice)
                print("chunk", i + 1, "of", len(chunks), "done with", model, voice)
                if i < len(chunks) - 1:
                    time.sleep(25)
            return pcm
        except Exception as e:
            last = e
            print("pair failed for the whole bulletin:", model, voice, str(e)[:100])
            time.sleep(30)
    raise last


def notify(text):
    try:
        req = urllib.request.Request(
            "https://tapi.bale.ai/bot%s/sendMessage" % BALE_TOKEN,
            data=json.dumps({"chat_id": BALE_CHAT, "text": text}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        print("notify failed:", e)


def send_voice():
    for attempt in range(6):
        r = subprocess.run(
            ["curl", "-sS", "--max-time", "180", "-F", "chat_id=%s" % BALE_CHAT, "-F", "voice=@voice.ogg",
             "https://tapi.bale.ai/bot%s/sendVoice" % BALE_TOKEN],
            capture_output=True, text=True)
        print("sendVoice try", attempt + 1, "code", r.returncode, "out:", r.stdout[:200], "err:", r.stderr[:200])
        if '"ok":true' in r.stdout.replace(" ", ""):
            return True
        time.sleep(20)
    return False


def main():
    items = collect()
    if len(items) < 3:
        print("not enough news, stop")
        notify("⚠️ امشب خبر کافی پیدا نشد و فایل صوتی ساخته نشد.")
        return
    text_models, tts_models = pick_models()
    script = write_script(items, text_models)
    with open("script.txt", "w", encoding="utf-8") as f:
        f.write(script)
    script = apply_fixes(add_marks(script, text_models))
    with open("script.txt", "w", encoding="utf-8") as f:
        f.write(script)
    print("script chars:", len(script))
    pcm = make_pcm(split_chunks(script))
    with open("voice.pcm", "wb") as f:
        f.write(pcm)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1",
                    "-i", "voice.pcm", "-c:a", "libopus", "-b:a", "40k", "voice.ogg"], check=True)
    if not send_voice():
        notify("⚠️ فایل صوتی اخبار ساخته شد ولی ارسالش به بله ناموفق بود.")
        raise SystemExit(1)
    print("voice sent")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FATAL:", type(e).__name__, str(e)[:300])
        notify("⚠️ امشب ساخت اخبار صوتی خطا داد (%s)." % type(e).__name__)
        raise SystemExit(1)
