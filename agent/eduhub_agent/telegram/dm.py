"""Домашка из личных сообщений боту.

Ученик или учитель пишет в личку боту-сборщику (BOT_TOKEN, тот же бот, что сидит в чатах): «физика к пятнице §12, № 5–7».
1. Кто это. Бот спрашивает бэкенд по Telegram id: GET /api/telegram/users/{id} (нужен AGENT_KEY). Связь Telegram ↔
   пользователь появляется, когда человек вошёл в основном боте EduHub179 (бот Яши: /start, школьная почта, код),
   таблица telegram_bindings. Не вошёл — бот просит сначала войти там. Свой вход бот-сборщик не делает.
2. Что задали. Текст разбирает та же модель, что сообщения в чатах (chat_agent.ask + refine). Класс ученика — из его
   профиля, учитель пишет класс в тексте («11Б»). Предмет — по тексту среди предметов класса в расписании бэкенда.
   Нет даты — ближайший урок предмета. Модель ничего не нашла — всё сообщение считается одним ДЗ.
3. Бот показывает, как понял, с кнопками «Записать» и «Отмена». Предмет непонятен или в этот день нет урока —
   кнопками выбирается предмет или день.
4. «Записать». Учитель: сразу в бэкенд от своего имени (created_by = он, created_by_role = teacher).
   Ученик: в бота-модератора, как находки из чатов; после подтверждения ДЗ записывается от имени ученика
   (роль student), а ученику приходит «записал». Без бота-модератора (--no-moderator) — сразу.
5. Кнопки внизу (для учеников): «ДЗ на завтра» (ближайший учебный день), «Расписание на сегодня»,
   «Где следующий урок» (предмет, время, кабинет), «Добавить ДЗ» (подсказка). Всё из расписания бэкенда.
6. Файлы и фото. С подписью («физика к пятнице») — черновик ДЗ, файл прикладывается к нему. Без подписи — бот
   ждёт следующее сообщение с заданием (10 минут) и прикладывает файл к нему. Альбом (несколько фото одним
   сообщением) приходит по одному фото: остальные фото альбома добавляются к черновику первого. После «Записать»
   файлы уходят в бэкенд к тому же уроку, что и текст (backend_api.attach_files). Лежат в chats/files/ЛС/<id чата>/.
   Файл сразу попадает в очередь разметки (files/queue.py), а при сборке черновика получает подпись и класс.
   Учителю с уверенными метками (предмет и тип сошлись без модели: подпись/имя файла/класс) бот пишет сразу,
   без кнопки «Записать» — DM_AUTO_SUBMIT=0 это выключает. Ученик и спорные метки — всегда через черновик.
7. Вопросы своими словами («что задали по химии?», «расписание на среду», «где алгебра?»): questions.py понимает,
   о чём спросили (правила, потом модель), а ответ собирается из расписания бэкенда, как у кнопок.
Черновики лежат в chats/dm_drafts.json (там тексты учеников, папка chats/ не коммитится).

Запускается из chat_agent.py live сам; в .env нужны API_URL и AGENT_KEY (тот же, что в backend/.env),
LOGIN_BOT=@имя_основного_бота — чтобы подсказать, где войти.
"""
import json
import re
import secrets
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from eduhub_agent.files import attachments
from eduhub_agent.files import labels as labels_mod
from eduhub_agent.files import queue as file_queue
from eduhub_agent.server import backend_api
from eduhub_agent.telegram import chat_moderation, questions
from eduhub_agent.server import timetable
from eduhub_agent.config import env

DRAFTS = "chats/dm_drafts.json"
FILES_DIR = "chats/files/ЛС"  # вложения из лички: chats/ не коммитится
PENDING = 600  # сколько секунд файл без подписи ждёт сообщения с заданием
AUTO_SUBMIT = env("DM_AUTO_SUBMIT", "1") != "0"  # учителю с уверенными метками пишем без кнопки
HORIZON = 14  # на сколько дней вперёд ищем уроки предмета
MAX_ITEMS = 3  # больше находок из одного сообщения не показываем
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
KINDS = {"homework": "ДЗ", "test": "Контрольная"}

API = None  # https://api.telegram.org/bot<BOT_TOKEN>/
PARSE = None  # (m, chat) -> находки модели после refine; ставит chat_agent.run_live
MODERATE = False  # работает бот-модератор: ДЗ учеников идёт через него
REFINE = None  # (m, находки) -> находки с датой по правилам (chat_agent.refine): быстрый путь без модели
WORTH = None  # text -> похоже ли на ДЗ (фильтр болтовни chat_agent.dm_worth); None — не проверяем
_users = {}  # telegram id -> (пользователь или None, когда спросили)
_days = {}  # (class_id, дата) -> (уроки, когда спросили)
_menu_shown = set()  # кому уже показали кнопки внизу
_pending = {}  # chat_id -> {"files", "names", "at", "group"}: файлы без подписи, ждут задания
_last_q = {}  # chat_id -> (намерение, предмет или None, когда спросили): «а на 26?» продолжает прошлый вопрос
FOLLOW_UP = 15 * 60  # сколько секунд «а на 26?» считается продолжением

B_HW, B_TODAY, B_NEXT, B_ADD = "📚 ДЗ на завтра", "📅 Расписание на сегодня", "🚪 Где следующий урок", "➕ Добавить ДЗ"
MENU = {"keyboard": [[{"text": B_HW}, {"text": B_TODAY}], [{"text": B_NEXT}, {"text": B_ADD}]],
        "resize_keyboard": True, "is_persistent": True}
NOW = datetime.now  # подменяется в тесте


def setup(api, parse, moderate, worth=None, refine=None):
    global API, PARSE, MODERATE, WORTH, REFINE
    API, PARSE, MODERATE, WORTH, REFINE = api, parse, moderate, worth, refine
    backend_api.ON_SENT = on_sent


def tg(method, **params):
    req = urllib.request.Request(API + method, data=json.dumps(params).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("result")


def load():
    try:
        return json.load(open(DRAFTS, encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save(drafts):
    Path(DRAFTS).parent.mkdir(exist_ok=True)
    json.dump(drafts, open(DRAFTS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# ---------- кто пишет ----------

def user_of(telegram_id):
    hit = _users.get(telegram_id)
    if hit and time.time() - hit[1] < 300:
        return hit[0]
    u = backend_api.telegram_user(telegram_id)
    _users[telegram_id] = (u, time.time())
    return u


def login_hint():
    bot = env("LOGIN_BOT")
    return (f"Сначала войди в {bot}" if bot else "Сначала войди в основном боте EduHub179") + \
        " (/start и школьная почта), потом пришли задание сюда ещё раз."


CLASS_IN_TEXT = re.compile(r"(?<![\w№])(20\d\d|\d{1,2})\s*[-–]?\s*([а-яё])(?![а-яё])", re.I)


def class_in_text(text):
    """Учитель пишет класс в тексте: «11Б», «11-б», «2027Б». Берём первый, который есть в /api/classes."""
    for m in CLASS_IN_TEXT.finditer(text):
        if re.search(r"(?:№|стр\.?|упр\.?|с\.)\s*$", text[:m.start()], re.I):
            continue  # «№ 5 и 7», «стр. 4 а»
        n, letter = int(m[1]), m[2].upper()
        grade = 11 - (n - timetable.school_year_end()) if n > 2000 else n
        if 1 <= grade <= 11 and backend_api.class_id(f"{grade}{letter}"):
            return f"{grade}{letter}"
    return None


# ---------- расписание ----------

def lessons_on(cid, day):
    key = (cid, day.isoformat())
    hit = _days.get(key)
    if not hit or time.time() - hit[1] > 600:
        try:
            les = backend_api.day_lessons(cid, day.isoformat())
        except backend_api.ApiError as e:
            if e.status != 404:  # 404 — на эту неделю расписания нет (каникулы, ещё не загрузили)
                raise
            les = []
        hit = _days[key] = (les, time.time())
    return hit[0]


def subject_days(cid, subject, after, count=3):
    """Ближайшие дни после after, когда у класса есть урок subject: [(дата, урок)]."""
    out = []
    for k in range(1, HORIZON + 1):
        d = after + timedelta(days=k)
        les = next((l for l in lessons_on(cid, d) if timetable.same_subject(l["subject_name"], subject)), None)
        if les:
            out.append((d, les))
            if len(out) >= count:
                break
    return out


def class_subjects(cid, today):
    """Предметы класса за неделю назад и две вперёд: перед каникулами следующая неделя ещё может быть не выложена."""
    names = []
    for k in range(-7, 15):
        for l in lessons_on(cid, today + timedelta(days=k)):
            if l["subject_name"] not in names:
                names.append(l["subject_name"])
    return names


def subjects_in(text, names):
    """Предметы класса, которые упоминаются в тексте: «по физике», «англ», «алгебра»."""
    hit = [s for s in names if timetable.mentions(text, s)]
    for s in timetable.parse_chat_name(text)["subjects"]:
        hit += [n for n in names if timetable.same_subject(n, s) and n not in hit]
    return hit


def subjects_typo(text, names):
    """Опечатки в предмете: «алгерба», «химмия», «физке». Сравниваем слово с началом названия той же длины.
    Опечатка с окончанием («по руссому», «по литре», «истоии»): первые 5 букв отличаются одной опечаткой от начала
    названия (сокращения из расписания раскрываем: «Рус.яз» -> «русский»)."""
    hit = []
    for w in re.findall(r"[а-яё]{5,}", text.lower()):
        for n in names:
            first = n.lower().split()[0]
            full = timetable.norm(timetable.ALIASES.get(timetable.norm(n), n).split()[0])
            if n not in hit and (questions.close(w[:len(first) + 1], first, 0.75) or len(full) >= 5
                                 and w[0] == full[0] and questions.typos(w[:5], full[:5]) <= 1):
                hit.append(n)
        for alias, full in timetable.ALIASES.items():  # «физрв» ~ «физра» = физкультура
            if len(alias) >= 5 and questions.close(w[:len(alias) + 1], alias, 0.8):
                hit += [n for n in names if timetable.same_subject(n, full) and n not in hit]
    return hit


UNKNOWN_SUBJECT = re.compile(r"(?:\bпо|\bкогда|\bгде|\bкакой кабинет у|\bкабинет|\bвед[её]т|\bвёл|\bвел)\s+([а-яё\-]{3,})", re.I)
NOT_SUBJECT = {"завтра", "сегодня", "послезавтра", "нас", "урок", "урока", "уроки", "следующий", "следующего", "будет",
               "первый", "второй", "ближайший", "мне", "идти", "кабинет", "какому", "какой", "дз", "всем", "всех", "предметам"}


def unknown_subject(text):
    """Слово на месте предмета («когда физрв», «что по матеше»), которое не узнали, или None."""
    m = UNKNOWN_SUBJECT.search(text)
    w = m and m.group(1).lower()
    if not w or w in NOT_SUBJECT or questions.parse_day(w, NOW().date()):
        return None
    return w


def resolve(d, it):
    """Урок для находки: предмет и дата есть — ищем урок; даты нет — ближайший урок предмета.
    Ставит it["lesson"] или it["problem"] (что спросить кнопками)."""
    it.pop("lesson", None)
    it.pop("problem", None)
    if not it.get("subject"):
        it["problem"] = "subject"
        return
    today = date.fromisoformat(d["posted"][:10])
    if it.get("date"):
        day = date.fromisoformat(it["date"])
        les = next((l for l in lessons_on(d["cid"], day) if timetable.same_subject(l["subject_name"], it["subject"])), None)
        if les:
            it["lesson"] = {"start": les["start_time"], "subject": les["subject_name"]}
            return
        it["problem"] = "date"
        it["choices"] = [x.isoformat() for x, _ in subject_days(d["cid"], it["subject"], today)]  # ближайшие уроки
        return
    nxt = subject_days(d["cid"], it["subject"], today, count=1)
    if not nxt:
        it["problem"] = "date"
        it["choices"] = []
        return
    it["date"], it["date_source"] = nxt[0][0].isoformat(), "ближайший урок"
    it["lesson"] = {"start": nxt[0][1]["start_time"], "subject": nxt[0][1]["subject_name"]}


# ---------- кнопки внизу: ДЗ, расписание, кабинет ----------

def lessons_now(cid, day):
    """Уроки дня без кэша: домашка могла появиться минуту назад."""
    _days.pop((cid, day.isoformat()), None)
    return sorted(lessons_on(cid, day), key=lambda l: l["start_time"])


def next_school_day(cid, day):
    """Ближайший день после day, когда у класса есть уроки: (дата, уроки) или (None, [])."""
    for k in range(1, 8):
        d = day + timedelta(days=k)
        les = lessons_now(cid, d)
        if les:
            return d, les
    return None, []


def lesson_line(l):
    room = f", каб. {l['cabinet']}" if l.get("cabinet") else ""
    return f"{l['start_time'][:5]} {l['subject_name']}{room}"


def when(day, today):
    return "сегодня" if day == today else "завтра" if day == today + timedelta(days=1) else \
        "вчера" if day == today - timedelta(days=1) else day_label(day.isoformat())


def upcoming(cid, subject, now):
    """Ближайший ещё не начавшийся урок (предмета subject или любой): (дата, урок) или (None, None)."""
    today, hm = now.date(), now.strftime("%H:%M")
    for k in range(HORIZON + 1):
        d = today + timedelta(days=k)
        for l in sorted(lessons_on(cid, d), key=lambda l: l["start_time"]):
            if k == 0 and l["start_time"][:5] <= hm:
                continue
            if subject is None or timetable.same_subject(l["subject_name"], subject):
                fresh = next((x for x in lessons_now(cid, d) if x["id"] == l["id"]), l)  # свежая домашка
                return d, fresh
    return None, None


def hw_text(l):
    return ((l.get("homework") or {}).get("text") or "").strip()


def answer_question(intent, cid, day=None, subject=None):
    """Ответ из расписания бэкенда. intent: homework / schedule / next; day — date или None; subject — название
    предмета класса или None."""
    now = NOW()
    today = now.date()
    if intent == "schedule":
        d = day or today
        les = lessons_now(cid, d)
        if not les:
            return f"{when(d, today).capitalize()} ({day_label(d.isoformat())}) уроков нет." if d in (
                today, today + timedelta(days=1)) else f"В {day_label(d.isoformat())} уроков нет."
        head = when(d, today).capitalize() + (f", {day_label(d.isoformat())}" if d <= today + timedelta(days=1) else "")
        return f"{head}:\n" + "\n".join(lesson_line(l) for l in les)
    if intent == "next":
        if day:
            l = next((x for x in lessons_now(cid, day) if subject is None or timetable.same_subject(x["subject_name"], subject)), None)
            d = day
        else:
            d, l = upcoming(cid, subject, now)
        if not l:
            return f"Не нашёл урок «{subject}»." if subject else "Ближайших уроков не нашёл."
        room = f"Кабинет {l['cabinet']}." if l.get("cabinet") else "Кабинет в расписании не указан."
        head = "Следующий урок: " if subject is None and not day else ""
        return f"{head}{l['subject_name']}, {when(d, today)} в {l['start_time'][:5]}. {room}"
    # homework
    if subject:
        if day:
            l = next((x for x in lessons_now(cid, day) if timetable.same_subject(x["subject_name"], subject)), None)
            d = day
            if not l:
                return f"{when(d, today).capitalize()} нет урока «{subject}»."
        else:
            d, l = upcoming(cid, subject, now)
            if not l:
                return f"Не нашёл ближайший урок «{subject}»."
        t = hw_text(l)
        return (f"{l['subject_name']} ({when(d, today)}): {t}" if t
                else f"{l['subject_name']} ({when(d, today)}): домашки пока нет.")
    if day:
        d, les = day, lessons_now(cid, day)
        if not les:
            return (f"{when(d, today).capitalize()}" if d <= today + timedelta(days=1)
                    else f"В {day_label(d.isoformat())}") + " уроков нет."
    else:
        d, les = next_school_day(cid, today)
        if not d:
            return "В ближайшую неделю уроков не нашёл."
    hw = [l for l in les if hw_text(l)]
    if not hw:
        return f"На {when(d, today)} домашки пока нет."
    lines = list(dict.fromkeys(f"{l['subject_name']}: {hw_text(l)}" for l in hw))  # сдвоенный урок — одно ДЗ, один раз
    return f"ДЗ на {when(d, today)}:\n\n" + "\n\n".join(lines)


def lesson_with_hw(l):
    return lesson_line(l) + (f" — ДЗ: {hw_text(l)}" if hw_text(l) else "")


def answer_day(cid, day, subject=None):
    """«Что у нас в пятницу?»: уроки дня, у каждого — его ДЗ."""
    today = NOW().date()
    les = [l for l in lessons_now(cid, day) if subject is None or timetable.same_subject(l["subject_name"], subject)]
    head = when(day, today).capitalize() + (f", {day_label(day.isoformat())}" if abs((day - today).days) <= 1 else "")
    if not les:
        return f"{head}: " + (f"урока «{subject}» нет." if subject else "уроков нет.")
    return f"{head}:\n" + "\n".join(lesson_with_hw(l) for l in les)


def after_break_day(cid, today):
    """Первый учебный день после каникул: уроки после перерыва хотя бы в BREAK дней подряд (выходные — 2 дня).
    Если каникулы уже идут, перерыв считаем и назад от сегодня. None — в расписании такого дня нет (не выложили)."""
    gap = 0
    for k in range(0, -10, -1):
        if lessons_on(cid, today + timedelta(days=k)):
            break
        gap += 1
    for k in range(1, 61):
        d = today + timedelta(days=k)
        if lessons_on(cid, d):
            if gap >= BREAK:
                return d
            gap = 0
        else:
            gap += 1
    return None


BREAK = 5


def answer_week(intent, cid, week, subject=None):
    """Расписание или ДЗ на неделю: week = (первый день, последний). Дни без уроков (или без ДЗ) пропускаем."""
    first, last = week
    span = f"{day_label(first.isoformat())} – {day_label(last.isoformat())}"
    blocks = []
    for k in range((last - first).days + 1):
        d = first + timedelta(days=k)
        les = [l for l in lessons_now(cid, d) if subject is None or timetable.same_subject(l["subject_name"], subject)]
        if intent == "homework":
            lines = list(dict.fromkeys(f"{l['subject_name']}: {hw_text(l)}" for l in les if hw_text(l)))
        elif intent == "day":
            lines = [lesson_with_hw(l) for l in les]
        else:
            lines = [lesson_line(l) for l in les]
        if lines:
            blocks.append(day_label(d.isoformat()).capitalize() + ":\n" + "\n".join(lines))
    what = "ДЗ" if intent == "homework" else "Уроки и ДЗ" if intent == "day" else "Уроки"
    about = f" по предмету «{subject}»" if subject else ""
    if not blocks:
        return (f"На {span} домашки{about} пока нет." if intent == "homework"
                else f"На {span} уроков{about} нет.")
    return f"{what}{about} на {span}:\n\n" + "\n\n".join(blocks)


def answer_assigned(cid, day, subject=None):
    """«Что задали вчера»: ДЗ, которое дали на уроках того дня, — оно записано к следующему уроку того же предмета."""
    today = NOW().date()
    les = [l for l in lessons_now(cid, day) if subject is None or timetable.same_subject(l["subject_name"], subject)]
    if not les:
        return f"{when(day, today).capitalize()} ({day_label(day.isoformat())}) уроков" + \
            (f" «{subject}»" if subject else "") + " не было."
    lines = []
    for name in dict.fromkeys(l["subject_name"] for l in les):
        nxt = subject_days(cid, name, day, count=1)
        if not nxt:
            continue
        d, l = nxt[0]
        fresh = next((x for x in lessons_now(cid, d) if x["id"] == l["id"]), l)
        if hw_text(fresh):
            lines.append(f"{name} (к {when(d, today)}): {hw_text(fresh)}")
    head = f"Задали {when(day, today)}" + (f" ({day_label(day.isoformat())})" if day >= today - timedelta(days=1) else "")
    if not lines:
        return head + ": домашки в боте нет."
    return head + ":\n\n" + "\n\n".join(lines)


def answer_menu(button, cid):
    return answer_question({B_HW: "homework", B_TODAY: "schedule", B_NEXT: "next"}[button], cid)


CAN = ("Я умею:\n• записать ДЗ: «физика к пятнице §12, № 5–7»\n• сказать, что задали: «что по химии?», «дз на среду»\n"
       "• расписание: «какие уроки завтра?», «сколько завтра уроков?»\n• где и когда урок: «где алгебра?», «какой урок сейчас?»\n"
       "• кто ведёт предмет: «кто ведёт английский?»\n• поправить или отменить то, что прислал: «ой, не на пятницу, а на "
       "четверг», «забей»\nИли нажми кнопку внизу.")


# ---------- сообщение ----------

def day_label(iso):
    d = date.fromisoformat(iso)
    return f"{WD[d.weekday()]} {d:%d.%m}"


def preview(d):
    """Текст и кнопки черновика."""
    lines = [f"Понял так ({d['cls']}):"]
    rows = []
    for i, it in enumerate(d["items"]):
        head = f"{i + 1}. {KINDS[it['type']]}"
        if it.get("subject"):
            head += f", {it['subject']}"
        if it.get("lesson"):
            head += f" — к {day_label(it['date'])}, урок в {it['lesson']['start']}"
            if it.get("date_source"):
                head += " (ближайший)"
        lines += [head, f"   {it['summary']}"]
        if i == 0 and d.get("names"):
            lines.append("   📎 " + ", ".join(d["names"]))
        if it.get("problem") == "date":
            if it.get("date"):
                lines.append(f"   ⚠️ {day_label(it['date'])} нет урока «{it['subject']}». Выбери день:")
            else:
                lines.append(f"   ⚠️ не нашёл урок «{it['subject']}» в ближайшие две недели")
            rows.append([{"text": day_label(c), "callback_data": f"dm:{d['id']}:d:{i}:{c}"} for c in it.get("choices", [])])
    if any(it.get("problem") == "subject" for it in d["items"]):
        lines.append("⚠️ Не понял предмет. Выбери:")
        names = d["subjects"][:12]
        rows += [[{"text": n, "callback_data": f"dm:{d['id']}:s:{k}"} for k, n in enumerate(names)][j:j + 3]
                 for j in range(0, len(names), 3)]
    rows = [r for r in rows if r]
    if all(it.get("lesson") for it in d["items"]):
        who = "запишу от твоего имени" + (" после проверки" if d["user"]["role"] == "student" and MODERATE else "")
        lines.append(f"\nЗаписать? ({who})")
        rows.append([{"text": "✅ Записать", "callback_data": f"dm:{d['id']}:ok"},
                     {"text": "❌ Отмена", "callback_data": f"dm:{d['id']}:no"}])
    else:
        rows.append([{"text": "❌ Отмена", "callback_data": f"dm:{d['id']}:no"}])
    return "\n".join(lines), {"inline_keyboard": rows}


TEST_WORDS = re.compile(r"контрольн|самостоятельн|проверочн|\bкр\b|\bср\b|зач[её]т|диктант|\bтест", re.I)


def quick(m, subjects):
    """Короткое сообщение про один предмет («физика к пятнице §12, № 5–7») — одно задание: модель не нужна,
    дату находят правила (refine). Модель (~20 с на Mac) — только для длинных и про несколько предметов."""
    text = m["text"].strip()
    if not REFINE or len(subjects) > 1 or len(text) > 200 or "\n" in text:
        return []
    kind = "test" if TEST_WORDS.search(text) else "homework"
    return [x for x in REFINE(m, [{"quote": text, "type": kind, "summary": text}]) if x.get("type") in KINDS]


PREP = {"в", "во", "к", "ко", "на", "до", "по"}
FILLER = re.compile(r"^(дз|домашк\w*|домашнее|задани[ея]|задали|задано|задал[аи]?)$")


def subject_word(words, i, subjects):
    """Сколько слов с позиции i — название предмета: «алгебре» 1, «английский язык» 2, «химические» 0.
    Строже, чем subjects_in: формы слова и опечатки, но не однокоренные («геометрическая»)."""
    w = words[i]
    nxt = words[i + 1] if i + 1 < len(words) else ""
    for s in subjects:
        parts = s.lower().split()
        if timetable.ALIASES.get(w) and timetable.same_subject(s, timetable.ALIASES[w]):
            return 2 if len(parts) > 1 and nxt[:4] == parts[1][:4] else 1
        if any(len(a) >= 5 and len(w) == len(a) and sum(x != y for x, y in zip(w, a)) == 1  # «физрв»
               and f.split()[0] != a and timetable.same_subject(s, f) for a, f in timetable.ALIASES.items()):
            return 1
        first = parts[0]
        form = w.startswith(first[:-1]) and len(w) <= len(first) + 1 or len(w) >= 5 and abs(len(w) - len(first)) <= 1 \
            and questions.close(w, first, 0.8)
        if form and len(parts) == 1:
            return 1
        if form and nxt[:4] == parts[1][:4]:
            return 2
    return 0


def task_only(text, subjects):
    """Само задание без предмета и дня: «геометрия в чт 12 номер» -> «12 номер». Предмет и дата и так
    есть у урока, в тексте ДЗ они лишние. Предмет режем только в начале или после «по», чтобы не трогать
    «химические реакции». Если вырезать нечего или ничего не осталось — текст как был."""
    today = NOW().date()
    raw = text.split()
    cores = [re.sub(r"[^а-яё0-9.]", "", w.lower()).strip(".") for w in raw]
    keep, dropped, skip = [], False, 0
    for i, (w, core) in enumerate(zip(raw, cores)):
        if skip:
            skip -= 1
            continue
        word = bool(re.fullmatch(r"[а-яё]+", core))
        n = word and (not keep or keep[-1].lower() == "по") and subject_word(cores, i, subjects)
        drop = bool(core) and bool(n or FILLER.match(core) or word and questions.parse_day(core, today)
                                   or re.fullmatch(r"\d{1,2}\.\d{1,2}", core)
                                   or not keep and re.fullmatch(r"(?:8|9|10|11|2\d|20\d\d)[а-яё]", core))
        if drop:
            dropped, skip = True, max(n - 1, 0)
            while keep and keep[-1].lower().strip(",:") in PREP:
                keep.pop()
        else:
            keep.append(w)
    while keep and keep[-1].lower() in PREP:
        keep.pop()
    out = " ".join(keep).strip(" ,.:;—-")
    return out if dropped and len(out) >= 2 else text


def understand(m, cls, subjects):
    """Находки ДЗ/контрольных из текста. Модель недоступна или ничего не нашла — всё сообщение одно ДЗ."""
    chat = f"Личные сообщения боту, {cls}" + (f" {subjects[0]}" if len(subjects) == 1 else "")
    items = quick(m, subjects)
    try:
        items = items or [x for x in PARSE(m, chat) if x.get("type") in KINDS]
    except Exception as e:  # Ollama не отвечает и т.п.
        print("ЛС: модель не ответила:", repr(e))
        items = []
    if not items:
        items = [{"type": "homework", "quote": m["text"], "summary": m["text"]}]
    out = []
    for it in items[:MAX_ITEMS]:
        quote = (it.get("quote") or "").strip()
        text = quote if len(quote) >= len(it.get("summary") or "") / 2 else it.get("summary") or quote
        cand = subjects_in(quote, subjects) or subjects  # в одном сообщении могут быть два предмета
        out.append({"type": it["type"], "summary": task_only(text or m["text"], subjects)[:500], "quote": quote,
                    "date": it.get("date"), "subject": cand[0] if len(cand) == 1 else None})
    return out


def on_message(msg):
    """Сообщение в личку боту-сборщику."""
    try:
        _on_message(msg)
    except (backend_api.ApiError, OSError) as e:
        print("ЛС: бэкенд не ответил:", e)
        tg("sendMessage", chat_id=msg["chat"]["id"], text="Сервер сейчас недоступен, пришли задание чуть позже.")


def files_of(msg):
    """[(file_id, имя)] вложений сообщения: документ или самое крупное фото."""
    if msg.get("document"):
        return [(msg["document"]["file_id"], msg["document"].get("file_name") or "файл")]
    if msg.get("photo"):
        return [(msg["photo"][-1]["file_id"], "фото.jpg")]
    return []


def fetch_files(msg):
    """Скачивает вложения сообщения. -> ([пути], [имена для черновика])."""
    paths, names = [], []
    for fid, name in files_of(msg):
        p = attachments.download(API, fid, Path(FILES_DIR) / str(msg["chat"]["id"]), f"{msg['message_id']}_{name}")
        if p:
            paths.append(str(p))
            names.append(name)
    return paths, names


def _on_file(msg, chat_id):
    """Файл или фото без подписи: добавить к черновику того же альбома или ждать сообщения с заданием."""
    paths, names = fetch_files(msg)
    if not paths:
        tg("sendMessage", chat_id=chat_id, text="Не смог скачать файл (Telegram отдаёт ботам файлы до 20 МБ).")
        return
    # Пока человек печатает задание, файл уже читается и размечается: к моменту черновика
    # метки готовы. Контекст (подпись, класс) допишется в ту же строку очереди в _draft.
    for path_ in paths:
        file_queue.enqueue(path_, Path(path_).name, source="telegram_dm", path=path_)
    group = msg.get("media_group_id")
    drafts = load()
    d = next((x for x in reversed(list(drafts.values())) if group and x.get("group") == group and x["tg"] == chat_id), None)
    if d and d["status"] == "draft":  # остальные фото альбома, подпись была у первого
        d["files"] = d.get("files", []) + paths
        d["names"] = d.get("names", []) + names
        body, kb = preview(d)
        tg("editMessageText", chat_id=chat_id, message_id=d["preview"], text=body, reply_markup=kb)
        save(drafts)
        return
    if d:
        print(f"ЛС: фото альбома пришло после «{d['status']}», не прикладываю")
        return
    p = _pending.get(chat_id)
    fresh = p and time.time() - p["at"] < PENDING
    _pending[chat_id] = {"files": (p["files"] if fresh else []) + paths, "names": (p["names"] if fresh else []) + names,
                         "at": time.time(), "group": group}
    if fresh and group and p.get("group") == group:
        return  # про этот альбом уже ответили
    tg("sendMessage", chat_id=chat_id, text="📎 Файл получил. Теперь напиши, что это за задание: предмет и к какому дню,"
       " например «физика к пятнице». Приложу файл к этому ДЗ.")


def _on_message(msg):
    chat_id, text = msg["chat"]["id"], (msg.get("text") or msg.get("caption") or "").strip()
    has_files = bool(files_of(msg))
    if not has_files and (not text or text.startswith("/") or text == B_ADD):
        _menu_shown.add(chat_id)
        tg("sendMessage", chat_id=chat_id, reply_markup=MENU, text=(
            "Пришли сюда домашку текстом, например: «физика к пятнице §12, № 5–7». Я найду урок в расписании и запишу"
            " задание от твоего имени. Учителю нужно написать и класс: «11Б физика к пятнице …»."
            "\nМожно приложить файл или фото: подпиши, что это за задание, или напиши задание следующим сообщением."
            "\nКнопки внизу: домашка на завтра, расписание на сегодня и где следующий урок."))
        return
    user = user_of(msg["from"]["id"])
    if not user:
        print(f"ЛС: Telegram id {msg['from']['id']} не привязан к пользователю (нет входа в основном боте)")
        tg("sendMessage", chat_id=chat_id, text=login_hint())
        return
    if has_files and not text:
        _on_file(msg, chat_id)
        return
    if text in (B_HW, B_TODAY, B_NEXT):
        _menu_shown.add(chat_id)
        if user["role"] != "student" or not user.get("class_id"):
            reply = "Эти кнопки пока работают только для учеников: расписание учителя бэкенд ещё не отдаёт."
        else:
            reply = answer_menu(text, user["class_id"])
        tg("sendMessage", chat_id=chat_id, text=reply, reply_markup=MENU)
        return
    if not has_files and _cancel_or_fix(chat_id, text, questions.rules(text)):
        return  # «забей», «ой, не на пятницу а на четверг» — про последний черновик, и у учителя тоже
    waiting = _pending.get(chat_id) and time.time() - _pending[chat_id]["at"] < PENDING
    if user["role"] == "student" and user.get("class_id") and not has_files and not waiting \
            and _question(msg, chat_id, text, user["class_id"]):  # к файлу пишут задание, а не вопрос
        return
    if user["role"] == "student":
        cid = user.get("class_id")
        cls = cid and backend_api.class_name(cid)
        if not cls:
            tg("sendMessage", chat_id=chat_id, text="В твоём профиле не указан класс, напиши администратору школы.")
            return
    else:
        cls = class_in_text(text)
        if not cls:
            tg("sendMessage", chat_id=chat_id, text="Напиши в сообщении класс, например: «11Б физика к пятнице §12».")
            return
        cid = backend_api.class_id(cls)
    done = typing(chat_id)
    try:
        _draft(msg, chat_id, text, user, cls, cid)
    finally:
        done()


def _question(msg, chat_id, text, cid):
    """Вопрос, а не новое ДЗ: ответить и вернуть True. Новое ДЗ — False (дальше обычный черновик)."""
    names = class_subjects(cid, NOW().date())
    intent, sure = questions.rules(text)
    plain_task = intent == "add" and not sure and not questions.ASKING.search(text) and (
        subjects_in(text, names) or subjects_typo(text, names))  # «физика к четвергу выучить формулы» — сразу черновик
    only = not sure and only_subject(text, names)  # «а по алгебре?» правила и так понимают
    last = _last_q.get(chat_id)
    if only:  # «физика» после «кто ведёт …?» — тот же вопрос про этот предмет; без прошлого вопроса — про ДЗ
        recent = last and time.time() - last[2] < FOLLOW_UP and last[0] not in ("add", "other")
        q = {"intent": last[0] if recent else "homework", "day": None, "subject": only[0], "by": "rules"}
    else:
        q = questions.classify(text, llm=False if plain_task else _llm_with_typing(chat_id), context=context(chat_id, names))
    fixed = questions.fix_typos(text)  # «кабинте хмии» -> «кабинет хмии»: чтобы узнать, где спросили предмет
    if q["intent"] == "add":
        if subjects_in(text, names) or subjects_typo(text, names) or questions.HOMEWORK_TEXT.search(text) or not WORTH or WORTH(text):
            return False  # похоже на ДЗ: черновик, как раньше
        print("ЛС: похоже на болтовню, не разбираю как ДЗ")
        q["intent"] = "other"
    _menu_shown.add(chat_id)
    if q["intent"] in ("cancel", "fix") and _cancel_or_fix(chat_id, text, (q["intent"], True), q):
        return True
    if q["intent"] in ("other", "unclear", "cancel", "fix"):  # cancel/fix без черновика — непонятно, о чём речь
        tg("sendMessage", chat_id=chat_id, reply_markup=MENU,
           text=CAN if q["intent"] == "other" else "Не совсем понял, что нужно 🤔\n\n" + CAN)
        return True
    found = subjects_in(text, names) or (q.get("subject") and subjects_in(q["subject"], names)) or \
        subjects_typo(text, names)
    if not found and q.get("subject"):
        found = [n for n in names if timetable.same_subject(n, q["subject"])]
    today = NOW().date()
    # loose: в вопросе и просто «25» — число месяца («какое расписание 25?»), если это не номер урока или кабинета
    day = questions.parse_day(text, today, loose=True) or \
        (q.get("day") and questions.parse_day(q["day"], today, loose=True))
    week = None if day else questions.parse_week(text, today) or (q.get("day") and questions.parse_week(q["day"], today))
    brk = not day and not week and questions.AFTER_BREAK.search(text)
    last = _last_q.get(chat_id)
    if questions.only_day(text, today) and last and time.time() - last[2] < FOLLOW_UP:
        q["intent"] = last[0]  # «расписание на завтра» … «а на 26?» — тоже расписание
        found = found or ([last[1]] if last[1] else [])
    odd = not found and q["intent"] in ("homework", "next", "teacher") and unknown_subject(fixed)
    if odd:  # спросили про предмет, который не узнали: не отвечаем про «любой урок»
        tg("sendMessage", chat_id=chat_id, reply_markup=MENU,
           text=f"Не понял предмет «{odd}». Предметы класса: " + ", ".join(sorted(names)) + ".")
        return True
    subject = found[0] if found else None
    _last_q[chat_id] = (q["intent"], subject, time.time())
    print(f"ЛС: вопрос {q['intent']} ({q['by']}), день {day}, неделя {week}, предмет {found[:1]}")
    if brk:
        day = after_break_day(cid, today)
    if brk and not day:
        answer = "Не нашёл в расписании первый день после каникул: дальше, видимо, ещё не выложили."
    elif week:
        answer = answer_week(q["intent"] if q["intent"] in ("homework", "day") else "schedule", cid, week, subject)
    elif q["intent"] == "day":
        answer = answer_day(cid, day or today, subject)
    elif q["intent"] == "schedule" and subject and day:
        answer = answer_day(cid, day, subject)  # «у нас завтра физра или нет» — есть ли этот урок
    elif q["intent"] == "teacher":
        answer = answer_teacher(cid, subject)
    elif q["intent"] == "next" and not day and questions.NOW_WORDS.search(fixed):
        answer = answer_now(cid, subject)
    elif q["intent"] == "homework" and day and day < today and ASSIGNED.search(text):
        answer = answer_assigned(cid, day, subject)
    else:
        answer = answer_question(q["intent"], cid, day, subject)
    if q["intent"] == "schedule" and not week and questions.COUNT_LESSONS.search(fixed):
        n = len({(l["start_time"], l["subject_name"]) for l in lessons_now(cid, day or today)})
        if n:
            answer = f"{n} {plural(n, 'урок', 'урока', 'уроков')}. " + answer
    if len(answer) > 4000:  # ДЗ на неделю бывает длинным, а Telegram принимает до 4096 символов
        answer = answer[:3990].rsplit("\n", 1)[0] + "\n…"
    tg("sendMessage", chat_id=chat_id, text=answer, reply_markup=MENU)
    return True


DRAFT_FRESH = 30 * 60  # сколько секунд «забей» и «ой, не на пятницу» относятся к последнему черновику


def last_draft(chat_id):
    """(все черновики, последний черновик этого чата не старше DRAFT_FRESH или None)."""
    drafts = load()
    mine = [d for d in drafts.values() if d["tg"] == chat_id and d.get("at")]
    d = max(mine, key=lambda d: d["at"], default=None)
    return drafts, (d if d and time.time() - d["at"] < DRAFT_FRESH else None)


def context(chat_id, names):
    """Что модель должна знать о разговоре, кроме самого сообщения."""
    now = NOW()
    lines = [f"Сегодня {WD[now.weekday()]} {now:%d.%m.%Y}, {now:%H:%M}.",
             "Предметы класса: " + ", ".join(sorted(names)) + "." if names else ""]
    last = _last_q.get(chat_id)
    if last and time.time() - last[2] < FOLLOW_UP:
        lines.append(f"Перед этим спрашивал: {last[0]}" + (f" ({last[1]})" if last[1] else "") + ".")
    d = last_draft(chat_id)[1]
    if d and d["status"] == "draft":
        it = d["items"][0]
        lines.append(f"Только что прислал задание, бот показал черновик: {it.get('subject') or 'предмет не понят'}"
                     + (f", к {day_label(it['date'])}" if it.get("date") else "") + ", ещё не записано.")
    return "\n".join(l for l in lines if l)


def _cancel_or_fix(chat_id, text, rule, q=None):
    """«забей» — отменить, «ой, не на пятницу а на четверг» — поправить последний черновик.
    rule — (намерение, уверены ли) из questions.rules или от модели. True — ответили."""
    intent, sure = rule
    if intent not in ("cancel", "fix") or not sure:
        return False
    drafts, d = last_draft(chat_id)
    if not d:
        return False  # черновика нет: пусть разбирают как обычное сообщение
    if d["status"] != "draft":
        tg("sendMessage", chat_id=chat_id, text="Последнее задание уже " + (
            "на проверке у модератора" if d["status"] == "moderation" else "записано" if d["status"] == "sent" else
            "отменено") + ": из бота его уже не поменять." + (" Пришли исправленное задание заново." if intent == "fix" else ""))
        return True
    if intent == "cancel":
        d["status"] = "cancelled"
        tg("editMessageText", chat_id=chat_id, message_id=d["preview"], text=preview(d)[0].split("\n\n")[0] + "\n\nОтменено.")
        tg("sendMessage", chat_id=chat_id, text="Хорошо, не записываю.")
    else:
        tail = re.split(r"\bв\s+виду\b|,?\s+а\s+(?=\S)", text, flags=re.I)[-1]  # новое — после «а» или «имел в виду»
        today = NOW().date()
        day = questions.parse_day(tail, today, loose=True) or (
            q and q.get("day") and questions.parse_day(q["day"], today, loose=True))
        subj = subjects_in(tail, d["subjects"]) or subjects_typo(tail, d["subjects"]) or (
            q and q.get("subject") and subjects_in(q["subject"], d["subjects"]))
        if not day and not subj:
            tg("sendMessage", chat_id=chat_id, text="Не понял, что поправить. Выбери кнопками под черновиком или "
               "напиши так: «не на пятницу, а на четверг».")
            return True
        for it in d["items"]:
            if subj:
                it["subject"] = subj[0]
            if day:
                it["date"] = day.isoformat()
                it.pop("date_source", None)
            elif subj:
                it.pop("date", None)  # другой предмет — ищем его ближайший урок
            resolve(d, it)
        body, kb = preview(d)
        tg("editMessageText", chat_id=chat_id, message_id=d["preview"], text=body, reply_markup=kb)
        tg("sendMessage", chat_id=chat_id, text="Поправил черновик выше 👆")
    drafts[d["id"]] = d
    save(drafts)
    return True


def plural(n, one, few, many):
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


ONLY_FILL = {"а", "и", "ну", "по", "про", "у", "ок", "тогда", "это"}


def only_subject(text, names):
    """Сообщение — только предмет («физика», «а по химии?»): [название] или []."""
    words = [w for w in re.findall(r"[а-яё.\-]+", (text or "").lower()) if w not in ONLY_FILL]
    if not words or len(words) > 2 or re.search(r"\d", text or ""):
        return []
    if not all(subjects_in(w, names) or subjects_typo(w, names) for w in words):
        return []  # «где физика» — не только предмет
    found = subjects_in(text, names) or subjects_typo(text, names)
    return found[:1] if len(found) == 1 else []


def answer_teacher(cid, subject):
    """«Кто ведёт английский»: учителя ближайшего урока предмета (при замене — и обычный учитель)."""
    if not subject:
        return "Про какой предмет? Например: «кто ведёт английский»."
    d, l = upcoming(cid, subject, NOW())
    if not l:  # дальше расписание не выложено — смотрим прошедшие уроки
        today = NOW().date()
        d, l = next(((today - timedelta(days=k), x) for k in range(1, 15) for x in lessons_on(cid, today - timedelta(days=k))
                     if timetable.same_subject(x["subject_name"], subject)), (None, None))
    if not l:
        return f"Не нашёл уроков «{subject}» в расписании."
    usual = l.get("usual_teachers")
    who = ", ".join(usual or l.get("teachers") or [])
    if not who:
        return f"{l['subject_name']}: учитель в расписании не указан."
    out = f"{l['subject_name']} ведёт {who}."
    if usual and l.get("teachers"):
        out += f" На ближайшем уроке ({when(d, NOW().date())}) замена: {', '.join(l['teachers'])}."
    return out


def answer_now(cid, subject=None):
    """«Какой урок сейчас», «где сейчас 11б»: идущий урок, а на перемене — следующий."""
    now = NOW()
    hm = now.strftime("%H:%M")
    cur = next((l for l in lessons_now(cid, now.date()) if l["start_time"][:5] <= hm < (l.get("end_time") or "")[:5]
                and (subject is None or timetable.same_subject(l["subject_name"], subject))), None)
    if cur:
        room = f", кабинет {cur['cabinet']}" if cur.get("cabinet") else ""
        return f"Сейчас {cur['subject_name']}{room}, до {cur['end_time'][:5]}."
    return "Сейчас урока нет. " + answer_question("next", cid, None, subject)


ASSIGNED = re.compile(r"задал|задавал|дали|давали", re.I)  # «что задали вчера» — ДЗ с уроков того дня


def _llm_with_typing(chat_id):
    def ask(text, ctx=""):
        done = typing(chat_id)
        try:
            return questions.llm_intent(text, ctx)
        finally:
            done()
    return ask


def typing(chat_id):
    """«Печатает…» в Telegram гаснет через 5 секунд, а модель думает дольше: повторяем, пока не ответим."""
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                tg("sendChatAction", chat_id=chat_id, action="typing")
            except Exception:
                pass
            stop.wait(4)
    threading.Thread(target=loop, daemon=True).start()
    return stop.set


def _file_labels(paths, names, text, cls):
    """Метки файлов черновика: подпись, имя, класс. Без модели и без чтения содержимого."""
    out = []
    for i, p in enumerate(paths or []):
        name = names[i] if i < len(names) else Path(p).name
        try:
            out.append(labels_mod.label(p, name, "", caption=text, chat="ЛС", chat_class=cls, model=False))
        except Exception as e:  # метки — не повод терять черновик
            print("ЛС: метки файла не получились:", repr(e))
    return out


def _auto_ok(d):
    """Записать без подтверждения? Только учителю, только с файлами и только при high.

    Уверенность high у файла — это когда предмет и тип сошлись без модели (подпись/имя/класс).
    Ученик всегда через черновик и модерацию; учитель со спорными метками — тоже через кнопку.
    """
    return bool(AUTO_SUBMIT and d["user"]["role"] == "teacher" and d.get("files")
                and d.get("file_labels")
                and all(x.get("confidence") == "high" for x in d["file_labels"])
                and all(it.get("lesson") for it in d["items"]))


def _draft(msg, chat_id, text, user, cls, cid):
    posted = datetime.fromtimestamp(msg["date"]).strftime("%Y-%m-%dT%H:%M:%S")
    names = class_subjects(cid, date.fromisoformat(posted[:10]))
    m = {"chat": "ЛС", "id": msg["message_id"], "date": posted, "author": "?", "author_id": None, "text": text,
         "links": [], "files": [], "reply_to": None, "forwarded": False, "message_ids": [msg["message_id"]]}
    d = {"id": secrets.token_hex(4), "tg": chat_id, "msg_id": msg["message_id"], "posted": posted,
         "user": user, "cls": cls, "cid": cid, "subjects": names, "status": "draft", "at": time.time(),
         "items": understand(m, cls, subjects_in(text, names) or subjects_typo(text, names))}
    p = _pending.pop(chat_id, None)
    if p and time.time() - p["at"] < PENDING:  # файлы, присланные до задания
        d["files"], d["names"] = p["files"], p["names"]
    if files_of(msg):
        paths, fnames = fetch_files(msg)
        d["files"], d["names"] = d.get("files", []) + paths, d.get("names", []) + fnames
        d["group"] = msg.get("media_group_id")
    # Классификация файла смотрит и на содержимое, и на контекст: подпись («физика к пятнице»)
    # и класс из профиля. chat_subjects здесь не передаём: в ЛС это весь список предметов
    # класса, а не тема чата — подсказкой он быть не может.
    for path_ in d.get("files") or []:
        file_queue.enqueue(path_, Path(path_).name, source="telegram_dm", path=path_,
                           caption=text, chat="ЛС", chat_class=cls)
    if d.get("files"):
        # Метки без модели и без чтения файла: подпись + имя + класс. Дёшево — и сразу видно,
        # хватает ли уверенности, чтобы записать без кнопки (запись без подтверждения — только
        # учителю и только при high, см. _auto_ok).
        d["file_labels"] = _file_labels(d["files"], d.get("names") or [], text, cls)
    for it in d["items"]:
        resolve(d, it)
    if _auto_ok(d):
        d["preview"] = tg("sendMessage", chat_id=chat_id,
                          text="📎 Файл понял сам, записываю без подтверждения…")["message_id"]
        drafts = load()
        drafts[d["id"]] = d
        save(drafts)
        submit(d)
        return
    body, kb = preview(d)
    d["preview"] = tg("sendMessage", chat_id=chat_id, text=body, reply_markup=kb)["message_id"]
    drafts = load()
    drafts[d["id"]] = d
    save(drafts)
    if chat_id not in _menu_shown and user["role"] == "student":  # прислал ДЗ сразу и ещё не видел кнопок (они для учеников)
        _menu_shown.add(chat_id)
        tg("sendMessage", chat_id=chat_id, reply_markup=MENU,
           text="Внизу кнопки: домашка на завтра, расписание на сегодня и где следующий урок.")


def on_button(cb):
    """Нажатие кнопки под черновиком: dm:<id>:ok | no | s:<предмет> | d:<находка>:<дата>."""
    parts = (cb.get("data") or "").split(":")
    if parts[0] != "dm" or len(parts) < 3:
        return False
    drafts = load()
    d = drafts.get(parts[1])
    if not d or d["tg"] != cb["from"]["id"] or d["status"] != "draft":
        tg("answerCallbackQuery", callback_query_id=cb["id"], text="Этот черновик уже не активен")
        return True
    act = parts[2]
    note = None
    if act == "no":
        d["status"] = "cancelled"
        tg("editMessageText", chat_id=d["tg"], message_id=d["preview"], text=preview(d)[0].split("\n\n")[0] + "\n\nОтменено.")
    elif act == "s":
        subject = d["subjects"][int(parts[3])]
        for it in d["items"]:
            if not it.get("subject"):
                it["subject"] = subject
                resolve(d, it)
    elif act == "d":
        it = d["items"][int(parts[3])]
        it["date"] = parts[4]
        it.pop("date_source", None)
        resolve(d, it)
    elif act == "ok" and all(it.get("lesson") for it in d["items"]):
        note = submit(d)
    if d["status"] == "draft":
        body, kb = preview(d)
        tg("editMessageText", chat_id=d["tg"], message_id=d["preview"], text=body, reply_markup=kb)
    tg("answerCallbackQuery", callback_query_id=cb["id"], **({"text": note} if note else {}))
    drafts[d["id"]] = d
    save(drafts)
    return True


def item_for(d, i, it):
    """Находка в том виде, в каком её ждут backend_api.send и бот-модератор."""
    u = d["user"]
    return {"type": it["type"], "summary": it["summary"], "quote": it["quote"], "date": it["date"],
            "class": d["cls"], "subject": it["lesson"]["subject"], "due_lesson": {"start": it["lesson"]["start"]},
            "via": "dm", "author_user_id": u["user_id"], "author_role": u["role"], "author_login": u["login"],
            "chat": f"личные сообщения боту ({u['role']} {u['login']})", "message_id": f"{d['msg_id']}.{i}",
            "sent_at": d["posted"], "posted": d["posted"][:10], "notify": d["tg"], "status": "new",
            **({"file_paths": d["files"], "files": d["names"]} if i == 0 and d.get("files") else {})}


def submit(d):
    """«Записать»: учитель — сразу в бэкенд, ученик — через бота-модератора. -> подсказка на кнопку."""
    global _quiet
    waiting = []
    for i, it in enumerate(d["items"]):
        item = item_for(d, i, it)
        if d["user"]["role"] == "student" and MODERATE:
            chat_moderation.push(item)
            continue
        _quiet = True  # о записанном сейчас человек узнает из черновика, отдельное «записал» не нужно
        try:
            why = backend_api.send(f"dm:{d['tg']}:{item['message_id']}", item)
        finally:
            _quiet = False
        if why:
            waiting.append(f"{i + 1}: {why}")
    head = preview(d)[0].split("\n\n")[0]
    if d["user"]["role"] == "student" and MODERATE:
        d["status"] = "moderation"
        text = head + "\n\nОтправил на проверку. Когда запишут, напишу."
    else:
        d["status"] = "sent"
        text = head + ("\n\nЗаписал ✅" if not waiting else
                       "\n\nПока не записалось (" + "; ".join(waiting) + "). Попробую ещё раз через 10 минут и напишу.")
    tg("editMessageText", chat_id=d["tg"], message_id=d["preview"], text=text)
    return "Отправлено" if d["status"] == "moderation" else ("Записано" if not waiting else "Ждёт сервера")


_quiet = False


def on_sent(key, it, lesson):
    """backend_api записал ДЗ из лички позже, чем нажали «Записать» (после проверки модератором или повторной
    попытки): пишем тому, кто прислал, что и куда записано."""
    if it.get("via") != "dm" or not it.get("notify") or not API or _quiet:
        return
    tg("sendMessage", chat_id=it["notify"],
       text=f"✅ Записал: {KINDS.get(it['type'], 'ДЗ')}, {lesson['subject_name']}, к {day_label(it['date'])}:\n{it['summary']}")
