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


def download_best(vid):
    """1080 إن أمكن (ومعه نسخة 360)، وإلا 360 وحدها، ويبقى مكان 1080 صورةً حتى يُملأ لاحقاً."""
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
    if r.returncode != 0 or not light.exists():
        raise RuntimeError("تعذّر تنزيل الفيديو ولو بجودة 360")
    info = json.loads((WORK / "video360.info.json").read_text(encoding="utf-8"))
    audio = WORK / "audio.m4a"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(light),
                    "-vn", "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
    return None, light, audio, info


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
                  bot_token=os.environ["TAFREEGH_BOT_TOKEN"], in_memory=True)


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


def fill(app, chat, st):
    from pyrogram.types import InputMediaVideo
    todo = [(vid, d) for vid, d in st["done"].items() if d.get("p") and not d.get("vf")]
    print("أماكن فيديو تنتظر الملء:", len(todo))
    for vid, d in todo:
        if time.time() - START > TIME_BUDGET:
            break
        try:
            video, light, audio, info = download_best(vid)
            name = safe_name(d["t"])
            if not d.get("v3"):
                app.edit_message_media(chat, d["p"][1], InputMediaVideo(
                    str(light), caption=d.get("c3", ""), duration=d.get("d", 0),
                    supports_streaming=True, file_name=f"{name} 360.mp4"))
                d["v3"] = 1
            if video:
                app.edit_message_media(chat, d["p"][0], InputMediaVideo(
                    str(video), caption=d.get("cv", ""), duration=d.get("d", 0),
                    supports_streaming=True, file_name=f"{name}.mp4"))
                d["vf"] = 1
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
    if os.environ.get("FILL") == "1":
        app = tg_client()
        app.start()
        try:
            fill(app, chat, st)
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
    print(f"عدد فيديوهات القناة: {len(vids)} — المُرسَل: {len(st['done'])}")
    queue = pick_next(st, vids)
    if not queue:
        print("لا جديد.")
        return
    app = tg_client()
    app.start()
    fill(app, chat, st)  # الدروس القديمة: يُملأ مكان الفيديو أولاً
    sent = 0
    fails_in_row = 0
    try:
        for v in queue:
            if sent >= MAX_PER_RUN or time.time() - START > TIME_BUDGET:
                break
            vid = v["id"]
            print("بدء:", vid, v["title"])
            try:
                video, light, audio, info = download_best(vid)
                title = (info.get("title") or v["title"]).strip()
                dur = int(info.get("duration") or v["duration"] or 0)
                text = transcribe(audio)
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
                txt.write_text("\n".join(head) + text + "\n", encoding="utf-8")
                m4a = WORK / f"{name}.m4a"
                audio.rename(m4a)
                cap360 = cap_v.replace("🎬", "🎬 360 |", 1)
                # 1) الفيديو 1080  2) الفيديو 360  3) الصوتية  4) التفريغ — كلها معاً
                if video:
                    m1 = app.send_video(chat, str(video), caption=cap_v, duration=dur,
                                        supports_streaming=True, file_name=f"{name}.mp4")
                else:  # لا 1080 الآن: صورة «قريباً» تُستبدل بالفيديو لاحقاً
                    m1 = app.send_photo(chat, "assets/ph1080.jpg", caption=cap_v)
                m2 = app.send_video(chat, str(light), caption=cap360, duration=dur,
                                    supports_streaming=True, file_name=f"{name} 360.mp4")
                # 3) الصوتية
                m3 = app.send_audio(chat, str(m4a), caption=cap, duration=dur,
                                    title=title[:60], performer="الشيخ علاء حامد",
                                    file_name=f"{name}.m4a")
                # 4) التفريغ
                m4 = app.send_document(chat, str(txt), caption=f"📝 تفريغ: {title}\n"
                                       + " ".join(course_tags + t_tags)[:900],
                                       file_name=f"{name}.txt")
                light_id = 0
                m1 = type("M", (), {"id": m1.id})
                m2_id = m2.id
                m2 = m3
                m3 = m4
                cname = " — ".join(f"{c[0]} (الدرس {c[1]})" if c[1] else c[0] for c in courses)
                st["done"][vid] = {"t": title, "msgs": [m1.id, m2.id, m3.id], "l": light_id,
                                   "c": cname, "g": course_tags + t_tags, "d": dur,
                                   "k": keywords(title + " " + text),
                                   "p": [m1.id, m2_id], "vf": 1 if video else 0, "v3": 1, "cv": cap_v, "c3": cap360}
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
                time.sleep(5)
    finally:
        app.stop()


if __name__ == "__main__":
    sys.exit(main())
