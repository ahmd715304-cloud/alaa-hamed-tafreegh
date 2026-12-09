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
from pathlib import Path

CHANNEL_URL = "https://www.youtube.com/@3laahamed"
STATE_FILE = Path("state.json")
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
    "رقائق": ["القلب", "التوبة", "الموت", "الآخرة", "الجنة", "النار", "الخشوع", "رقائق", "البكاء"],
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
    found = found[:3]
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
    a = ["yt-dlp", "--no-warnings", "--ignore-errors"]
    if Path("cookies.txt").exists():
        a += ["--cookies", "cookies.txt"]
    return a


def list_json(url):
    out = subprocess.run(ytdlp_args() + ["--flat-playlist", "-J", url],
                         capture_output=True, text=True)
    if out.returncode != 0 and not out.stdout:
        print(out.stderr[-2000:])
        return {}
    return json.loads(out.stdout or "{}")


def refresh_courses(st):
    """الدورات = قوائم التشغيل في القناة. يُحدَّث مرة كل يوم."""
    if time.time() - st.get("courses_at", 0) < 86400 and st["courses"]:
        return
    data = list_json(CHANNEL_URL + "/playlists")
    courses = {}
    for pl in data.get("entries") or []:
        name = (pl.get("title") or "").strip()
        if not name or not pl.get("id"):
            continue
        items = list_json("https://www.youtube.com/playlist?list=" + pl["id"])
        for e in items.get("entries") or []:
            if e and e.get("id"):
                courses.setdefault(e["id"], [])
                if name not in courses[e["id"]]:
                    courses[e["id"]].append(name)
    if courses:
        st["courses"] = courses
        st["courses_at"] = time.time()


def all_videos():
    vids = []
    for tab in ("/videos", "/streams"):
        data = list_json(CHANNEL_URL + tab)
        for e in data.get("entries") or []:
            if e and e.get("id"):
                vids.append({"id": e["id"], "title": e.get("title") or "",
                             "duration": int(e.get("duration") or 0)})
    return vids  # الأحدث أولاً


def pick_next(st, vids):
    pending = [v for v in vids if v["id"] not in st["done"]
               and st["failed"].get(v["id"], 0) < 3]
    if not pending:
        return []
    # الجديد (آخر 15 فيديو) أولاً، ثم القديم من الأقدم إلى الأحدث
    newest = [v for v in vids[:15] if v in pending]
    rest = [v for v in reversed(pending) if v not in newest]
    return newest + rest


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
    lines = []
    for s in segs:
        m, sec = divmod(int(s.start), 60)
        h, m = divmod(m, 60)
        stamp = f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"
        lines.append(f"[{stamp}] {s.text.strip()}")
    return "\n".join(lines)


def fmt_dur(sec):
    h, r = divmod(int(sec), 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def safe_name(title):
    n = re.sub(r'[\\/:*?"<>|#&\']+', " ", title).strip()
    return (n[:90] or "تفريغ").strip()


# ---------- تليجرام (الطريقة القوية: حتى 2 غيغابايت) ----------
def tg_client():
    from pyrogram import Client
    return Client("tafreegh", api_id=int(os.environ["TG_API_ID"]),
                  api_hash=os.environ["TG_API_HASH"],
                  bot_token=os.environ["TAFREEGH_BOT_TOKEN"], in_memory=True)


def build_caption(title, dur, course_tags, t_tags, date):
    tags = " ".join([t for t in course_tags + t_tags + ["#الشيخ_علاء_حامد"] if t])
    parts = [f"🎙 {title}", f"⏱ المدة: {fmt_dur(dur)}"]
    if date:
        parts.append(f"📅 {date[:4]}/{date[4:6]}/{date[6:]}")
    parts.append(tags)
    return "\n".join(parts)[:1000]


def main():
    chat = os.environ["TAFREEGH_CHAT"]
    chat = int(chat) if chat.lstrip("-").isdigit() else chat
    st = load_state()
    refresh_courses(st)
    save_state(st)
    vids = all_videos()
    print(f"عدد فيديوهات القناة: {len(vids)} — المُرسَل: {len(st['done'])}")
    queue = pick_next(st, vids)
    if not queue:
        print("لا جديد.")
        return
    app = tg_client()
    app.start()
    sent = 0
    try:
        for v in queue:
            if sent >= MAX_PER_RUN or time.time() - START > TIME_BUDGET:
                break
            vid = v["id"]
            print("بدء:", vid, v["title"])
            try:
                video, audio, info = download(vid)
                title = (info.get("title") or v["title"]).strip()
                dur = int(info.get("duration") or v["duration"] or 0)
                text = transcribe(audio)
                course_tags = [tag(c) for c in st["courses"].get(vid, [])]
                t_tags = topic_tags(title, text, dur)
                cap = build_caption(title, dur, course_tags, t_tags, info.get("upload_date", ""))
                name = safe_name(title)
                txt = WORK / f"{name}.txt"
                txt.write_text(f"{title}\nالشيخ علاء حامد\nالمدة: {fmt_dur(dur)}\n"
                               f"{' '.join(course_tags + t_tags)}\n\n{text}\n", encoding="utf-8")
                m4a = WORK / f"{name}.m4a"
                audio.rename(m4a)
                # 1) الفيديو
                m1 = app.send_video(chat, str(video), caption=cap, duration=dur,
                                    supports_streaming=True, file_name=f"{name}.mp4")
                # 2) الصوتية تحته
                m2 = app.send_audio(chat, str(m4a), caption=cap, duration=dur,
                                    title=title[:60], performer="الشيخ علاء حامد",
                                    file_name=f"{name}.m4a")
                # 3) التفريغ تحتها
                m3 = app.send_document(chat, str(txt), caption=f"📝 تفريغ: {title}\n"
                                       + " ".join(course_tags + t_tags)[:900],
                                       file_name=f"{name}.txt")
                st["done"][vid] = {"t": title, "msgs": [m1.id, m2.id, m3.id]}
                st["failed"].pop(vid, None)
                sent += 1
            except Exception as e:  # noqa
                print("خطأ:", vid, e)
                st["failed"][vid] = st["failed"].get(vid, 0) + 1
            finally:
                save_state(st)
                subprocess.run(["rm", "-rf", str(WORK)])
                time.sleep(5)
    finally:
        app.stop()


if __name__ == "__main__":
    sys.exit(main())
