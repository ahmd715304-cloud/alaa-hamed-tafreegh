// بوت دروس الشيخ علاء حامد: يكتب المتابع طلبه، فيختار له الذكاء الاصطناعي
// الدروس المناسبة من القناة ويرسل الصوتية، وتحتها أزرار الفيديو 360 / 1080 والتفريغ.

const INDEX_URL = "https://raw.githubusercontent.com/www774475437-svg/alaa-hamed-tafreegh/main/index.json";
let CACHE = { at: 0, data: null };

async function index(env) {
  if (CACHE.data && Date.now() - CACHE.at < 10 * 60 * 1000) return CACHE.data;
  const r = await fetch((env.INDEX_URL || INDEX_URL) + "?t=" + Date.now(), { cf: { cacheTtl: 300 } });
  if (r.ok) CACHE = { at: Date.now(), data: await r.json() };
  return CACHE.data || { items: [] };
}

const tg = (env, method, body) =>
  fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
  }).then(r => r.json()).catch(() => ({}));

function norm(s) {
  return (s || "").replace(/[ً-ْـ]/g, "").replace(/[أإآ]/g, "ا")
    .replace(/ة/g, "ه").replace(/ى/g, "ي").toLowerCase();
}
const STOP = new Set("في من على الى عن مع هذا هذه ذلك الذي التي انا انت هو هي ان او ثم لا ما لم قد كل اي اذا لو عند اريد عايز ابغى ابي درس دروس عن حول لي عندي علي كثير كثيره حاليا الشيخ ممكن هل يا السلام عليكم ورحمه الله وبركاته".split(" "));

function terms(q) {
  return norm(q).split(/[^ء-ي0-9a-z]+/).filter(w => w.length >= 2 && !STOP.has(w))
    .map(w => (w.startsWith("ال") && w.length > 4 ? w.slice(2) : w))
    .map(w => (w.startsWith("و") && w.length > 4 ? w.slice(1) : w));
}

function score(item, ts) {
  const t = norm(item.t), c = norm(item.c), g = norm((item.g || []).join(" ")), k = (item.k || []).map(norm);
  let s = 0;
  for (const w of ts) {
    const stem = w.length > 4 ? w.slice(0, w.length - 1) : w;
    if (t.includes(stem)) s += 6;
    if (c.includes(stem)) s += 3;
    if (g.includes(stem)) s += 3;
    const i = k.findIndex(x => x.includes(stem));
    if (i >= 0) s += 3 - Math.min(2, i / 15);
  }
  return s;
}

async function choose(env, q, cands) {
  const list = cands.map((it, i) => `${i + 1}. ${it.t}${it.c ? " | " + it.c : ""} | ${(it.g || []).join(" ")} | ${(it.k || []).slice(0, 15).join("، ")}`).join("\n");
  const sys = "أنت مساعد لقناة دروس الشيخ علاء حامد. مهمتك اختيار أنسب الدروس من القائمة فقط لطلب السائل، " +
    "دون فتوى ولا كلام في الأحكام من عندك. أجب بصيغة JSON فقط: {\"pick\":[أرقام حتى 3],\"msg\":\"جملة ترحيب قصيرة لطيفة بالعربية تقدّم الدروس\"}";
  for (const model of ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct"]) {
    try {
      const out = await env.AI.run(model, { messages: [{ role: "system", content: sys },
        { role: "user", content: `طلب السائل: ${q}\n\nالدروس:\n${list}` }], max_tokens: 200 });
      const m = String(out.response || "").match(/\{[\s\S]*\}/);
      if (!m) continue;
      const j = JSON.parse(m[0]);
      const pick = (j.pick || []).map(n => cands[n - 1]).filter(Boolean).slice(0, 3);
      if (pick.length) return { pick, msg: String(j.msg || "").slice(0, 300) };
    } catch (e) {}
  }
  return { pick: cands.slice(0, 3), msg: "" };
}

function buttons(it) {
  const row = [];
  if (it.l) row.push({ text: "🎬 فيديو 360", callback_data: "l:" + it.y });
  if (it.v) row.push({ text: "🎬 فيديو 1080", callback_data: "v:" + it.y });
  const r2 = it.x ? [{ text: "📄 التفريغ", callback_data: "x:" + it.y }] : [];
  return { inline_keyboard: [row, r2].filter(r => r.length) };
}

async function onText(env, chatId, text) {
  if (/^\/(start|menu)/.test(text) || text === "📚 تصفّح الدروس") return home(env, chatId);
  const db = await index(env);
  const ts = terms(text);
  const ranked = db.items.map(it => [score(it, ts), it]).filter(x => x[0] > 0)
    .sort((a, b) => b[0] - a[0]).slice(0, 25).map(x => x[1]);
  if (!ranked.length) {
    return tg(env, "sendMessage", { chat_id: chatId, text:
      "لم أجد درساً قريباً من طلبك في الدروس المفرّغة حتى الآن. جرّب كلمات أخرى، أو تصفّح الدروس بنفسك 👇\nوالدروس تُضاف كل يوم إن شاء الله.",
      reply_markup: { inline_keyboard: [[{ text: "📚 تصفّح الدروس", callback_data: "H:0" }]] } });
  }
  await tg(env, "sendChatAction", { chat_id: chatId, action: "upload_voice" });
  const { pick, msg } = await choose(env, text, ranked);
  await tg(env, "sendMessage", { chat_id: chatId, text: msg || "هذه أقرب دروس الشيخ لطلبك 🌿" });
  for (const it of pick) {
    await tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.chat, message_id: it.a,
      reply_markup: buttons(it) });
  }
}

const MENU_KB = { keyboard: [[{ text: "📚 تصفّح الدروس" }]], resize_keyboard: true, is_persistent: true,
  input_field_placeholder: "🔎 اكتب ما تبحث عنه… (بحث بالذكاء الاصطناعي)" };

async function home(env, chatId, editId) {
  const db = await index(env);
  const text = "السلام عليكم ورحمة الله 🌿\n\n🔎 *ابحث بالذكاء الاصطناعي:* اكتب ما تريد في الأسفل، مثل:\n" +
    "«أريد درساً في الخشوع» أو «عليّ صلوات فائتة كثيرة»\nفيرسل لك أنسب دروس الشيخ علاء حامد صوتياً، " +
    "وتحت كل درس: فيديو 360 أو 1080 أو التفريغ.\n\n📚 *أو تصفّح بنفسك:*";
  const single = db.items.filter(x => x.ci < 0).length;
  const kb = { inline_keyboard: [[{ text: `🎓 الدورات (${(db.courses || []).length})`, callback_data: "C:0" }],
    [{ text: "🏷 الأقسام (فقه، عقيدة، تزكية، ردود، وغيرها)", callback_data: "T:0" }],
    [{ text: `🎤 المحاضرات والدروس المنفردة (${single})`, callback_data: "S:0" }]] };
  if (editId) return tg(env, "editMessageText", { chat_id: chatId, message_id: editId, text, parse_mode: "Markdown", reply_markup: kb });
  await tg(env, "sendMessage", { chat_id: chatId, text: "أهلاً بك 🌿", reply_markup: MENU_KB });
  return tg(env, "sendMessage", { chat_id: chatId, text, parse_mode: "Markdown", reply_markup: kb });
}

function pager(list, page, size, mk, prefix, back) {
  const pages = Math.max(1, Math.ceil(list.length / size));
  page = Math.min(Math.max(0, page), pages - 1);
  const rows = list.slice(page * size, page * size + size).map(x => [mk(x)]);
  const nav = [];
  if (page > 0) nav.push({ text: "→ السابق", callback_data: `${prefix}:${page - 1}` });
  if (pages > 1) nav.push({ text: `${page + 1} / ${pages}`, callback_data: "noop" });
  if (page < pages - 1) nav.push({ text: "التالي ←", callback_data: `${prefix}:${page + 1}` });
  if (nav.length) rows.push(nav);
  rows.push([{ text: "⬅️ رجوع", callback_data: back }]);
  return { inline_keyboard: rows };
}

// الأقسام: كل درس يدخل في كل قسم يناسبه (من عنوانه وهاشتاجاته وكلماته)، ويُحسب تلقائياً لكل درس جديد
const SECTIONS = [
  ["العقيدة والتوحيد", "عقيده توحيد شرك ايمان اسماء صفات قدر"],
  ["الفقه", "فقه حكم يجوز حلال حرام"],
  ["الصلاة", "صلاه صلوات خشوع مسجد وضوء"],
  ["الطهارة", "طهاره وضوء غسل تيمم نجاسه"],
  ["الصيام ورمضان", "صيام صوم رمضان افطار سحور اعتكاف"],
  ["الزكاة والصدقة", "زكاه صدقه انفاق"],
  ["الحج والعمرة", "حج عمره"],
  ["المعاملات والمال", "بيع بيوع ربا مال تجاره دين قرض"],
  ["التزكية وأعمال القلوب", "تزكيه نفس قلب اخلاص صبر شكر توكل رياء كبر حسد"],
  ["الرقائق والمواعظ", "رقائق موعظه بكاء خوف رجاء"],
  ["التوبة والذنوب", "توبه ذنب ذنوب معصيه معاصي استغفار"],
  ["الموت والآخرة", "موت قبر اخره قيامه جنه نار حساب"],
  ["القرآن والتفسير", "قران تفسير سوره ايه تدبر"],
  ["الحديث والسنة", "حديث سنه بخاري مسلم"],
  ["السيرة النبوية", "سيره غزوه هجره نبي"],
  ["الأنبياء والصحابة", "انبياء نبي صحابه صحابي موسي يوسف ابراهيم نوح"],
  ["الأذكار والدعاء", "ذكر اذكار دعاء"],
  ["الأخلاق والآداب", "اخلاق خلق ادب اداب بر صدق امانه لسان غيبه"],
  ["الأسرة والزواج", "زواج زوج زوجه طلاق بيت اسره"],
  ["تربية الأبناء", "تربيه ابناء اولاد اطفال"],
  ["الشباب", "شباب شاب مراهق"],
  ["المرأة", "مراه نساء بنات حجاب"],
  ["الردود والشبهات", "رد شبهه شبهات الحاد ملحد نصاري علمانيه نسويه"],
  ["نصائح وتوجيهات", "نصيحه نصائح احذر"],
  ["قصص", "قصه قصص"],
  ["مقاطع قصيرة", "مقاطع_قصيره"],
].map(([name, words]) => [name, words.split(" ")]);

function inSection(it, sec) {
  const hay = norm(it.t + " " + (it.g || []).join(" ") + " " + (it.k || []).slice(0, 20).join(" "));
  return sec[1].some(w => hay.includes(w));
}

const short = (t, n = 55) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

async function browse(env, chatId, msgId, data) {
  const db = await index(env);
  const p = data.split(":");
  const edit = (text, kb) => tg(env, "editMessageText", { chat_id: chatId, message_id: msgId, text, reply_markup: kb });
  if (p[0] === "H") return home(env, chatId, msgId);
  if (p[0] === "C") {   // قائمة الدورات
    const list = db.courses || [];
    return edit("🎓 دورات الشيخ علاء حامد — اختر دورة:", pager(list, +p[1], 8,
      c => ({ text: `📂 ${short(c.name)} (${db.items.filter(x => x.ci === c.i).length})`, callback_data: `L:${c.i}:0` }), "C", "H:0"));
  }
  if (p[0] === "L") {   // دروس دورة بالترتيب
    const ci = +p[1], c = (db.courses || []).find(x => x.i === ci);
    const list = db.items.filter(x => x.ci === ci).sort((a, b) => a.n - b.n);
    return edit(`📂 ${c ? c.name : "الدورة"}\nاختر الدرس:`, pager(list, +p[2], 10,
      it => ({ text: short(`${it.n ? "الدرس " + it.n + " — " : ""}${it.t}`), callback_data: "A:" + it.y }), `L:${ci}`, "C:0"));
  }
  if (p[0] === "T") {   // الأقسام
    const list = SECTIONS.map((sec, i) => ({ t: sec[0], i, n: db.items.filter(x => inSection(x, sec)).length })).filter(x => x.n);
    return edit("🏷 أقسام الدروس — اختر قسماً:", pager(list, +p[1], 14,
      x => ({ text: `${x.t} (${x.n})`, callback_data: `G:${x.i}:0` }), "T", "H:0"));
  }
  if (p[0] === "G") {   // دروس قسم
    const sec = SECTIONS[+p[1]];
    const list = db.items.filter(x => inSection(x, sec)).reverse();
    return edit(`🏷 ${sec[0]} — اختر الدرس:`, pager(list, +p[2], 10,
      it => ({ text: "🎧 " + short(it.t), callback_data: "A:" + it.y }), `G:${p[1]}`, "T:0"));
  }
  if (p[0] === "S") {   // المحاضرات المنفردة، الأحدث أولاً
    const list = db.items.filter(x => x.ci < 0).reverse();
    return edit("🎤 المحاضرات والدروس المنفردة — اختر:", pager(list, +p[1], 10,
      it => ({ text: "🎧 " + short(it.t), callback_data: "A:" + it.y }), "S", "H:0"));
  }
}

async function onButton(env, cb) {
  const data = String(cb.data || "");
  if (data === "noop") return tg(env, "answerCallbackQuery", { callback_query_id: cb.id });
  if (/^[HCLSTG]:/.test(data)) {
    await tg(env, "answerCallbackQuery", { callback_query_id: cb.id });
    return browse(env, cb.message.chat.id, cb.message.message_id, data);
  }
  const [kind, vid] = data.split(":");
  const db = await index(env);
  const it = db.items.find(x => x.y === vid);
  await tg(env, "answerCallbackQuery", { callback_query_id: cb.id, text: it ? "جارٍ الإرسال…" : "غير متاح" });
  if (!it) return;
  const chatId = cb.message.chat.id;
  if (kind === "A") return tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.chat, message_id: it.a, reply_markup: buttons(it) });
  if (kind === "l" && it.l) return tg(env, "copyMessage", { chat_id: chatId, from_chat_id: it.lc || db.store, message_id: it.l });
  if (kind === "v" && it.v) return tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.chat, message_id: it.v });
  if (kind === "x" && it.x) return tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.chat, message_id: it.x });
}

async function secretOf(token) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("whk:" + token));
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const secret = await secretOf(env.BOT_TOKEN);
    if (url.pathname === "/setup") {           // يربط البوت بهذا العامل (مرة واحدة)
      if (url.searchParams.get("k") !== secret.slice(0, 16)) return new Response("no", { status: 403 });
      const r = await tg(env, "setWebhook", { url: url.origin + "/hook", secret_token: secret,
        allowed_updates: ["message", "callback_query"], drop_pending_updates: true });
      return Response.json(r);
    }
    if (url.pathname !== "/hook" || req.method !== "POST") return new Response("ok");
    if (req.headers.get("x-telegram-bot-api-secret-token") !== secret) return new Response("no", { status: 403 });
    const u = await req.json();
    const job = (async () => {
      if (u.callback_query) return onButton(env, u.callback_query);
      const m = u.message;
      if (m && m.chat && m.chat.type === "private" && m.text) return onText(env, m.chat.id, m.text.slice(0, 500));
    })();
    ctx.waitUntil(job.catch(() => {}));
    return new Response("ok");
  },
};
