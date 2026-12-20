'use strict';

const http = require('node:http');
const { buildPlan, todayISO } = require('./plan.js');
const { SYSTEM_PROMPT, PLAN_SCHEMA } = require('./prompts.js');

const PORT = Number(process.env.PORT || 8080);
const API_KEY = process.env.GEMINI_API_KEY || '';
const MODELS = (process.env.GEMINI_MODEL || 'gemini-2.5-flash,gemini-2.5-flash-lite')
  .split(',').map(function (s) { return s.trim(); }).filter(Boolean);
const ORIGINS = (process.env.ALLOWED_ORIGINS || 'https://ahmed0-ship-it.github.io,http://localhost:8080')
  .split(',').map(function (s) { return s.trim(); }).filter(Boolean);
const DAILY_CAP = Number(process.env.DAILY_CAP || 300);
const PROVIDER = (process.env.AI_PROVIDER || (API_KEY.indexOf('gsk_') === 0 ? 'groq' : 'gemini')).toLowerCase();
const GROQ_MODEL = process.env.GROQ_MODEL || 'llama-3.3-70b-versatile';
const GROQ_MODELS = (process.env.GROQ_MODEL || 'llama-3.3-70b-versatile,openai/gpt-oss-120b')
  .split(',').map(function (s) { return s.trim(); }).filter(Boolean);
const PER_IP_HOURLY = Number(process.env.PER_IP_HOURLY || 30);
/* أنواع الموديلات اللي الواجهة بتعرضها (fast / smart / newest / groq) — كل نوع ليه موديل على Groq */
const MODEL_MAP = {
  fast: process.env.GROQ_MODEL_FAST || 'openai/gpt-oss-20b',
  smart: process.env.GROQ_MODEL_SMART || 'openai/gpt-oss-120b',
  newest: process.env.GROQ_MODEL_NEWEST || 'qwen/qwen3.8-27b',
  groq: process.env.GROQ_MODEL_GROQ || 'openai/gpt-oss-120b'
};

const usage = { day: todayISO(), count: 0 };
const ipHits = new Map();

function bumpUsage() {
  const t = todayISO();
  if (usage.day !== t) { usage.day = t; usage.count = 0; }
  usage.count++;
}

function ipAllowed(ip) {
  const now = Date.now();
  const rec = ipHits.get(ip) || { start: now, n: 0 };
  if (now - rec.start > 3600000) { rec.start = now; rec.n = 0; }
  rec.n++;
  ipHits.set(ip, rec);
  if (ipHits.size > 5000) ipHits.clear();
  return rec.n <= PER_IP_HOURLY;
}

function cors(res, origin) {
  const ok = origin && ORIGINS.some(function (o) { return o === '*' || o === origin; });
  res.setHeader('Access-Control-Allow-Origin', ok ? origin : (ORIGINS[0] || ''));
  res.setHeader('Vary', 'Origin');
  res.setHeader('Access-Control-Allow-Methods', 'POST, GET, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  res.setHeader('Access-Control-Max-Age', '86400');
}

function send(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(body);
}

function readBody(req, limit) {
  return new Promise(function (resolve, reject) {
    let size = 0;
    const chunks = [];
    req.on('data', function (c) {
      size += c.length;
      if (size > limit) { reject(new Error('too_large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', function () { resolve(Buffer.concat(chunks).toString('utf8')); });
    req.on('error', reject);
  });
}

function cleanMessages(input) {
  if (typeof input === 'string') input = [{ role: 'user', text: input }];
  const list = Array.isArray(input) ? input : [];
  return list
    .filter(function (m) { return m && typeof m.text === 'string' && m.text.trim(); })
    .slice(-10)
    .map(function (m) {
      const raw = m.text != null ? m.text : (m.content != null ? m.content : m.message);
      return {
        role: m.role === 'assistant' || m.role === 'model' ? 'model' : 'user',
        text: String(raw).slice(0, 1500)
      };
    });
}

async function gemini(messages, model) {
  const url = 'https://generativelanguage.googleapis.com/v1beta/models/' + encodeURIComponent(model) + ':generateContent';
  const body = {
    systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
    contents: messages.map(function (m) { return { role: m.role, parts: [{ text: m.text }] }; }),
    generationConfig: {
      temperature: 0.4,
      maxOutputTokens: 1400,
      responseMimeType: 'application/json',
      responseSchema: PLAN_SCHEMA
    }
  };
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-goog-api-key': API_KEY },
    body: JSON.stringify(body)
  });
  const text = await res.text();
  return { status: res.status, text: text };
}

async function groq(messages, model) {
  const sys = SYSTEM_PROMPT + '\n\nمهم: رجّع JSON بس بالشكل ده بالظبط: {"type":"chat"|"plan","reply":"نص الرد","plan":{"subjects":[{"name":"اسم المادة","count":عدد المحاضرات}],"endDate":"YYYY-MM-DD","weekdays":[0-6]}}. لو مش خطة، سيب plan بره أو null.';
  const body = {
    model: model,
    messages: [{ role: 'system', content: sys }].concat(messages.map(function (m) {
      return { role: m.role === 'model' ? 'assistant' : 'user', content: m.text };
    })),
    temperature: 0.4,
    max_tokens: 1200,
    response_format: { type: 'json_object' }
  };
  const res = await fetch('https://api.groq.com/openai/v1/chat/completions', {
    method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + API_KEY },
    body: JSON.stringify(body)
  });
  const text = await res.text();
  return { status: res.status, text: text };
}

function parseModelJson(raw) {
  try { return JSON.parse(raw); } catch (e) {}
  const m = /\{[\s\S]*\}/.exec(raw || '');
  if (m) { try { return JSON.parse(m[0]); } catch (e) {} }
  return null;
}

const server = http.createServer(async function (req, res) {
  const origin = req.headers.origin;
  cors(res, origin);

  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }

  if (req.method === 'GET' && (req.url === '/' || req.url === '/health')) {
    return send(res, 200, { ok: true, service: 'rafiq-ai', provider: PROVIDER, key: !!API_KEY, model: PROVIDER === 'groq' ? GROQ_MODELS[0] : MODELS[0], usedToday: usage.count, cap: DAILY_CAP });
  }

  if (req.method !== 'POST' || req.url !== '/chat') {
    return send(res, 404, { error: 'not_found' });
  }

  const ip = (req.headers['x-forwarded-for'] || '').split(',')[0].trim() || req.socket.remoteAddress || 'unknown';
  if (!ipAllowed(ip)) {
    return send(res, 429, { error: 'rate', reply: 'استنى شوية وبعدين ابعت تاني — في حد بيستخدم المساعد كتير من نفس الشبكة.' });
  }
  if (!API_KEY) {
    return send(res, 503, { error: 'no_key', reply: 'المساعد لسه بيتظبط. جرب تاني بعد شوية.' });
  }
  if (usage.count >= DAILY_CAP) {
    return send(res, 429, { error: 'cap', reply: 'المساعد وصل حده النهاردة. جرب تاني بكره إن شاء الله.' });
  }

  let payload;
  try {
    const raw = await readBody(req, 64000);
    payload = JSON.parse(raw || '{}');
  } catch (e) {
    return send(res, 400, { error: 'bad_body' });
  }

  const messages = cleanMessages(
    payload.messages != null ? payload.messages
      : (payload.message != null ? payload.message
        : (payload.prompt != null ? payload.prompt : payload.q))
  );
  if (!messages.length) return send(res, 400, { error: 'empty' });

  messages[0] = { role: 'user', text: 'النهاردة: ' + todayISO() + ' (توقيت القاهرة).\n\n' + messages[0].text };

  bumpUsage();

  let lastErr = null;
  const wantModel = String((payload && payload.model) || '').toLowerCase().trim();
  let MODEL_LIST = PROVIDER === 'groq' ? GROQ_MODELS : MODELS;
  if (PROVIDER === 'groq' && MODEL_MAP[wantModel]) {
    const picked = MODEL_MAP[wantModel];
    MODEL_LIST = [picked].concat(GROQ_MODELS.filter(function (m) { return m !== picked; }));
  }
  for (const model of MODEL_LIST) {
    let r;
    try {
      r = PROVIDER === 'groq' ? await groq(messages, model) : await gemini(messages, model);
    } catch (e) {
      lastErr = { status: 0, message: String(e && e.message || e) };
      continue;
    }
    if (r.status === 429) { lastErr = { status: 429 }; continue; }
    if (r.status !== 200) {
      lastErr = { status: r.status, message: String(r.text || '').slice(0, 300) };
      if (r.status === 403) break;
      continue;
    }
    let data;
    try { data = JSON.parse(r.text); } catch (e) { lastErr = { status: 502 }; continue; }
    let raw;
    if (PROVIDER === 'groq') {
      const ch = (data.choices || [])[0];
      raw = ch && ch.message && ch.message.content;
    } else {
      const cand = (data.candidates || [])[0];
      const part = cand && cand.content && (cand.content.parts || [])[0];
      raw = part && part.text;
    }
    const parsed = parseModelJson(raw);
    if (!parsed || !parsed.reply) { lastErr = { status: 502, message: 'bad_model_json' }; continue; }

    const out = { reply: String(parsed.reply).slice(0, 4000), plan: null };

    if (parsed.type === 'plan' && parsed.plan) {
      const built = buildPlan({
        subjects: parsed.plan.subjects,
        startDate: parsed.plan.startDate,
        endDate: parsed.plan.endDate,
        weekdays: parsed.plan.weekdays
      });
      if (built && built.ok) {
        out.plan = built;
      } else {
        out.reply += '\n\n(محتاج منك: المواد وكام محاضرة في كل مادة، والتاريخ اللي عايز تخلص فيه.)';
      }
    }
    return send(res, 200, out);
  }

  if (lastErr && (lastErr.status === 401 || lastErr.status === 403)) {
    return send(res, 502, { error: 'auth', reply: 'مفتاح المساعد محتاج تحديث من الإدارة. جرب تاني بعد شوية.' });
  }
  if (lastErr && lastErr.status === 429) {
    return send(res, 429, { error: 'quota', reply: 'المساعد مشغول دلوقتي (ضغط على الحد المجاني). جرب كمان دقيقة.' });
  }
  return send(res, 502, { error: 'upstream', reply: 'حصلت مشكلة عند المساعد. جرب تاني.' });
});

server.listen(PORT, function () {
  console.log('rafiq-ai listening on ' + PORT + ' models=' + MODELS.join(',') + ' key=' + (API_KEY ? 'set' : 'MISSING'));
});
