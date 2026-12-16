#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بوت البكالوريا — بوت تليجرام لطلبة البكالوريا المصرية.

بيشتغل بالـ long polling، ومحتاج Python 3.8+ وبس.
مفيش أي مكتبة خارجية: كل حاجة بـ urllib من المكتبة القياسية.
التشغيل:  python bot.py
"""

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data") if os.path.isdir(os.path.join(BASE_DIR, "data")) else BASE_DIR
FILES_DIR = os.path.join(BASE_DIR, "files") if os.path.isdir(os.path.join(BASE_DIR, "files")) else BASE_DIR
MANIFEST_PATH = os.path.join(BASE_DIR, "files_manifest.json")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
INBOX_PATH = os.path.join(DATA_DIR, "financial_inbox.json")

API_ROOT = "https://api.telegram.org/bot{token}/{method}"
FILE_ROOT = "https://api.telegram.org/file/bot{token}/{path}"

# الأقسام: المفتاح -> (اسم القسم، المجلد اللي بتروحله الملفات)
SECTIONS = {
    "schedules": ("📅 جداول", "schedules"),
    "books": ("📚 كتب المدرسة بالإجابات", "books"),
    "assessments": ("📋 المشاريع والتقييمات والواجبات", "assessments"),
    "misc": ("🗂 ملفات تانية", "misc"),
}

MAIN_MENU = [
    [("📅 جداول", "sec:schedules"), ("❓ أسئلة ومراجعات", "sec:questions")],
    [("🤲 أدعية المذاكرة", "sec:duas"), ("📋 المشاريع والتقييمات", "sec:projects")],
    [("📚 كتب المدرسة بالإجابات", "sec:books"), ("💰 الثقافة المالية", "sec:fin")],
]

MAX_TEXT = 3800  # تليجرام بيقبل 4096 حرف، بنسيب هامش


# --------------------------------------------------------------------------
# الإعدادات
# --------------------------------------------------------------------------
def load_config():
    """التوكن من متغير البيئة BOT_TOKEN، وإلا من config.json."""
    cfg = {"token": "", "admin_id": 0, "bot_name": "بوت البكالوريا"}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f) or {})
        except Exception as exc:  # إعدادات بايظة ما توقفش البوت
            print("تحذير: مش قادر أقرا config.json:", exc)
    env_token = os.environ.get("BOT_TOKEN", "").strip()
    if env_token:
        cfg["token"] = env_token
    env_admin = os.environ.get("ADMIN_ID", "").strip()
    if env_admin:
        try:
            cfg["admin_id"] = int(env_admin)
        except ValueError:
            pass
    return cfg


CONFIG = load_config()
TOKEN = str(CONFIG.get("token", "")).strip()
ADMIN_ID = int(CONFIG.get("admin_id") or 0)


def is_admin(user_id):
    return ADMIN_ID and int(user_id) == int(ADMIN_ID)


# --------------------------------------------------------------------------
# نداءات تليجرام
# --------------------------------------------------------------------------
def api(method, params=None, files=None, timeout=60):
    """نداء لـ Bot API. بيرجع (ok, result_or_error)."""
    url = API_ROOT.format(token=TOKEN, method=method)
    data = None
    headers = {}
    if files:
        boundary = "----bacbot" + hashlib.md5(str(time.time()).encode()).hexdigest()
        body = []
        for key, value in (params or {}).items():
            if value is None:
                continue
            body.append(("--" + boundary).encode())
            body.append(('Content-Disposition: form-data; name="%s"' % key).encode())
            body.append(b"")
            body.append(str(value).encode("utf-8"))
        for key, (filename, content) in files.items():
            body.append(("--" + boundary).encode())
            body.append(
                (
                    'Content-Disposition: form-data; name="%s"; filename="%s"'
                    % (key, filename)
                ).encode("utf-8")
            )
            body.append(b"Content-Type: application/octet-stream")
            body.append(b"")
            body.append(content)
        body.append(("--" + boundary + "--").encode())
        body.append(b"")
        data = b"\r\n".join(body)
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
    elif params:
        data = urllib.parse.urlencode(params).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"

    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("ok"):
            return True, payload.get("result")
        return False, payload.get("description", "خطأ غير معروف")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
            return False, payload.get("description", str(exc))
        except Exception:
            return False, "HTTP %s" % exc.code
    except Exception as exc:
        return False, str(exc)


def send(chat_id, text, keyboard=None, reply_to=None, parse_mode=None):
    params = {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}
    if reply_to:
        params["reply_to_message_id"] = reply_to
    if parse_mode:
        params["parse_mode"] = parse_mode
    if keyboard is not None:
        params["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
    return api("sendMessage", params)


def edit(chat_id, message_id, text, keyboard=None):
    params = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if keyboard is not None:
        params["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
    ok, _ = api("editMessageText", params)
    if not ok:  # لو الرسالة قديمة/مش قابلة للتعديل نبعت جديدة
        send(chat_id, text, keyboard)


def answer_cb(cb_id, text=None, alert=False):
    params = {"callback_query_id": cb_id}
    if text:
        params["text"] = text
        if alert:
            params["show_alert"] = "true"
    api("answerCallbackQuery", params)


def send_document(chat_id, path, caption=None, reply_to=None):
    full = path if os.path.isabs(path) else os.path.join(BASE_DIR, path)
    if not os.path.exists(full):
        return False, "الملف مش موجود على السيرفر: %s" % path
    with open(full, "rb") as f:
        content = f.read()
    filename = os.path.basename(full)
    params = {"chat_id": chat_id}
    if caption:
        params["caption"] = caption[:1000]
    if reply_to:
        params["reply_to_message_id"] = reply_to
    return api("sendDocument", params, files={"document": (filename, content)}, timeout=180)


def send_long(chat_id, text, keyboard=None):
    """لو النص طويل بنقسّمه على رسائل."""
    text = text or ""
    while len(text) > MAX_TEXT:
        cut = text.rfind("\n", 0, MAX_TEXT)
        if cut < 200:
            cut = MAX_TEXT
        send(chat_id, text[:cut])
        text = text[cut:].lstrip("\n")
    if text.strip():
        send(chat_id, text, keyboard)


# --------------------------------------------------------------------------
# البيانات
# --------------------------------------------------------------------------
_cache = {}


def load_json(path, default):
    """بيقرا JSON، وبيعيد القراءة لو الملف اتغير (عشان تعدّل وانت شغّال)."""
    if not os.path.exists(path):
        return default
    try:
        mtime = os.path.getmtime(path)
        cached = _cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        with open(path, "r", encoding="utf-8") as f:
            value = json.load(f)
        _cache[path] = (mtime, value)
        return value
    except Exception as exc:
        print("تحذير: مشكلة في قراءة %s: %s" % (path, exc))
        return default


def save_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    _cache.pop(path, None)


def duas():
    return load_json(os.path.join(DATA_DIR, "duas.json"), {"before": [], "after": [], "tips": []})


def questions():
    return load_json(os.path.join(DATA_DIR, "questions.json"), {"subjects": []})


def financial():
    return load_json(os.path.join(DATA_DIR, "financial.json"), {"bank": []})


def projects():
    return load_json(os.path.join(DATA_DIR, "projects.json"), {"items": [], "notes": ""})


def inbox():
    return load_json(INBOX_PATH, [])


def manifest():
    data = load_json(MANIFEST_PATH, {"files": []})
    if isinstance(data, list):
        data = {"files": data}
    data.setdefault("files", [])
    return data


def files_of(section):
    return [f for f in manifest()["files"] if f.get("section") == section]


def safe_name(name):
    name = os.path.basename(str(name)).strip()
    name = re.sub(r'[\\/:*?"<>|]+', "-", name)
    name = re.sub(r"\s+", " ", name).strip(". ")
    if not name:
        name = "file"
    return name[:80]


# --------------------------------------------------------------------------
# الكيبوردات
# --------------------------------------------------------------------------
def main_keyboard(user_id=None):
    rows = [[(label, data) for label, data in row] for row in MAIN_MENU]
    if user_id and is_admin(user_id):
        rows.append([("🛠 الإدارة", "sec:admin")])
    return rows


def back_row(target="menu"):
    return [("🏠 القائمة الرئيسية", target)]


def menu_text(user_id=None):
    text = (
        "أهلاً 👋\n"
        "ده بوت البكالوريا. اختار القسم اللي محتاجه:\n\n"
        "📅 جداول — جداول المذاكرة بصيغة PDF\n"
        "❓ أسئلة ومراجعات — أسئلة لكل مادة مع الإجابة\n"
        "🤲 أدعية المذاكرة — أدعية قبل وبعد المذاكرة\n"
        "📋 المشاريع والتقييمات — الواجبات والمواعيد\n"
        "📚 كتب المدرسة — الكتب بالإجابات\n"
        "💰 الثقافة المالية — بنك أسئلة + ابعت سؤالك"
    )
    if user_id and is_admin(user_id):
        text += "\n\nانت الأدمن: عندك زر 🛠 الإدارة، وأوامر /addfile و /inbox و /answer."
    return text


def show_menu(chat_id, message_id=None, user_id=None):
    if message_id:
        edit(chat_id, message_id, menu_text(user_id), main_keyboard(user_id))
    else:
        send(chat_id, menu_text(user_id), main_keyboard(user_id))


# --------------------------------------------------------------------------
# 📅 الجداول و📚 الكتب و🗂 الملفات
# --------------------------------------------------------------------------
def show_files(chat_id, message_id, section, user_id=None):
    title, folder = SECTIONS.get(section, ("🗂 ملفات", "misc"))
    items = files_of(section)
    if not items:
        text = (
            "%s\n\nمفيش ملفات هنا لسه.\n" % title
            + (
                "ارفع ملف من هنا: ابعت الأمر /addfile واختار القسم ده، وبعدها ابعت الـ PDF "
                "وكتب في وصف الملف العنوان اللي عايزه يظهر."
                if is_admin(user_id)
                else "الملفات هتظهر هنا أول ما تتضاف."
            )
        )
        return edit(chat_id, message_id, text, [back_row()])
    rows = []
    for idx, item in enumerate(items):
        label = item.get("title") or os.path.basename(item.get("path", "ملف"))
        if item.get("note"):
            label += " — " + item["note"]
        rows.append([(label[:60], "file:%s:%d" % (section, idx))])
    rows.append(back_row())
    edit(chat_id, message_id, title + "\n\nاختار الملف:", rows)


def send_manifest_file(chat_id, section, idx, user_id=None):
    items = files_of(section)
    if idx < 0 or idx >= len(items):
        send(chat_id, "الملف ده مش موجود خلاص. ارجع للقسم تاني.", [back_row("sec:%s" % section)])
        return
    item = items[idx]
    caption = item.get("title") or ""
    if item.get("note"):
        caption = (caption + "\n" + item["note"]).strip()
    ok, err = send_document(chat_id, item.get("path", ""), caption or None)
    if not ok:
        send(chat_id, "مش قادر أبعت الملف: %s" % err, [back_row("sec:%s" % section)])


# --------------------------------------------------------------------------
# ❓ الأسئلة والمراجعات
# --------------------------------------------------------------------------
def show_subjects(chat_id, message_id, user_id=None):
    data = questions()
    subjects = data.get("subjects", [])
    if not subjects:
        return edit(chat_id, message_id, "مفيش أسئلة مضافة لسه.", [back_row()])
    rows = []
    for idx, subj in enumerate(subjects):
        count = len(subj.get("items", []))
        rows.append([("%s (%d سؤال)" % (subj.get("name", "مادة"), count), "qsubj:%d:0" % idx)])
    rows.append(back_row())
    edit(chat_id, message_id, "❓ أسئلة ومراجعات\n\nاختار المادة:", rows)


def show_question(chat_id, message_id, subj_idx, q_idx, user_id=None):
    data = questions()
    subjects = data.get("subjects", [])
    if subj_idx < 0 or subj_idx >= len(subjects):
        return show_subjects(chat_id, message_id, user_id)
    subj = subjects[subj_idx]
    items = subj.get("items", [])
    name = subj.get("name", "مادة")
    if not items:
        return edit(chat_id, message_id, "%s: مفيش أسئلة لسه." % name, [back_row("sec:questions")])
    q_idx = max(0, min(q_idx, len(items) - 1))
    item = items[q_idx]
    text = "❓ %s — سؤال %d من %d\n\n%s" % (name, q_idx + 1, len(items), item.get("q", ""))
    rows = [[("👁 اعرض الإجابة", "qans:%d:%d" % (subj_idx, q_idx))]]
    nav = []
    if q_idx > 0:
        nav.append(("⬅️ السابق", "qsubj:%d:%d" % (subj_idx, q_idx - 1)))
    if q_idx < len(items) - 1:
        nav.append(("التالي ➡️", "qsubj:%d:%d" % (subj_idx, q_idx + 1)))
    if nav:
        rows.append(nav)
    rows.append([("🔙 المواد", "sec:questions")])
    edit(chat_id, message_id, text, rows)


def show_answer(chat_id, message_id, subj_idx, q_idx, user_id=None):
    data = questions()
    subjects = data.get("subjects", [])
    if subj_idx < 0 or subj_idx >= len(subjects):
        return show_subjects(chat_id, message_id, user_id)
    subj = subjects[subj_idx]
    items = subj.get("items", [])
    if q_idx < 0 or q_idx >= len(items):
        return show_question(chat_id, message_id, subj_idx, 0, user_id)
    item = items[q_idx]
    text = "✅ الإجابة — سؤال %d من %d\n\n%s" % (q_idx + 1, len(items), item.get("a", "مفيش إجابة مكتوبة."))
    rows = []
    nav = []
    if q_idx < len(items) - 1:
        nav.append(("السؤال اللي بعده ➡️", "qsubj:%d:%d" % (subj_idx, q_idx + 1)))
    if nav:
        rows.append(nav)
    rows.append([("🔙 السؤال", "qsubj:%d:%d" % (subj_idx, q_idx)), ("🔙 المواد", "sec:questions")])
    edit(chat_id, message_id, text, rows)


# --------------------------------------------------------------------------
# 🤲 الأدعية
# --------------------------------------------------------------------------
def show_duas_menu(chat_id, message_id, user_id=None):
    rows = [
        [("🤲 قبل المذاكرة", "dua:before")],
        [("✅ بعد المذاكرة", "dua:after")],
        [("💡 نصائح سريعة", "dua:tips")],
        back_row(),
    ]
    edit(chat_id, message_id, "🤲 أدعية المذاكرة\n\nاختار:", rows)


def show_duas(chat_id, message_id, kind, user_id=None):
    data = duas()
    items = data.get(kind, [])
    titles = {"before": "🤲 أدعية قبل المذاكرة", "after": "✅ أدعية بعد المذاكرة", "tips": "💡 نصائح"}
    if not items:
        return edit(chat_id, message_id, "مفيش محتوى هنا لسه.", [back_row("sec:duas")])
    parts = [titles.get(kind, "أدعية")]
    for item in items:
        if isinstance(item, str):
            parts.append("• " + item)
        else:
            parts.append("• %s\n%s" % (item.get("title", ""), item.get("text", "")))
    text = "\n\n".join(parts)
    edit(chat_id, message_id, text[:MAX_TEXT], [back_row("sec:duas")])
    if len(text) > MAX_TEXT:
        send_long(chat_id, text[MAX_TEXT:], [back_row("sec:duas")])


# --------------------------------------------------------------------------
# 📋 المشاريع والتقييمات والواجبات
# --------------------------------------------------------------------------
def show_projects(chat_id, message_id, user_id=None):
    data = projects()
    items = data.get("items", [])
    lines = ["📋 المشاريع والتقييمات والواجبات"]
    if data.get("notes"):
        lines.append("\n" + data["notes"])
    if items:
        lines.append("")
        for item in items:
            title = item.get("title", "")
            meta = " | ".join([x for x in [item.get("subject"), item.get("due")] if x])
            line = "• %s" % title
            if meta:
                line += " (%s)" % meta
            if item.get("status"):
                line += " — " + item["status"]
            if item.get("note"):
                line += "\n   " + item["note"]
            lines.append(line)
    else:
        lines.append("\nمفيش واجبات مضافة. تقدر تضيفها في data/projects.json.")
    text = "\n".join(lines)
    rows = []
    if files_of("assessments"):
        rows.append([("📎 ملفات التقييمات", "sec:assessments")])
    rows.append(back_row())
    edit(chat_id, message_id, text[:MAX_TEXT], rows)


# --------------------------------------------------------------------------
# 💰 الثقافة المالية
# --------------------------------------------------------------------------
def show_fin(chat_id, message_id, user_id=None):
    bank = financial().get("bank", [])
    pending = len([q for q in inbox() if not q.get("answer")])
    text = (
        "💰 الثقافة المالية\n\n"
        "• «جرّب سؤال» — سؤال من البنك مع الإجابة\n"
        "• «ابعت سؤالك» — اكتب أي سؤال مش عارفه وأنا أحفظه، والأدمن يجاوبه ويرجعلك الإجابة هنا\n\n"
        "الأسئلة في البنك: %d" % len(bank)
    )
    rows = [
        [("🎯 جرّب سؤال", "fin:quiz:0"), ("✍️ ابعت سؤالك", "fin:ask")],
    ]
    if is_admin(user_id):
        text += "\nأسئلة مستنية إجابة: %d" % pending
        rows.append([("📥 الأسئلة المستنية", "fin:inbox")])
    rows.append(back_row())
    edit(chat_id, message_id, text, rows)


def show_fin_quiz(chat_id, message_id, idx, user_id=None):
    bank = financial().get("bank", [])
    if not bank:
        return edit(
            chat_id,
            message_id,
            "البنك فاضي لسه. ضيف أسئلة في data/financial.json.",
            [back_row("sec:fin")],
        )
    idx = max(0, min(idx, len(bank) - 1))
    item = bank[idx]
    text = "💰 سؤال %d من %d\n\n%s" % (idx + 1, len(bank), item.get("q", ""))
    rows = [[("👁 اعرض الإجابة", "fin:ans:%d" % idx)]]
    nav = []
    if idx > 0:
        nav.append(("⬅️", "fin:quiz:%d" % (idx - 1)))
    if idx < len(bank) - 1:
        nav.append(("➡️", "fin:quiz:%d" % (idx + 1)))
    if nav:
        rows.append(nav)
    rows.append([("🔙 الثقافة المالية", "sec:fin")])
    edit(chat_id, message_id, text, rows)


def show_fin_answer(chat_id, message_id, idx, user_id=None):
    bank = financial().get("bank", [])
    if idx < 0 or idx >= len(bank):
        return show_fin_quiz(chat_id, message_id, 0, user_id)
    item = bank[idx]
    text = "✅ الإجابة\n\n%s" % item.get("a", "مفيش إجابة مكتوبة.")
    if item.get("note"):
        text += "\n\n" + item["note"]
    rows = [[("🔙 السؤال", "fin:quiz:%d" % idx), ("🔙 القسم", "sec:fin")]]
    edit(chat_id, message_id, text, rows)


def show_fin_inbox(chat_id, message_id, user_id=None):
    if not is_admin(user_id):
        return edit(chat_id, message_id, "القسم ده للأدمن بس.", [back_row("sec:fin")])
    pending = [q for q in inbox() if not q.get("answer")]
    if not pending:
        return edit(chat_id, message_id, "مفيش أسئلة مستنية. 🎉", [back_row("sec:fin")])
    lines = ["📥 أسئلة مستنية إجابة: %d" % len(pending), ""]
    for q in pending[:20]:
        lines.append("#%s — من %s\n%s\n" % (q["id"], q.get("name") or q.get("chat_id"), q.get("q", "")))
    lines.append("للرد: /answer <رقم السؤال> <الإجابة>")
    edit(chat_id, message_id, "\n".join(lines)[:MAX_TEXT], [back_row("sec:fin")])


# --------------------------------------------------------------------------
# الحالة المؤقتة (اللي البوت مستني من الشات)
# --------------------------------------------------------------------------
STATES = {}

HELP_TEXT = (
    "طريقة الاستخدام 👇\n"
    "• /start أو /menu — القائمة الرئيسية\n"
    "• اختار القسم من الأزرار وامشي وراه\n\n"
    "أوامر الأدمن:\n"
    "• /addfile — ترفع ملف (PDF مثلًا) لقسم معين\n"
    "• /inbox — تشوف أسئلة الثقافة المالية المستنية\n"
    "• /answer <رقم> <الإجابة> — تجاوب سؤال وترجع الإجابة لصاحبه\n"
    "• /reload — يعيد قراءة ملفات البيانات بعد أي تعديل\n"
    "• /cancel — يلغي أي خطوة مفتوحة\n"
    "• /id — يقولك رقم الشات بتاعك (تحتاجه في config.json)"
)


def ask_section_for_file(chat_id, user_id):
    rows = [[(label, "addfile:%s" % key)] for key, (label, _folder) in SECTIONS.items()]
    rows.append([("إلغاء", "cancel")])
    send(
        chat_id,
        "هترفع الملف في أي قسم؟",
        rows,
    )


def handle_document(chat_id, user_id, doc, caption):
    state = STATES.get(chat_id)
    if not state or state.get("kind") != "await_file":
        if is_admin(user_id):
            send(chat_id, "لو عايز تحفظ الملف في قسم، ابعت /addfile الأول واختار القسم.")
        else:
            send(chat_id, "الرفع للأدمن بس. اختار من القائمة.", main_keyboard(user_id))
        return
    section = state.get("section", "misc")
    title, folder = SECTIONS.get(section, ("🗂 ملفات", "misc"))
    filename = doc.get("file_name") or "file"
    safe = safe_name(filename)
    target_dir = os.path.join(FILES_DIR, folder)
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, safe)
    if os.path.exists(target):
        stem, ext = os.path.splitext(safe)
        target = os.path.join(target_dir, "%s-%s%s" % (stem, str(int(time.time()))[-5:], ext))
    ok, result = api("getFile", {"file_id": doc.get("file_id")})
    if not ok:
        send(chat_id, "مش قادر أنزّل الملف من تليجرام: %s" % result)
        return
    file_path = result.get("file_path", "")
    url = FILE_ROOT.format(token=TOKEN, path=file_path)
    try:
        with urllib.request.urlopen(url, timeout=180) as resp, open(target, "wb") as out:
            out.write(resp.read())
    except Exception as exc:
        send(chat_id, "فشل التحميل: %s" % exc)
        return
    rel = os.path.relpath(target, BASE_DIR).replace("\\", "/")
    data = manifest()
    data["files"].append(
        {
            "section": section,
            "title": (caption or os.path.splitext(safe)[0]).strip()[:120],
            "path": rel,
            "note": "",
        }
    )
    save_json(MANIFEST_PATH, data)
    STATES.pop(chat_id, None)
    send(
        chat_id,
        "اتحفظ ✅\nالقسم: %s\nالعنوان: %s\nالمسار: %s\n\nهيظهر في القسم على طول."
        % (title, (caption or safe), rel),
        [[("افتح القسم", "sec:%s" % section)], back_row()],
    )


def handle_fin_question(chat_id, user_id, message):
    text = (message.get("text") or "").strip()
    if len(text) < 5:
        send(chat_id, "اكتب السؤال أطول شوية 🙂")
        return
    items = inbox()
    new_id = (max([int(q.get("id", 0)) for q in items]) + 1) if items else 1
    items.append(
        {
            "id": new_id,
            "chat_id": chat_id,
            "name": (message.get("from") or {}).get("first_name", ""),
            "q": text,
            "answer": "",
            "ts": int(time.time()),
        }
    )
    save_json(INBOX_PATH, items)
    STATES.pop(chat_id, None)
    send(
        chat_id,
        "تمام، سؤالك اتحفظ برقم #%d ✅\nأول ما الأدمن يجاوبه هتلاقي الإجابة جاية هنا." % new_id,
        [back_row("sec:fin")],
    )
    if ADMIN_ID:
        send(
            ADMIN_ID,
            "💰 سؤال ثقافة مالية جديد #%d\n\n%s\n\nللرد: /answer %d <الإجابة>" % (new_id, text, new_id),
        )


def cmd_answer(chat_id, user_id, args):
    if not is_admin(user_id):
        send(chat_id, "الأمر ده للأدمن بس.")
        return
    if not args or len(args) < 2:
        send(chat_id, "الصيغة: /answer <رقم السؤال> <الإجابة>")
        return
    qid = args[0].lstrip("#")
    answer = " ".join(args[1:]).strip()
    items = inbox()
    target = None
    for item in items:
        if str(item.get("id")) == qid:
            target = item
            break
    if not target:
        send(chat_id, "مفيش سؤال بالرقم #%s" % qid)
        return
    target["answer"] = answer
    target["answered_at"] = int(time.time())
    save_json(INBOX_PATH, items)

    bank = financial()
    bank.setdefault("bank", []).append({"q": target.get("q", ""), "a": answer, "note": "من سؤال طالب"})
    save_json(os.path.join(DATA_DIR, "financial.json"), bank)

    ok, err = send(target.get("chat_id"), "✅ إجابة سؤالك #%s:\n\n%s" % (qid, answer))
    send(
        chat_id,
        "الإجابة اتحفظت في البنك واتبعتت لصاحب السؤال." if ok else "اتحفظت، بس مش قادر أبعتله: %s" % err,
        [[("📥 الأسئلة المستنية", "fin:inbox")], back_row("sec:fin")],
    )


def cmd_inbox(chat_id, user_id):
    if not is_admin(user_id):
        send(chat_id, "الأمر ده للأدمن بس.")
        return
    pending = [q for q in inbox() if not q.get("answer")]
    if not pending:
        send(chat_id, "مفيش أسئلة مستنية. 🎉", [back_row("sec:fin")])
        return
    lines = ["📥 أسئلة مستنية: %d" % len(pending), ""]
    for q in pending[:25]:
        lines.append("#%s — %s\n%s\n" % (q["id"], q.get("name") or q.get("chat_id"), q.get("q", "")))
    lines.append("للرد: /answer <رقم> <الإجابة>")
    send(chat_id, "\n".join(lines)[:MAX_TEXT], [back_row("sec:fin")])


# --------------------------------------------------------------------------
# الرسائل
# --------------------------------------------------------------------------
def handle_message(message):
    chat = message.get("chat", {})
    chat_id = chat.get("id")
    user = message.get("from", {}) or {}
    user_id = user.get("id", 0)
    text = (message.get("text") or "").strip()
    caption = (message.get("caption") or "").strip()

    if message.get("document"):
        handle_document(chat_id, user_id, message["document"], caption)
        return

    if not text:
        return

    low = text.lower()
    if low.startswith("/start") or low.startswith("/menu") or text in ("القائمة", "رجوع"):
        STATES.pop(chat_id, None)
        show_menu(chat_id, None, user_id)
        return
    if low.startswith("/help") or text == "مساعدة":
        send(chat_id, HELP_TEXT, main_keyboard(user_id))
        return
    if low.startswith("/id"):
        send(chat_id, "رقم الشات بتاعك: `%s`\nحطه في config.json في admin_id لو ده حسابك." % chat_id)
        return
    if low.startswith("/cancel"):
        STATES.pop(chat_id, None)
        send(chat_id, "تمام، ألغيت.", main_keyboard(user_id))
        return
    if low.startswith("/reload"):
        _cache.clear()
        send(chat_id, "تمت إعادة قراءة ملفات البيانات ✅", main_keyboard(user_id))
        return
    if low.startswith("/addfile"):
        if not is_admin(user_id):
            send(chat_id, "الأمر ده للأدمن بس.")
            return
        ask_section_for_file(chat_id, user_id)
        return
    if low.startswith("/inbox"):
        cmd_inbox(chat_id, user_id)
        return
    if low.startswith("/answer"):
        cmd_answer(chat_id, user_id, text.split()[1:])
        return

    state = STATES.get(chat_id)
    if state and state.get("kind") == "fin_ask":
        handle_fin_question(chat_id, user_id, message)
        return

    # أي رسالة تانية: نوريه القائمة
    send(chat_id, "اختار من القائمة 👇", main_keyboard(user_id))


# --------------------------------------------------------------------------
# الأزرار
# --------------------------------------------------------------------------
def handle_callback(cb):
    cb_id = cb.get("id")
    message = cb.get("message", {}) or {}
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    user_id = (cb.get("from") or {}).get("id", 0)
    data = cb.get("data", "") or ""
    parts = data.split(":")

    answer_cb(cb_id)

    try:
        if data == "menu":
            STATES.pop(chat_id, None)
            show_menu(chat_id, message_id, user_id)
        elif data == "cancel":
            STATES.pop(chat_id, None)
            edit(chat_id, message_id, "تمام، ألغيت.", main_keyboard(user_id))
        elif parts[0] == "sec":
            section = parts[1] if len(parts) > 1 else "menu"
            if section == "schedules":
                show_files(chat_id, message_id, "schedules", user_id)
            elif section == "books":
                show_files(chat_id, message_id, "books", user_id)
            elif section == "assessments":
                show_files(chat_id, message_id, "assessments", user_id)
            elif section == "questions":
                show_subjects(chat_id, message_id, user_id)
            elif section == "duas":
                show_duas_menu(chat_id, message_id, user_id)
            elif section == "projects":
                show_projects(chat_id, message_id, user_id)
            elif section == "fin":
                show_fin(chat_id, message_id, user_id)
            elif section == "admin":
                if is_admin(user_id):
                    edit(
                        chat_id,
                        message_id,
                        "🛠 الإدارة\n\n"
                        "• /addfile — ترفع ملف لقسم\n"
                        "• /inbox — الأسئلة المستنية\n"
                        "• /answer <رقم> <الإجابة> — تجاوب سؤال\n"
                        "• /reload — يعيد قراءة البيانات\n"
                        "• /id — رقم الشات",
                        [back_row()],
                    )
                else:
                    show_menu(chat_id, message_id, user_id)
            else:
                show_menu(chat_id, message_id, user_id)
        elif parts[0] == "file" and len(parts) == 3:
            send_manifest_file(chat_id, parts[1], int(parts[2]), user_id)
        elif parts[0] == "qsubj" and len(parts) == 3:
            show_question(chat_id, message_id, int(parts[1]), int(parts[2]), user_id)
        elif parts[0] == "qans" and len(parts) == 3:
            show_answer(chat_id, message_id, int(parts[1]), int(parts[2]), user_id)
        elif parts[0] == "dua" and len(parts) == 2:
            show_duas(chat_id, message_id, parts[1], user_id)
        elif parts[0] == "fin" and len(parts) == 2:
            if parts[1] == "ask":
                STATES[chat_id] = {"kind": "fin_ask"}
                edit(
                    chat_id,
                    message_id,
                    "✍️ اكتب سؤالك في رسالة واحدة وأنا أحفظه، والأدمن يجاوبه ويرجعلك الإجابة هنا.\n\n(للإلغاء /cancel)",
                    [back_row("sec:fin")],
                )
            elif parts[1] == "inbox":
                show_fin_inbox(chat_id, message_id, user_id)
            else:
                show_fin(chat_id, message_id, user_id)
        elif parts[0] == "fin" and len(parts) == 3:
            if parts[1] == "quiz":
                show_fin_quiz(chat_id, message_id, int(parts[2]), user_id)
            elif parts[1] == "ans":
                show_fin_answer(chat_id, message_id, int(parts[2]), user_id)
            else:
                show_fin(chat_id, message_id, user_id)
        elif parts[0] == "addfile" and len(parts) == 2:
            if not is_admin(user_id):
                return
            section = parts[1]
            STATES[chat_id] = {"kind": "await_file", "section": section}
            title = SECTIONS.get(section, ("🗂 ملفات", "misc"))[0]
            edit(
                chat_id,
                message_id,
                "تمام، القسم: %s\n\nابعت الملف دلوقتي (PDF أو أي حاجة).\n"
                "لو كتبت وصف للملف (Caption) هيكون هو العنوان اللي هيظهر، وإلا اسم الملف." % title,
                [[("إلغاء", "cancel")]],
            )
        else:
            show_menu(chat_id, message_id, user_id)
    except Exception as exc:
        print("خطأ في معالجة زر %r: %s" % (data, exc))
        try:
            send(chat_id, "حصلت مشكلة صغيرة، جرّب تاني من القائمة.", main_keyboard(user_id))
        except Exception:
            pass


# --------------------------------------------------------------------------
# الحلقة الرئيسية
# --------------------------------------------------------------------------
def get_updates(offset=None):
    params = {"timeout": 30, "allowed_updates": json.dumps(["message", "callback_query"])}
    if offset is not None:
        params["offset"] = offset
    return api("getUpdates", params, timeout=60)


def main():
    if not TOKEN or ":" not in TOKEN:
        print("=" * 60)
        print("مفيش توكن! اعمل الآتي:")
        print("1) افتح تليجرام وكلّم @BotFather وابعت /newbot")
        print("2) هيديك توكن شكله: 123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx")
        print("3) حطه في config.json في خانة token، أو في متغير بيئة اسمه BOT_TOKEN")
        print("=" * 60)
        sys.exit(1)

    ok, me = api("getMe")
    if not ok:
        print("التوكن مش شغال: %s" % me)
        sys.exit(1)
    print("البوت شغال: @%s" % me.get("username"))
    if ADMIN_ID:
        print("الأدمن: %s" % ADMIN_ID)
    else:
        print("مفيش أدمن متسجل — ابعت /id للبوت وحط الرقم في config.json في admin_id")

    offset = None
    while True:
        try:
            ok, result = get_updates(offset)
            if not ok:
                print("مشكلة في الاتصال: %s" % result)
                time.sleep(3)
                continue
            for update in result or []:
                offset = update.get("update_id", 0) + 1
                try:
                    if "message" in update:
                        handle_message(update["message"])
                    elif "callback_query" in update:
                        handle_callback(update["callback_query"])
                except Exception as exc:
                    print("خطأ في تحديث %s: %s" % (update.get("update_id"), exc))
        except KeyboardInterrupt:
            print("\nالبوت وقف.")
            break
        except Exception as exc:
            print("خطأ غير متوقع: %s" % exc)
            time.sleep(3)


if __name__ == "__main__":
    main()
