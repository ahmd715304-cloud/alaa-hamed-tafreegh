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
  if (/^\/start/.test(text)) {
    return tg(env, "sendMessage", { chat_id: chatId, text:
      "السلام عليكم ورحمة الله 🌿\nاكتب ما تبحث عنه، مثل: «أريد درساً في الخشوع» أو «عليّ صلوات فائتة كثيرة»، " +
      "وأرسل لك أنسب دروس الشيخ علاء حامد صوتياً، وتحت كل درس تختار الفيديو 360 أو 1080 أو التفريغ." });
  }
  const db = await index(env);
  const ts = terms(text);
  const ranked = db.items.map(it => [score(it, ts), it]).filter(x => x[0] > 0)
    .sort((a, b) => b[0] - a[0]).slice(0, 25).map(x => x[1]);
  if (!ranked.length) {
    return tg(env, "sendMessage", { chat_id: chatId, text:
      "لم أجد درساً قريباً من طلبك في الدروس المفرّغة حتى الآن. جرّب كلمات أخرى، والدروس تُضاف كل يوم إن شاء الله." });
  }
  await tg(env, "sendChatAction", { chat_id: chatId, action: "upload_voice" });
  const { pick, msg } = await choose(env, text, ranked);
  if (msg) await tg(env, "sendMessage", { chat_id: chatId, text: msg });
  for (const it of pick) {
    await tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.chat, message_id: it.a,
      reply_markup: buttons(it) });
  }
}

async function onButton(env, cb) {
  const [kind, vid] = String(cb.data || "").split(":");
  const db = await index(env);
  const it = db.items.find(x => x.y === vid);
  await tg(env, "answerCallbackQuery", { callback_query_id: cb.id, text: it ? "جارٍ الإرسال…" : "غير متاح" });
  if (!it) return;
  const chatId = cb.message.chat.id;
  if (kind === "l" && it.l) return tg(env, "copyMessage", { chat_id: chatId, from_chat_id: db.store, message_id: it.l });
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
