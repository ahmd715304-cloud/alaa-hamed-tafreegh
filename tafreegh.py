# -*- coding: utf-8 -*-
"""
تفريغات الشيخ علاء حامد
يأخذ فيديوهات قناته في يوتيوب واحداً بعد واحد، ويرسل إلى قناة التفريغات:
  1) الفيديو   2) الصوتية تحته   3) ملف التفريغ تحتها
كلها بنفس العنوان، مع هاشتاج الدورة وهاشتاجات الموضوع.
لا يُحفظ في المستودع أي فيديو ولا صوت ولا نص؛ فقط سجلّ صغير بما أُرسل.
"""
import json
import os
import re
import subprocess
import sys
import time
import random
from pathlib import Path
import difflib
import urllib.request
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(line_buffering=True)

CHANNEL_URL = "https://www.youtube.com/@3laahamed"
STATE_FILE = Path("state.json")
CHAT_ID = int(os.environ.get("TAFREEGH_CHAT", "-1005663442549"))
STORE_ID = int(os.environ.get("STORE_CHAT", "-1006007609385"))
WORK = Path("/tmp/work")
MAX_PER_RUN = int(os.environ.get("MAX_PER_RUN", "1"))
TIME_BUDGET = int(os.environ.get("TIME_BUDGET_MIN", "300")) * 60  # أقل من حد GitHub (6 ساعات)
START = time.time()

# ---------- الهاشتاجات ----------
# هاشتاجات الموضوع: كلمة في العنوان أو التفريغ ← هاشتاج
TOPICS = {
    "فقه": ["فقه", "الصلاة", "الصيام", "الزكاة", "الحج", "الطهارة", "الوضوء", "حكم", "يجوز", "حلال", "حرام", "البيوع", "النكاح", "الطلاق"],
    "عقيدة": ["عقيدة", "التوحيد", "الشرك", "الإيمان", "الأسماء والصفات", "القدر"],
    "السيرة": ["السيرة", "سيرة", "النبي ﷺ", "غزوة", "الهجرة", "الصحابة", "الصحابي"],
    "تفسير": ["تفسير", "سورة", "آية", "تدبر"],
    "حديث": ["حديث", "شرح حديث", "الأربعين", "البخاري", "مسلم"],
    "تزكية": ["تزكية", "النفس", "الإخلاص", "الصبر", "الشكر", "التوكل", "الرياء", "الكبر", "الحسد", "الأخلاق"],
    "رقائق": ["القلب", "التوبة", "الموت", "الآخرة", "الجنة", "النار", "الخشوع", "رقائق", "البكاء"],
    "ردود": ["الرد على", "رد على", "شبهة", "شبهات", "الإلحاد", "ملحد", "النصارى", "العلمانية", "النسوية"],
    "نصائح": ["نصيحة", "نصائح", "كيف", "احذر", "لا تفعل", "تغيير", "الشباب", "النفس"],
    "أسرة": ["الزوج", "الزوجة", "الزواج", "الأبناء", "الأولاد", "الأم", "الأب", "البيت", "تربية"],
    "قصص": ["قصة", "قصص"],
    "رمضان": ["رمضان"],
    "مقاطع_قصيرة": [],  # يُضاف للمقاطع الأقل من 3 دقائق
}


def tag(text: str) -> str:
    t = re.sub(r"[^\w\u0600-\u06FF]+", "_", text.strip())
    t = re.sub(r"_+", "_", t).strip("_")
    return "#" + t if t else ""


def topic_tags(title: str, transcript: str, duration: int):
    head = title + " " + transcript[:4000]
    found = []
    for name, words in TOPICS.items():
        if any(w in head for w in words):
            found.append(name)
    # الأقوى أولاً: ما ظهر في العنوان
    found.sort(key=lambda n: 0 if any(w in title for w in TOPICS[n]) else 1)
    found = found[:4]
    if duration and duration < 180:
        found.append("مقاطع_قصيرة")
    return ["#" + f for f in found]


# ---------- السجلّ ----------
def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"done": {}, "failed": {}, "courses": {}, "courses_at": 0}


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- يوتيوب ----------
def ytdlp_args():
    # العناوين بالعربية الأصلية دائماً، لا ترجمة يوتيوب الإنجليزية
    a = ["yt-dlp", "--no-warnings", "--ignore-errors",
         "--extractor-args", "youtube:lang=ar", "--add-headers", "Accept-Language:ar",
         # تمهّل بين الطلبات حتى لا يظن يوتيوب أنه روبوت فيحظر الحساب
         "--sleep-requests", "2", "--sleep-interval", "60", "--max-sleep-interval", "150"]
    if COOKIES:
        a += ["--cookies", COOKIES[_CK[0]]]
    return a


# ملفات دخول يوتيوب من حسابات مختلفة: إذا حُظر واحد انتقلنا إلى الذي بعده
COOKIES = [f for f in ("cookies.txt", "cookies2.txt", "cookies3.txt", "cookies4.txt",
                       "cookies5.txt") if Path(f).exists() and Path(f).stat().st_size]
_CK = [0]


def next_cookie():
    if _CK[0] + 1 < len(COOKIES):
        _CK[0] += 1
        print("حُظر ملف الدخول، ننتقل إلى الملف رقم", _CK[0] + 1)
        return True
    return False


def yt_blocked():
    """هل يوتيوب يحظر الآن؟ نجرّب درساً معروفاً: إن فشل هو أيضاً فالحظر عام لا خاص بهذا الدرس."""
    r = subprocess.run(ytdlp_args() + ["--simulate", "-f", "b",
                                       "https://www.youtube.com/watch?v=8Qr2fvU-jYs"],
                       capture_output=True, text=True)
    return r.returncode != 0 or "ERROR" in (r.stderr or "")


def yt_ok_now():
    """يوتيوب متاح الآن؟ إن حُظر ملف الدخول الحالي جرّبنا التالي، فإن حُظرت كلها توقفنا."""
    while yt_blocked():
        if not next_cookie():
            return False
    return True


def list_json(url):
    out = subprocess.run(ytdlp_args() + ["--flat-playlist", "-J", url],
                         capture_output=True, text=True)
    if out.returncode != 0 and not out.stdout:
        print(out.stderr[-2000:])
        return {}
    try:
        data = json.loads(out.stdout or "{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        print("لا شيء في:", url, (out.stderr or "")[-300:])
        return {}
    return data


def refresh_courses(st):
    """الدورات = قوائم التشغيل في القناة. يُحدَّث مرة كل يوم."""
    old = any(v and not isinstance(v[0], list) for v in st["courses"].values())
    if time.time() - st.get("courses_at", 0) < 86400 and st["courses"] and not old:
        return
    data = list_json(CHANNEL_URL + "/playlists")
    courses, order = {}, []
    for pl in reversed(data.get("entries") or []):  # الدورات الأقدم أولاً
        name = (pl.get("title") or "").strip()
        if not name or not pl.get("id"):
            continue
        items = list_json("https://www.youtube.com/playlist?list=" + pl["id"])
        ents = [e for e in (items.get("entries") or []) if e and e.get("id")]
        order.append([name, [e["id"] for e in ents]])
        for i, e in enumerate(ents, 1):
            lst = courses.setdefault(e["id"], [])
            if all(c[0] != name for c in lst):
                lst.append([name, i, len(ents)])
    if courses:
        st["courses"] = courses
        st["order"] = order
        st["courses_at"] = time.time()


def all_videos():
    vids, seen = [], set()
    for tab in ("/videos", "/streams", "/shorts"):
        data = list_json(CHANNEL_URL + tab)
        for e in data.get("entries") or []:
            if e and e.get("id") and e["id"] not in seen:
                seen.add(e["id"])
                vids.append({"id": e["id"], "title": e.get("title") or "",
                             "duration": int(e.get("duration") or 0)})
    return vids  # الأحدث أولاً


def pick_next(st, vids):
    """دورة كاملة بدروسها بالترتيب، ثم التي بعدها...
    ثم ما ليس في دورة (محاضرات، خطب، مقاطع) من الأقدم إلى الأحدث.
    لا يُترك درس أبداً: ما تعثّر 3 مرات يؤخَّر إلى آخر القائمة ويُعاد."""
    info = {v["id"]: v for v in vids}
    queue, seen = [], set()
    for _name, ids in st.get("order", []):
        for vid in ids:
            if vid not in seen:
                seen.add(vid)
                queue.append(info.get(vid, {"id": vid, "title": "", "duration": 0}))
    for v in reversed(vids):
        if v["id"] not in seen:
            seen.add(v["id"])
            queue.append(v)
    pending = [v for v in queue if v["id"] not in st["done"]]
    ok = [v for v in pending if st["failed"].get(v["id"], 0) < 3]
    late = [v for v in pending if st["failed"].get(v["id"], 0) >= 3]
    return ok + late


def download(vid):
    WORK.mkdir(parents=True, exist_ok=True)
    url = "https://www.youtube.com/watch?v=" + vid
    video = WORK / "video.mp4"
    # الجودة: 1080 أولاً، فإن زاد الحجم عن حدّ تليجرام (2 غيغابايت) نزلنا إلى 720
    for h in (1080, 720, 480):
        fmt = (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/"
               f"bv*[height<={h}]+ba/b[height<={h}]")
        for f in WORK.glob("video.*"):
            f.unlink()
        r = subprocess.run(ytdlp_args() + ["-f", fmt, "--merge-output-format", "mp4",
                                           "-o", str(WORK / "video.%(ext)s"),
                                           "--write-info-json", url])
        if r.returncode != 0 or not video.exists():
            raise RuntimeError("تعذّر تنزيل الفيديو")
        if video.stat().st_size < 1_950_000_000:
            break
    else:
        raise RuntimeError("الفيديو أكبر من 2 غيغابايت حتى بجودة 480")
    info = json.loads((WORK / "video.info.json").read_text(encoding="utf-8"))
    audio = WORK / "audio.m4a"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
                    "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
    return video, audio, info


# ---------- بودكاست الشيخ (يُنزَّل منه الصوت بلا حظر يوتيوب) ----------
PODCAST_RSS = "https://anchor.fm/s/1022903e4/podcast/rss"


def tnorm(s):
    s = re.sub(r"[إأآٱ]", "ا", s or "").replace("ة", "ه").replace("ى", "ي")
    return "".join(ch for ch in s if ("\u0621" <= ch <= "\u064a") or ch.isdigit())


def hms(s):
    try:
        parts = [int(float(p)) for p in str(s).split(":")]
    except ValueError:
        return 0
    t = 0
    for p in parts:
        t = t * 60 + p
    return t


def podcast_items():
    try:
        raw = urllib.request.urlopen(PODCAST_RSS, timeout=90).read()
        root = ET.fromstring(raw)
    except Exception as e:  # noqa
        print("تعذّر قراءة البودكاست:", e)
        return []
    ns = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
    out = []
    for it in root.iter("item"):
        enc = it.find("enclosure")
        if enc is None or not enc.get("url"):
            continue
        t = it.findtext("title") or ""
        out.append({"n": tnorm(t), "d": hms(it.findtext(ns + "duration") or ""), "u": enc.get("url")})
    print("حلقات البودكاست:", len(out))
    return out


def podcast_match(items, title, dur):
    n = tnorm(title)
    if len(n) < 8:
        return None
    best, br = None, 0.0
    for it in items:
        if not dur or not it["d"] or abs(it["d"] - dur) > 30:
            continue  # لا يُؤخذ إلا إن كانت المدة نفس مدة يوتيوب (فرق ثوانٍ فقط)
        dn, di = re.findall(r"\d+", n), re.findall(r"\d+", it["n"])
        if dn and di and dn[-1] != di[-1]:
            continue  # رقم الحلقة مختلف
        r = 1.0 if it["n"] == n else difflib.SequenceMatcher(None, n, it["n"]).ratio()
        if r > br:
            best, br = it, r
    need = 0.85 if dur else 0.93
    return best if br >= need else None


def download_pod(url):
    WORK.mkdir(parents=True, exist_ok=True)
    src = WORK / "pod.mp3"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=600) as r, open(src, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    audio = WORK / "audio.m4a"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
    return audio


# موقع «فقيه» (باحث سابقاً): فيه دروس الشيخ كلها بمعرّف يوتيوب نفسه، مع الصوت والتفريغ
FQ = "https://faqieh.com/api/v1"


def fq_open(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout)


def faqieh_map():
    out, page = {}, 1
    try:
        while page:
            with fq_open(f"{FQ}/media?speaker_id=144&per_page=100&page={page}") as r:
                j = json.loads(r.read().decode("utf-8"))
            for m in j.get("data", []):
                if m.get("platform_id"):
                    out[m["platform_id"]] = m
            page = (j.get("pagination") or {}).get("next_page")
            time.sleep(1)
    except Exception as e:  # noqa
        print("تعذّر «فقيه»:", e)
    print("دروس «فقيه»:", len(out))
    return out


def fq_same(m, dur):
    """نفس درس يوتيوب: نفس المعرّف، ونفس المدة (فرق ثوانٍ فقط)."""
    fd = int(m.get("duration") or 0)
    return bool(dur and fd and abs(fd - int(dur)) <= 30)


def faqieh_get(m):
    """يرجع (صوت m4a أو None، نص التفريغ أو "")."""
    WORK.mkdir(parents=True, exist_ok=True)
    audio, text = None, ""
    if m.get("has_audio") and m.get("audio_url"):
        try:
            src = WORK / "fq.webm"
            with fq_open(m["audio_url"], 900) as r, open(src, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            audio = WORK / "audio.m4a"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                            "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
            src.unlink()
        except Exception as e:  # noqa
            print("تعذّر صوت «فقيه»:", e)
            audio = None
    if m.get("has_transcript"):
        for _ in range(8):
            try:
                with fq_open(f"{FQ}/media/{m['id']}/transcripts/ar/download.txt") as r:
                    if r.status == 202:
                        time.sleep(15)
                        continue
                    text = r.read().decode("utf-8").strip()
                    break
            except Exception as e:  # noqa
                print("تعذّر تفريغ «فقيه»:", e)
                time.sleep(10)
    return audio, text


_YT_DEAD = [False]  # يوتيوب يحظر خوادمنا الآن؟ عندها نأخذ 360 والصوت من بوت التنزيل
DL_BOT = os.environ.get("DL_BOT", "u_cbot")
USER_SESSION = "".join(os.environ.get("TG_USER_SESSION", "").split()).strip("'\"")
_UC = [None]


def user_client():
    """الحساب الثاني في تليجرام (لا الحساب الأساسي): هو وحده يكلّم بوت التنزيل."""
    if not USER_SESSION:
        return None
    if _UC[0] is None:
        from pyrogram import Client
        c = Client("dl_user", api_id=int(os.environ["TG_API_ID"]), api_hash=os.environ["TG_API_HASH"],
                   session_string=USER_SESSION, in_memory=True, no_updates=True)
        c.start()
        _UC[0] = c
    return _UC[0]


def bot_dl(vid):
    """فيديو 360 من بوت التنزيل عبر الحساب الثاني، ومنه الصوت؛ ومكان 1080 يبقى «قريباً»."""
    c = user_client()
    if not c:
        raise RuntimeError("لا حساب ثانٍ لبوت التنزيل")
    subprocess.run(["rm", "-rf", str(WORK)])
    WORK.mkdir(parents=True, exist_ok=True)
    sent = c.send_message(DL_BOT, "https://youtu.be/" + vid)
    t0, clicked, joined, resent, last = time.time(), False, False, False, ""
    while time.time() - t0 < 900:
        time.sleep(8)
        if not resent and time.time() - t0 > 300:  # لم يرد البوت: أعد الرابط مرة واحدة
            resent = True
            sent = c.send_message(DL_BOT, "https://youtu.be/" + vid)
            clicked = False
        for m in c.get_chat_history(DL_BOT, limit=6):
            if m.id <= sent.id or m.outgoing:
                continue
            doc = m.document if (m.document and (m.document.mime_type or "").startswith("video")) else None
            if m.video or doc:
                light = Path(c.download_media(m, file_name=str(WORK / "video360.mp4")))
                audio = WORK / "audio.m4a"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(light),
                                "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
                print("نزل من بوت التنزيل:", vid)
                time.sleep(random.randint(60, 120))  # تمهّل حتى لا يُقيَّد الحساب الثاني
                return None, light, audio, {}
            txt = (m.text or m.caption or "").lower()
            kb = getattr(m.reply_markup, "inline_keyboard", None) if m.reply_markup else None
            if "subscribe" in txt and not joined:
                # البوت يشترط الاشتراك في قناتيه: يشترك الحساب الثاني وحده ثم يعيد الطلب
                joined = True
                refs = re.findall(r"@([A-Za-z0-9_]{4,})", m.text or m.caption or "")
                for row in (kb or []):
                    for b in row:
                        u = getattr(b, "url", None) or ""
                        if "t.me/" in u:
                            refs.append(u)
                for ref in refs:
                    try:
                        c.join_chat(ref)
                        print("اشترك الحساب الثاني في:", ref)
                    except Exception as e:  # noqa
                        print("تعذّر الاشتراك:", ref, e)
                    time.sleep(3)
                time.sleep(5)
                sent = c.send_message(DL_BOT, "https://youtu.be/" + vid)
                t0, clicked = time.time(), False
                break
            if txt:
                last = (m.text or m.caption or "")[:200]
            if "problem" in txt and not resent:  # «حدثت مشكلة»: أعد الرابط مرة واحدة
                resent = True
                time.sleep(20)
                sent = c.send_message(DL_BOT, "https://youtu.be/" + vid)
                clicked = False
                break
            if any(k in txt for k in ("subscribe", "incorrect", "limit", "large", "too big", "too long", "problem")):
                raise RuntimeError("بوت التنزيل: " + (m.text or m.caption or "")[:200])
            if kb and not clicked:
                for row in kb:
                    for b in row:
                        if "video" in (b.text or "").lower():
                            clicked = True
                            try:
                                m.click(b.text)
                            except Exception as e:  # noqa
                                print("ضغط زر الفيديو:", e)
    raise RuntimeError("بوت التنزيل لم يرسل الفيديو في الوقت. آخر رد منه: " + last)


def download_best(vid):
    """1080 إن أمكن (ومعه نسخة 360)، وإلا 360 وحدها، ويبقى مكان 1080 صورةً حتى يُملأ لاحقاً.
    وإن كان يوتيوب يحظر خوادمنا أخذنا 360 والصوت من بوت التنزيل."""
    if not _YT_DEAD[0]:
        try:
            video, audio, info = download(vid)
            return video, make_light(video), audio, info
        except Exception as e:  # noqa
            print("لا 1080، نجرّب 360:", vid, e)
        subprocess.run(["rm", "-rf", str(WORK)])
        WORK.mkdir(parents=True, exist_ok=True)
        url = "https://www.youtube.com/watch?v=" + vid
        light = WORK / "video360.mp4"
        r = subprocess.run(ytdlp_args() + ["-f", "bv*[height<=360]+ba/b[height<=360]/worst",
                                           "--merge-output-format", "mp4",
                                           "-o", str(WORK / "video360.%(ext)s"),
                                           "--write-info-json", url])
        if r.returncode == 0 and light.exists():
            info = json.loads((WORK / "video360.info.json").read_text(encoding="utf-8"))
            audio = WORK / "audio.m4a"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(light),
                            "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
            return None, light, audio, info
        if USER_SESSION and not yt_ok_now():
            _YT_DEAD[0] = True
            print("يوتيوب يحظر: ننتقل إلى بوت التنزيل")
    if USER_SESSION:
        return bot_dl(vid)
    raise RuntimeError("تعذّر تنزيل الفيديو ولو بجودة 360")


def download_audio(vid):
    """الصوت فقط: سريع وخفيف، والفيديو يُملأ لاحقاً عند الطلب."""
    WORK.mkdir(parents=True, exist_ok=True)
    url = "https://www.youtube.com/watch?v=" + vid
    r = subprocess.run(ytdlp_args() + ["-f", "bestaudio[ext=m4a]/bestaudio/best",
                                       "-o", str(WORK / "src.%(ext)s"), "--write-info-json", url])
    src = [f for f in WORK.glob("src.*") if not f.name.endswith(".json")]
    if r.returncode != 0 or not src:
        raise RuntimeError("تعذّر تنزيل الصوت")
    info = json.loads((WORK / "src.info.json").read_text(encoding="utf-8"))
    audio = WORK / "audio.m4a"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src[0]),
                    "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
    src[0].unlink()
    return audio, info


def vmeta(p: Path) -> dict:
    """العرض والارتفاع وصورة مصغّرة، ليظهر الفيديو في تليجرام بمقاس يوتيوب نفسه بلا ضغط."""
    kw = {}
    try:
        o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "json", str(p)],
                           capture_output=True, text=True).stdout
        v = json.loads(o)["streams"][0]
        kw = {"width": int(v["width"]), "height": int(v["height"])}
    except Exception as e:  # noqa
        print("تعذّر قياس الفيديو:", e)
    th = p.with_suffix(".jpg")
    for ss in ("5", "0"):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", ss, "-i", str(p),
                        "-frames:v", "1", "-vf", "scale=320:-2", str(th)])
        if th.exists() and th.stat().st_size:
            kw["thumb"] = str(th)
            break
    return kw


def make_light(video: Path) -> Path:
    """نسخة خفيفة 360 للبوت (يختارها من يريد توفير البيانات)."""
    out = WORK / "video360.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
                    "-vf", "scale=-2:360", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "28", "-c:a", "aac", "-b:a", "64k",
                    "-movflags", "+faststart", str(out)], check=True)
    return out


# ---------- كلمات البحث للبوت (كلمات فقط، لا نص التفريغ) ----------
STOP = set("""في من على الى إلى عن مع هذا هذه ذلك تلك الذي التي الذين اللي هو هي هم انا انت نحن كان كانت يكون
ان أن إن او أو ثم لا ما لم لن قد كل بعض اي أي اذا إذا لو حتى بين عند عندما يعني يا ايه ده دي مش كده بس
لكن ولكن لما فيه فيها منه منها عليه عليها له لها لهم به بها كيف ليه عشان علشان طب طيب يبقى خلاص اه ايوه
والله الله صلى عليه وسلم قال يقول تعالى سبحانه رسول النبي احنا انتم هنا هناك كمان برضه جدا اوي""".split())


def norm(w):
    w = re.sub(r"[\u064B-\u0652\u0640]", "", w)
    w = re.sub("[أإآ]", "ا", w).replace("ة", "ه").replace("ى", "ي")
    return w


def keywords(text, n=45):
    words = re.findall(r"[\u0621-\u064A]{3,}", re.sub(r"\[[0-9:]+\]", " ", text))
    cnt = {}
    for w in words:
        w = norm(w)
        if w in STOP or len(w) < 3:
            continue
        if w.startswith("ال") and len(w) > 4:
            w = w[2:]
        cnt[w] = cnt.get(w, 0) + 1
    return [w for w, _ in sorted(cnt.items(), key=lambda x: -x[1])[:n]]


def write_index(st):
    """فهرس صغير يقرؤه البوت: عناوين، دورات، هاشتاجات، كلمات، وأرقام الرسائل."""
    names = [o[0] for o in st.get("order", [])]
    items, used = [], set()
    for vid, d in st["done"].items():
        if d.get("ph") and not d.get("tt"):
            continue  # لا صوت ولا تفريغ بعد
        m = d.get("msgs") or [0, 0, 0]
        cs = course_list(st, vid)
        ci, n = -1, 0
        if cs and cs[0][0] in names:
            ci, n = names.index(cs[0][0]), cs[0][1]
            used.add(ci)
        items.append({"y": vid, "t": d.get("t", ""), "c": d.get("c", ""), "g": d.get("g", []),
                      "k": d.get("k", []), "a": m[1], "x": m[2], "d": d.get("d", 0), "ci": ci, "n": n,
                      **({"v": d["p"][0], "l": d["p"][1], "lc": CHAT_ID} if d.get("p") and d.get("vf")
                         else {} if d.get("p") else {"v": m[0], "l": d.get("l", 0)})})
    courses = [{"i": i, "name": names[i]} for i in range(len(names)) if i in used]
    Path("index.json").write_text(json.dumps({"chat": CHAT_ID, "store": STORE_ID,
                                              "courses": courses, "items": items},
                                             ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ---------- التفريغ ----------
_model = None


def transcribe(audio: Path) -> str:
    global _model
    from faster_whisper import WhisperModel
    if _model is None:
        _model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
    segs, _ = _model.transcribe(str(audio), language="ar", beam_size=5,
                                vad_filter=True,
                                initial_prompt="محاضرة دينية باللغة العربية للشيخ علاء حامد.")
    paras, buf, start = [], "", 0
    for s in segs:
        if not buf:
            start = int(s.start)
        buf = (buf + " " + s.text.strip()).strip()
        if len(buf) >= 220 and buf[-1:] in ".؟?!،":
            paras.append(f"[{fmt_dur(start)}] {buf}")
            buf = ""
        elif len(buf) >= 400:
            paras.append(f"[{fmt_dur(start)}] {buf}")
            buf = ""
    if buf:
        paras.append(f"[{fmt_dur(start)}] {buf}")
    return "\n\n".join(paras)


def fmt_dur(sec):
    h, r = divmod(int(sec), 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def safe_name(title):
    n = re.sub(r'[\\/:*?"<>|#&\']+', " ", title).strip()
    return (n[:90] or "تفريغ").strip()


# ---------- تليجرام (الطريقة القوية: حتى 2 غيغابايت) ----------
def tg_client():
    from pyrogram import Client, utils
    # قنوات تليجرام الجديدة أرقامها أكبر مما تعرفه هذه النسخة
    utils.MIN_CHANNEL_ID = -1009999999999
    utils.get_peer_type = lambda p: ("user" if p >= 0 else "channel" if str(p).startswith("-100") else "chat")
    return Client("tafreegh", api_id=int(os.environ["TG_API_ID"]),
                  api_hash=os.environ["TG_API_HASH"],
                  bot_token=os.environ["TAFREEGH_BOT_TOKEN"], in_memory=True,
                  sleep_threshold=300)


def course_list(st, vid):
    out = []
    for c in st["courses"].get(vid, []):
        out.append(c if isinstance(c, list) else [c, 0, 0])
    return out


def build_caption(icon, title, dur, courses, t_tags, date):
    parts = [f"{icon} {title}", ""]
    for name, i, n in courses:
        parts.append(f"📂 {name}" + (f" — الدرس {i} من {n}" if i else ""))
    parts.append(f"⏱ المدة: {fmt_dur(dur)}")
    if date:
        parts.append(f"📅 {date[:4]}/{date[4:6]}/{date[6:]}")
    tags = [tag(c[0]) for c in courses] + t_tags + ["#الشيخ_علاء_حامد"]
    parts += ["", " ".join(t for t in tags if t)]
    return "\n".join(parts)[:1000]


def push_state(msg):
    """يحفظ السجل بعد كل درس، فلا يُرسل درس مرتين حتى لو توقف التشغيل."""
    run = lambda *a: subprocess.run(list(a), capture_output=True)
    run("git", "add", str(STATE_FILE), "index.json")
    if run("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    run("git", "commit", "-q", "-m", msg)
    for _ in range(3):
        run("git", "pull", "-q", "--rebase", "origin", "main")
        if run("git", "push", "-q", "origin", "HEAD:main").returncode == 0:
            return
        time.sleep(3)


def has_ar(s):
    return bool(re.search(r"[\u0621-\u064A]", s or ""))


def fix_titles(app, chat, st, vids):
    """ما نزل بعنوان إنجليزي: يُعدَّل نصّه في رسائله نفسها إلى العنوان العربي، بلا إعادة إرسال."""
    ar = {v["id"]: v["title"] for v in vids if has_ar(v.get("title"))}
    for vid, d in st["done"].items():
        old, new = d.get("t", ""), ar.get(vid, "")
        if not new or has_ar(old) or not old:
            continue
        try:
            for key in ("cv", "c3", "ca", "ct", "hd"):
                if d.get(key):
                    d[key] = d[key].replace(old, new)
            d.setdefault("ca", d.get("cv", "").replace("🎬", "🎧", 1))
            d.setdefault("ct", f"📝 تفريغ: {new}\n" + " ".join(d.get("g", []))[:900])
            ids = [(d["p"][0], "cv"), (d["p"][1], "c3"), (d["msgs"][1], "ca"), (d["msgs"][2], "ct")]
            for mid, key in ids:
                if d.get(key):
                    app.edit_message_caption(chat, mid, d[key][:1024])
                    time.sleep(3)
            d["t"] = new
            d["k"] = list(dict.fromkeys(keywords(new) + d.get("k", [])))
            print("عُدّل العنوان:", new)
            write_index(st)
            save_state(st)
            push_state("عنوان عربي: " + new[:60])
        except Exception as e:  # noqa
            print("تعذّر تعديل العنوان:", vid, e)


_TRIED = set()  # دروس قديمة جُرّب ملؤها في هذا التشغيل


def fill(app, chat, st, fqm=None, limit=0):
    from pyrogram.types import InputMediaVideo, InputMediaAudio, InputMediaDocument
    # أولاً: أماكن الصوت والتفريغ «قريباً» تُملأ من موقع «فقيه» (بلا يوتيوب)
    fq_todo = [(vid, d) for vid, d in st["done"].items()
               if d.get("ph") and fqm and vid in fqm and not d.get("fqx")
               and fq_same(fqm[vid], d.get("d", 0))]
    print("أماكن صوت/تفريغ تُملأ من «فقيه»:", len(fq_todo))
    for vid, d in fq_todo:
        if time.time() - START > TIME_BUDGET:
            break
        try:
            audio, text = faqieh_get(fqm[vid])
            name = safe_name(d["t"])
            if text and not d.get("tt"):
                txt = WORK / f"{name}.txt"
                txt.write_text(d.get("hd", d["t"] + "\n\n") + text + "\n", encoding="utf-8")
                app.edit_message_media(chat, d["msgs"][2], InputMediaDocument(
                    str(txt), caption=d.get("ct", "")[:1024]))
                d["tt"] = 1
                d["k"] = keywords(d["t"] + " " + text)
                time.sleep(3)
            if audio:
                m4a = WORK / f"{name}.m4a"
                audio.rename(m4a)
                app.edit_message_media(chat, d["msgs"][1], InputMediaAudio(
                    str(m4a), caption=d.get("ca", "")[:1024], duration=d.get("d", 0),
                    title=d["t"][:60], performer="الشيخ علاء حامد"))
                d["ph"] = 0
            if not audio and not text:
                d["fqx"] = 1  # لا شيء في «فقيه» لهذا الدرس
                continue
            d["src"] = "fq"
            write_index(st)
            save_state(st)
            push_state("مُلئ الصوت والتفريغ: " + d["t"][:60])
        except Exception as e:  # noqa
            print("تعذّر ملء من «فقيه»:", vid, e)
        finally:
            subprocess.run(["rm", "-rf", str(WORK)])
            time.sleep(5)
    todo = [(vid, d) for vid, d in st["done"].items()
            if d.get("p") and (d.get("ph") or not d.get("wh") or not d.get("v3")
                               or (not d.get("vf") and not _YT_DEAD[0]))
            and vid not in _TRIED]
    print("أماكن فيديو تنتظر الملء:", len(todo))
    n = 0
    for vid, d in todo:
        if time.time() - START > TIME_BUDGET or (limit and n >= limit):
            break
        _TRIED.add(vid)
        n += 1
        try:
            try:
                video, light, audio, info = download_best(vid)
            except Exception as e:  # noqa
                print("يوتيوب لا يسمح الآن، يُكمل الملء لاحقاً:", e)
                if not yt_ok_now():
                    break
                continue
            name = safe_name(d["t"])
            if d.get("ph"):  # الصوت والتفريغ كانا صورتين «قريباً»
                if not d.get("tt"):
                    text = transcribe(audio)
                    txt = WORK / f"{name}.txt"
                    txt.write_text(d.get("hd", d["t"] + "\n\n") + text + "\n", encoding="utf-8")
                    app.edit_message_media(chat, d["msgs"][2], InputMediaDocument(
                        str(txt), caption=d.get("ct", "")))
                    d["k"] = keywords(d["t"] + " " + text)
                    d["tt"] = 1
                m4a = WORK / f"{name}.m4a"
                audio.rename(m4a)
                app.edit_message_media(chat, d["msgs"][1], InputMediaAudio(
                    str(m4a), caption=d.get("ca", ""), duration=d.get("d", 0),
                    title=d["t"][:60], performer="الشيخ علاء حامد"))
                d["ph"] = 0
            if not d.get("v3") or not d.get("wh"):  # «wh»: أُرسل بمقاس يوتيوب الصحيح
                light = light.rename(WORK / f"{name} 360.mp4")  # اسم الملف يظهر في تليجرام
                app.edit_message_media(chat, d["p"][1], InputMediaVideo(
                    str(light), caption=d.get("c3", ""), duration=d.get("d", 0),
                    supports_streaming=True, **vmeta(light)))
                d["v3"] = 1
            if video:
                video = video.rename(WORK / f"{name}.mp4")
                app.edit_message_media(chat, d["p"][0], InputMediaVideo(
                    str(video), caption=d.get("cv", ""), duration=d.get("d", 0),
                    supports_streaming=True, **vmeta(video)))
                d["vf"] = 1
            d["wh"] = 1
            write_index(st)
            save_state(st)
            push_state("مُلئ الفيديو: " + d["t"][:60])
        except Exception as e:  # noqa
            print("تعذّر ملء:", vid, e)
        finally:
            subprocess.run(["rm", "-rf", str(WORK)])
            time.sleep(5)


def main():
    chat = os.environ["TAFREEGH_CHAT"]
    chat = int(chat) if chat.lstrip("-").isdigit() else chat
    st = load_state()
    if not st.get("reset_failed_2"):  # أخطاء أيام الحظر لا تُغيّر الترتيب
        st["failed"] = {}
        st["reset_failed_2"] = 1
    if os.environ.get("FILL") == "1":
        app = tg_client()
        app.start()
        try:
            fill(app, chat, st, faqieh_map())
        finally:
            app.stop()
        return
    # درسان نزلا قبل وقتهما: تبقى رسائلهما الأولى، ويُرسلان مرة ثانية في مكانهما من الدورة
    for v in ("VuCDORlNh9Q", "NCnzLjLEXCA"):
        if v in st["done"] and v not in st.setdefault("early", {}):
            st["early"][v] = st["done"].pop(v)
    refresh_courses(st)
    save_state(st)
    vids = all_videos()
    if vids:
        st["vids"] = vids
    else:
        vids = st.get("vids", [])
    pods = podcast_items()
    fqm = faqieh_map()
    if USER_SESSION:
        _YT_DEAD[0] = not yt_ok_now()
        print("يوتيوب:", "محظور، فالتنزيل من بوت التنزيل" if _YT_DEAD[0] else "يعمل")
    yt_ok = True
    print(f"عدد فيديوهات القناة: {len(vids)} — المُرسَل: {len(st['done'])}")
    queue = pick_next(st, vids)
    if not queue:
        print("لا جديد.")
        return
    app = tg_client()
    app.start()
    fix_titles(app, chat, st, vids)  # ما نزل بالإنجليزي يُعدَّل إلى العربي
    fill(app, chat, st, fqm, limit=1)  # بالتناوب: درس قديم يُعدَّل، ثم درس جديد يُرسل، وهكذا
    sent = 0
    fails_in_row = 0
    try:
        for v in queue:
            if sent >= MAX_PER_RUN or time.time() - START > TIME_BUDGET:
                break
            vid = v["id"]
            print("بدء:", vid, v["title"])
            try:
                # المصدر: يوتيوب أولاً، ثم البودكاست (صوت)، وإلا أماكن «قريباً» لكل شيء
                video = light = audio = None
                info, mode, ftext = {}, "ph", ""
                if yt_ok:
                    try:
                        video, light, audio, info = download_best(vid)
                        mode = "yt"
                    except Exception as e:  # noqa
                        print("يوتيوب لا يسمح الآن:", e)
                        subprocess.run(["rm", "-rf", str(WORK)])
                        if _YT_DEAD[0] and USER_SESSION:
                            # بوت التنزيل لم يعطِ هذا الدرس: يُعاد في التشغيلين القادمين،
                            # فإن تكرّر أُرسل بأماكن «قريباً» حتى لا يقف الترتيب عنده
                            if st["failed"].get(vid, 0) < 2:
                                st["failed"][vid] = st["failed"].get(vid, 0) + 1
                                save_state(st)
                                print("بوت التنزيل لم يعطِ هذا الدرس الآن، يُعاد لاحقاً")
                                break
                            print("هذا الدرس وحده لا يُنزَّل من البوت:", vid)
                        elif not yt_ok_now():  # حُظرت ملفات الدخول كلها: لا صور «قريباً»، ويُعاد في التشغيل القادم
                            print("يوتيوب يحظر الآن: يتوقف الإرسال حتى يُجدَّد ملف الدخول")
                            break
                        else:
                            try:  # أعد المحاولة بملف الدخول الصالح
                                video, light, audio, info = download_best(vid)
                                mode = "yt"
                            except Exception as e2:  # noqa
                                print("هذا الدرس وحده لا يُنزَّل من يوتيوب:", e2)
                                subprocess.run(["rm", "-rf", str(WORK)])
                if mode == "ph" and vid in fqm and fq_same(fqm[vid], v["duration"]):  # موقع «فقيه»: الصوت والتفريغ بمعرّف يوتيوب نفسه
                    audio, ftext = faqieh_get(fqm[vid])
                    if audio or ftext:
                        mode = "fq"
                if mode == "ph":
                    pm = podcast_match(pods, v["title"], v["duration"])
                    if pm:
                        audio = download_pod(pm["u"])
                        mode = "pod"
                print("المصدر:", mode)
                WORK.mkdir(parents=True, exist_ok=True)
                title = (info.get("title") or v["title"]).strip()
                dur = int(info.get("duration") or v["duration"] or 0)
                text = ftext or (transcribe(audio) if audio else "")
                courses = course_list(st, vid)
                course_tags = [tag(c[0]) for c in courses]
                t_tags = topic_tags(title, text, dur)
                date = info.get("upload_date", "")
                cap_v = build_caption("🎬", title, dur, courses, t_tags, date)
                cap = build_caption("🎧", title, dur, courses, t_tags, date)
                name = safe_name(title)
                txt = WORK / f"{name}.txt"
                head = [title, "الشيخ علاء حامد"]
                head += [f"{c[0]}" + (f" — الدرس {c[1]} من {c[2]}" if c[1] else "") for c in courses]
                head += [f"المدة: {fmt_dur(dur)}",
                         "رابط الأصل: https://www.youtube.com/watch?v=" + vid,
                         "تفريغ آلي قد يقع فيه خطأ، والمرجع هو التسجيل.",
                         " ".join(course_tags + t_tags), "", "─" * 20, ""]
                hd = "\n".join(head)
                txt.write_text(hd + text + "\n", encoding="utf-8")
                m4a = WORK / f"{name}.m4a"
                if audio:
                    audio.rename(m4a)
                cap_t = f"📝 تفريغ: {title}\n" + " ".join(course_tags + t_tags)[:900]
                cap360 = cap_v.replace("🎬", "🎬 360 |", 1)
                # 1) الفيديو 1080  2) الفيديو 360  3) الصوتية  4) التفريغ — كلها معاً
                if video:
                    m1 = app.send_video(chat, str(video), caption=cap_v, duration=dur,
                                        supports_streaming=True, file_name=f"{name}.mp4",
                                        **vmeta(video))
                else:  # لا 1080 الآن: صورة «قريباً» تُستبدل بالفيديو لاحقاً
                    m1 = app.send_photo(chat, "assets/ph1080.jpg", caption=cap_v)
                if light:
                    m2 = app.send_video(chat, str(light), caption=cap360, duration=dur,
                                        supports_streaming=True, file_name=f"{name} 360.mp4",
                                        **vmeta(light))
                else:
                    m2 = app.send_photo(chat, "assets/ph360.jpg", caption=cap360)
                # 3) الصوتية  4) التفريغ — وما لم يوجد بعدُ مكانه صورة «قريباً» تُملأ لاحقاً
                if audio:
                    m3 = app.send_audio(chat, str(m4a), caption=cap, duration=dur,
                                        title=title[:60], performer="الشيخ علاء حامد",
                                        file_name=f"{name}.m4a")
                else:
                    m3 = app.send_photo(chat, "assets/ph_audio.jpg", caption=cap)
                if text:
                    m4 = app.send_document(chat, str(txt), caption=cap_t, file_name=f"{name}.txt")
                else:
                    m4 = app.send_photo(chat, "assets/ph_txt.jpg", caption=cap_t)
                light_id = 0
                m1 = type("M", (), {"id": m1.id})
                m2_id = m2.id
                m2 = m3
                m3 = m4
                cname = " — ".join(f"{c[0]} (الدرس {c[1]})" if c[1] else c[0] for c in courses)
                st["done"][vid] = {"t": title, "msgs": [m1.id, m2.id, m3.id], "l": light_id,
                                   "c": cname, "g": course_tags + t_tags, "d": dur,
                                   "k": keywords(title + " " + text),
                                   "p": [m1.id, m2_id], "vf": 1 if video else 0, "v3": 1 if light else 0,
                                   "ph": 0 if audio else 1, "tt": 1 if text else 0, "wh": 1, "src": mode, "cv": cap_v, "c3": cap360,
                                   "ca": cap, "ct": cap_t, **({} if audio else {"hd": hd})}
                write_index(st)
                st["failed"].pop(vid, None)
                sent += 1
                fails_in_row = 0
                save_state(st)
                push_state("أُرسل: " + title[:60])
            except Exception as e:  # noqa
                print("خطأ:", vid, e)
                st["failed"][vid] = st["failed"].get(vid, 0) + 1
                fails_in_row += 1
                if fails_in_row >= 3:
                    print("توقف: ثلاثة أخطاء متتالية (غالباً حظر يوتيوب). جدّد ملف الكوكيز.")
                    break
            finally:
                save_state(st)
                subprocess.run(["rm", "-rf", str(WORK)])
                time.sleep(12)  # لا نُكثر الرسائل على تليجرام
            fill(app, chat, st, fqm, limit=1)  # ثم يُعدَّل درس قديم مكانه
        fill(app, chat, st, fqm)  # ما بقي من الوقت يُكمَل به تعديل القديمة
    finally:
        app.stop()


if __name__ == "__main__":
    sys.exit(main())
