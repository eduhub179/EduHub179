"""Проверка dm.py (ДЗ из лички боту) на поддельном бэкенде и поддельном Telegram.
Запуск: python3 test_dm.py  (ни Telegram, ни Ollama, ни настоящий бэкенд не нужны).
Модель подменена: отвечает заранее заданными находками или «не отвечает»."""
import json
import os
import sys
import tempfile
import threading
import uuid
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

CLASS, STUDENT, TEACHER = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
GRAD = date.today().year + (1 if date.today().month >= 9 else 0)  # год выпуска нынешних 11-х
KEY = "test-agent-key"
USERS = {111: {"user_id": STUDENT, "login": "student.test", "role": "student", "class_id": CLASS},
         222: {"user_id": TEACHER, "login": "teacher.test", "role": "teacher", "class_id": None}}
LESSONS = {  # дата -> уроки 11Б; сообщения пишут в пн 2099-10-19
    "2099-10-20": [{"id": str(uuid.uuid4()), "start_time": "09:00", "end_time": "09:45", "subject_name": "Физика",
                    "cabinet": "305"},
                   {"id": str(uuid.uuid4()), "start_time": "09:55", "end_time": "10:40", "subject_name": "Алгебра"}],
    "2099-10-22": [{"id": str(uuid.uuid4()), "start_time": "11:00", "end_time": "11:45", "subject_name": "Физика"}],
    "2099-10-23": [{"id": str(uuid.uuid4()), "start_time": "10:00", "end_time": "10:45", "subject_name": "Алгебра"}],
}
HOMEWORK = {}  # lesson_instance_id -> {"id", "text", "created_by", "created_by_role"}
FILES = []  # загруженные файлы: {"lesson", "name", "bytes", "by"}


class Api(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path.startswith("/api/telegram/users/"):
            if self.headers.get("X-Agent-Key") != KEY:
                return self.answer(401, {"error": "Agent key required"})
            user = USERS.get(int(u.path.rsplit("/", 1)[1]))
            return self.answer(200, user) if user else self.answer(404, {"error": "Telegram account is not linked"})
        if u.path == "/api/classes":
            return self.answer(200, {"classes": [
                {"id": CLASS, "graduation_year": GRAD, "letter": "б", "name": f"{GRAD}б", "is_active": True}]})
        if u.path != "/api/classes/schedule/day" or q["class_id"] != [CLASS]:
            return self.answer(404, {"error": "Class not found"})
        day = q["date"][0]
        out = []
        for l in LESSONS.get(day, []):
            hw = HOMEWORK.get(l["id"])
            out.append({"cabinet": None, "teachers": [], **l, "homework": hw and {"id": hw["id"], "text": hw["text"]}})
        self.answer(200, {"date": day, "lessons": out})

    def do_POST(self):
        if self.path.startswith("/api/lessons/"):  # файл к уроку (multipart, поле file)
            lesson = self.path.split("/")[3]
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            head, data = raw.split(b"\r\n\r\n", 1)
            name = head.split(b'filename="')[1].split(b'"')[0].decode()
            FILES.append({"lesson": lesson, "name": name, "bytes": data.rsplit(b"\r\n--", 1)[0],
                          "by": self.headers.get("X-Agent-On-Behalf-Of")})
            if lesson not in HOMEWORK:
                HOMEWORK[lesson] = {"id": str(uuid.uuid4()), "text": ""}
            return self.answer(200, {"homework_id": HOMEWORK[lesson]["id"], "homework_created": False,
                                     "file": {"id": str(uuid.uuid4()), "file_name": name}})
        b = self.body()
        if b["lesson_instance_id"] in HOMEWORK:
            return self.answer(409, {"error": "Homework already exists for this lesson"})
        HOMEWORK[b["lesson_instance_id"]] = {"id": str(uuid.uuid4()), "text": b["text_content"],
                                             "created_by": b["created_by"], "created_by_role": b["created_by_role"]}
        self.answer(200, {"id": HOMEWORK[b["lesson_instance_id"]]["id"]})

    def do_PATCH(self):
        hid = self.path.split("/")[3]
        hw = next(h for h in HOMEWORK.values() if h["id"] == hid)
        hw["text"] = self.body()["text_content"] or ""
        self.answer(200, {"id": hid})


def main():
    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ.update(API_URL=f"http://127.0.0.1:{server.server_port}", AGENT_KEY=KEY, LOGIN_BOT="@EduHub179Bot")
    os.environ.pop("AGENT_USER_ID", None)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # корень agent/
    home = tempfile.mkdtemp()
    os.chdir(home)  # рабочие файлы — во временной папке
    os.environ["EDUHUB_AGENT_HOME"] = home  # черновики и очередь — во временной папке
    sys.path.insert(0, here)
    from eduhub_agent.telegram import chat_agent
    from eduhub_agent.telegram import dm

    sent = []  # что бот отправил в Telegram

    def tg(method, **p):
        sent.append((method, p))
        return {"message_id": 900 + len(sent)} if method == "sendMessage" else True
    dm.tg = tg
    answers = []  # что «скажет модель» на следующее сообщение; исключение — модель не ответила

    def parse(m, chat):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return chat_agent.refine(m, a)
    dm.setup("https://api.telegram.org/botTEST/", parse, moderate=False)
    pushed = []
    dm.chat_moderation.push = pushed.append

    ok = total = 0

    def check(name, cond):
        nonlocal ok, total
        total += 1
        print(("OK  " if cond else "FAIL") + " " + name)
        ok += bool(cond)

    ts = datetime(2099, 10, 19, 15, 0).timestamp()
    n = [0]

    def write(tg_id, text, answer=None, extra=None):
        n[0] += 1
        sent.clear()
        if answer is not None:
            answers.append(answer)
        msg = {"message_id": n[0], "date": ts, "chat": {"id": tg_id, "type": "private"}, "from": {"id": tg_id}}
        if extra:  # файл или фото: текст тогда — подпись
            msg.update(extra)
            if text:
                msg["caption"] = text
        else:
            msg["text"] = text
        dm.on_message(msg)
        return "\n".join(p.get("text", "") for _, p in sent)

    def fake_download(api, file_id, dest, name):  # вместо скачивания из Telegram: содержимое файла — его file_id
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, dm.attachments.safe_name(name))
        open(p, "wb").write(file_id.encode())
        return dm.Path(p)
    dm.attachments.download = fake_download
    doc = lambda fid, name: {"document": {"file_id": fid, "file_name": name}}
    photo = lambda fid, group=None: {"photo": [{"file_id": "small"}, {"file_id": fid}],
                                     **({"media_group_id": group} if group else {})}

    def press(tg_id, what, index=None):
        """Нажать кнопку последнего черновика: ok, no, s:<n>, d:<n>:<дата>; или кнопку по подписи."""
        d = list(dm.load().values())[-1]
        sent.clear()
        dm.on_button({"id": "cb", "from": {"id": tg_id}, "data": f"dm:{d['id']}:{what}"})
        return "\n".join(p.get("text", "") for _, p in sent if "text" in p)

    def buttons():
        kb = next((p["reply_markup"] for _, p in reversed(sent) if "inline_keyboard" in p.get("reply_markup", {})),
                  {"inline_keyboard": []})
        return [b["text"] for row in kb["inline_keyboard"] for b in row]

    phys20, alg20 = (l["id"] for l in LESSONS["2099-10-20"])
    phys22, alg23 = LESSONS["2099-10-22"][0]["id"], LESSONS["2099-10-23"][0]["id"]

    out = write(333, "физика к четвергу №5")
    check("не вошёл в основном боте: просим войти там", "@EduHub179Bot" in out and "войди" in out)

    out = write(111, "Физика к четвергу № 5–7 из задачника",
                [{"quote": "Физика к четвергу № 5–7 из задачника", "type": "homework", "summary": "№ 5–7", "date": "2099-10-22"}])
    check("ученик: понял предмет, день и урок", "Физика" in out and "чт 22.10" in out and "11:00" in out)
    check("... и спрашивает «Записать?»", "✅ Записать" in buttons() and "после проверки" not in out)
    out = press(111, "ok")
    hw = HOMEWORK.get(phys22, {})
    check("записано на урок физики в четверг", "№ 5–7" in hw.get("text", ""))
    check("автор — ученик, роль student", hw.get("created_by") == STUDENT and hw.get("created_by_role") == "student")
    check("в тексте нет «Из чата»", "Из чата" not in hw.get("text", ""))
    check("в тексте только задание, без предмета и дня", hw.get("text", "").strip() == "№ 5–7 из задачника")
    check("task_only: «геометрия в чт 12 номер» -> «12 номер»",
          dm.task_only("геометрия в чт 12 номер", ["Геометрия"]) == "12 номер")
    check("task_only: «химические реакции» не трогаем",
          dm.task_only("химические реакции выучить", ["Химия"]) == "химические реакции выучить")
    check("в черновике «Записал»", "Записал" in out)
    check("отдельного «✅ Записал» не пришло (уже видно в черновике)", not any(p.get("chat_id") == 111 and
          m == "sendMessage" for m, p in sent))

    out = write(111, "алгебра № 100 к следующему уроку", ConnectionError("Ollama"))
    check("модель не ответила: всё сообщение — одно ДЗ, к ближайшему уроку", "Алгебра" in out and "вт 20.10" in out
          and "ближайший" in out)
    press(111, "ok")
    check("... записано на алгебру во вторник", "№ 100" in HOMEWORK.get(alg20, {}).get("text", ""))

    out = write(111, "сделать упр. 5", [{"quote": "сделать упр. 5", "type": "homework", "summary": "упр. 5", "date": None}])
    check("предмет непонятен: кнопки с предметами класса", "Не понял предмет" in out and {"Физика", "Алгебра"} <= set(buttons())
          and "✅ Записать" not in buttons())
    d = list(dm.load().values())[-1]
    press(111, f"s:{d['subjects'].index('Физика')}")
    check("выбрал физику: ближайший урок вт 20.10", "вт 20.10" in sent[0][1]["text"] and "✅ Записать" in buttons())
    press(111, "ok")
    check("... записано", "упр. 5" in HOMEWORK.get(phys20, {}).get("text", ""))

    out = write(111, "физика к пятнице лабораторная 3",
                [{"quote": "физика к пятнице лабораторная 3", "type": "homework", "summary": "лаба 3", "date": "2099-10-23"}])
    check("в пятницу физики нет: предлагает ближайшие дни", "нет урока" in out and buttons()[:2] == ["вт 20.10", "чт 22.10"])
    press(111, "d:0:2099-10-22")
    press(111, "ok")
    t = HOMEWORK[phys22]["text"]
    check("выбрал четверг: дописано к уже записанному ДЗ", "№ 5–7" in t and "лабораторная 3" in t)

    out = write(222, "алгебра к пятнице стр. 40")
    check("учитель без класса в тексте: просим написать класс", "класс" in out and not dm.load().get("x"))
    out = write(222, "11Б алгебра к пятнице стр. 40, № 3",
                [{"quote": "алгебра к пятнице стр. 40, № 3", "type": "homework", "summary": "стр. 40, № 3", "date": "2099-10-23"}])
    check("учитель: класс из текста, урок алгебры в пятницу", "(11Б)" in out and "пт 23.10" in out)
    press(222, "ok")
    hw = HOMEWORK.get(alg23, {})
    check("автор — учитель, роль teacher", hw.get("created_by") == TEACHER and hw.get("created_by_role") == "teacher")

    out = write(111, "физика к четвергу выучить формулы",
                [{"quote": "физика к четвергу выучить формулы", "type": "homework", "summary": "формулы", "date": "2099-10-22"}])
    out = press(222, "ok")
    check("чужой черновик нажать нельзя", "не активен" in out and "формулы" not in HOMEWORK[phys22]["text"])

    # файлы и фото в личке
    out = write(111, "физика к четвергу лаба 4", [{"quote": "физика к четвергу лаба 4", "type": "homework",
                                                  "summary": "лаба 4", "date": "2099-10-22"}], doc("pdf-1", "лаба4.pdf"))
    check("файл с подписью: черновик ДЗ и в нём файл", "чт 22.10" in out and "📎 лаба4.pdf" in out and "✅ Записать" in buttons())
    press(111, "ok")
    f = FILES[-1] if FILES else {}
    check("... после «Записать» файл загружен к уроку от имени ученика", f.get("lesson") == phys22
          and f.get("bytes") == b"pdf-1" and f.get("name").endswith("лаба4.pdf") and f.get("by") == STUDENT
          and "лаба 4" in HOMEWORK[phys22]["text"])

    out = write(111, "", None, photo("ph-1"))
    check("фото без подписи: просим написать задание, черновика нет", "Файл получил" in out and "Записать" not in out)
    out = write(111, "алгебра к пятнице № 9", [{"quote": "алгебра к пятнице № 9", "type": "homework", "summary": "№ 9",
                                               "date": "2099-10-23"}])
    check("следующее сообщение — задание к этому фото, а не вопрос", "пт 23.10" in out and "📎 фото.jpg" in out)
    press(111, "ok")
    check("... фото загружено к уроку алгебры", any(f["lesson"] == alg23 and f["bytes"] == b"ph-1" for f in FILES))

    write(111, "физика к четвергу задачи на фото", [{"quote": "физика к четвергу задачи на фото", "type": "homework",
                                                     "summary": "задачи на фото", "date": "2099-10-22"}], photo("al-1", "g1"))
    out = write(111, "", None, photo("al-2", "g1"))
    d = list(dm.load().values())[-1]
    check("альбом: второе фото добавилось к черновику первого", d["names"] == ["фото.jpg", "фото.jpg"]
          and len(d["files"]) == 2 and "Файл получил" not in out)
    before = len(FILES)
    press(111, "ok")
    check("... оба фото альбома загружены", sorted(f["bytes"] for f in FILES[before:]) == [b"al-1", b"al-2"])

    out = write(333, "", None, doc("x", "x.pdf"))
    check("файл от того, кто не вошёл: просим войти", "@EduHub179Bot" in out and not dm._pending.get(333))
    check("в карточке модератора видны файлы",
          dm.chat_moderation.fields(dm.item_for(d, 0, d["items"][0]))["files"] == "фото.jpg, фото.jpg")

    dm.MODERATE = True
    out = write(111, "физика к четвергу выучить формулы",
                [{"quote": "физика к четвергу выучить формулы", "type": "homework", "summary": "формулы", "date": "2099-10-22"}])
    check("с ботом-модератором ученик видит «после проверки»", "после проверки" in out)
    out = press(111, "ok")
    check("ДЗ ученика ушло на проверку, в бэкенд пока нет", len(pushed) == 1 and "формулы" not in HOMEWORK[phys22]["text"]
          and "на проверку" in out)
    it = pushed[0]
    check("в карточке модератора есть всё для записи", it["author_user_id"] == STUDENT and it["class"] == "11Б"
          and it["subject"] == "Физика" and it["date"] == "2099-10-22")
    sent.clear()
    dm.backend_api.send("mod:1", it)  # модератор подтвердил (moderator.send_to_server)
    check("после подтверждения записано от имени ученика", "формулы" in HOMEWORK[phys22]["text"])
    check("... и ученику пришло «✅ Записал»", any(p.get("chat_id") == 111 and "✅ Записал" in p["text"] for _, p in sent))

    # кнопки внизу: ДЗ на завтра, расписание на сегодня, где следующий урок
    menu = lambda: any(p.get("reply_markup") == dm.MENU for _, p in sent)
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)  # пн, уроков нет; завтра физика (каб. 305) и алгебра
    out = write(111, "/start")
    check("подсказка показывает кнопки внизу", menu() and "расписание" in out)
    out = write(111, dm.B_TODAY)
    check("расписание на сегодня: уроков нет", "уроков нет" in out and menu())
    HOMEWORK[alg20] = {"id": str(uuid.uuid4()), "text": "№ 101–104", "created_by": TEACHER, "created_by_role": "teacher"}
    out = write(111, dm.B_HW)
    check("ДЗ на завтра: алгебра с текстом", out.startswith("ДЗ на завтра") and "Алгебра: № 101–104" in out)
    out = write(111, dm.B_NEXT)
    check("следующий урок завтра: физика, кабинет 305", "Физика" in out and "09:00" in out and "305" in out)
    dm.NOW = lambda: datetime(2099, 10, 20, 9, 30)  # вт, идёт физика
    out = write(111, dm.B_TODAY)
    check("расписание на сегодня: оба урока с кабинетом", "09:00 Физика, каб. 305" in out and "09:55 Алгебра" in out)
    out = write(111, dm.B_NEXT)
    check("следующий урок сегодня: алгебра, кабинет не указан", "Алгебра, сегодня в 09:55" in out and "не указан" in out)
    out = write(111, dm.B_HW)
    check("ДЗ на ближайший учебный день (чт), если завтра уроков нет", out.startswith("ДЗ на чт 22.10") and "Физика:" in out)
    out = write(222, dm.B_HW)
    check("учителю кнопки пока не работают, так и говорим", "только для учеников" in out)
    out = write(111, dm.B_ADD)
    check("«Добавить ДЗ» — подсказка, черновик не создаётся", "Пришли сюда домашку" in out and "Записать" not in out)

    # вопросы своими словами: правила, а если не уверены — модель (подменена); ответ — из расписания
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)  # пн
    asked = []

    def llm(text, ctx=""):
        asked.append(text)
        a = llm_answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    dm.questions.llm_intent = llm
    llm_answers = []
    out = write(111, "что задали по алгебре?")
    check("«что задали по алгебре?» — ДЗ ближайшей алгебры, без модели",
          out.startswith("Алгебра (завтра): № 101–104") and not asked)
    out = write(111, "расписание на четверг")
    check("«расписание на четверг» — уроки чт, дата один раз", out.strip().startswith("Чт 22.10:") and "11:00 Физика" in out
          and out.lower().count("22.10") == 1)
    out = write(111, "где физика?")
    check("«где физика?» — когда и кабинет", out.startswith("Физика, завтра в 09:00. Кабинет 305."))
    out = write(111, "когда алгерба")
    check("«когда алгерба» — опечатка, урок алгебры", out.startswith("Алгебра, завтра в 09:55"))
    out = write(111, "что по матеше?")
    check("«что по матеше?» — непонятный предмет: переспрашивает", "Не понял предмет «матеше»" in out and "Физика" in out)
    check("опечатка в сокращении: «физрв» = физкультура",
          dm.subjects_typo("когда физрв", ["Физика", "Физкультура"]) == ["Физкультура"])
    # опечатки в словах вопроса: раньше «раписание на зватра» без «?» становилось черновиком ДЗ или подсказкой
    out = write(111, "раписание на зватра")
    check("«раписание на зватра» — расписание на завтра, без модели",
          out.strip().startswith("Завтра") and "09:00 Физика" in out and not asked)
    out = write(111, "кабинте физики")
    check("«кабинте физики» — где урок, а не черновик ДЗ", out.startswith("Физика, завтра в 09:00. Кабинет 305.")
          and "Записать" not in out)
    out = write(111, "когад алгебра")
    check("«когад алгебра» — когда урок", out.startswith("Алгебра, завтра в 09:55"))
    out = write(111, "дмашка на завтра")
    check("«дмашка на завтра» — ДЗ на завтра", out.startswith("ДЗ на завтра") and "Алгебра: № 101–104" in out)
    out = write(111, "чо задоли по физеке")
    check("«чо задоли по физеке» — ДЗ по физике", out.startswith("Физика (завтра)"))
    check("опечатка в окончании: «по руссому» = Рус.яз",
          dm.subjects_typo("что по руссому", ["Рус.яз", "Физика"]) == ["Рус.яз"])
    check("«задачи» не правится в «задали», «завтрак» — не «завтра»",
          dm.questions.fix_typos("решить задачи на завтрак") == "решить задачи на завтрак")
    check("правка опечаток: «следущий урок во скольок»",
          dm.questions.fix_typos("следущий урок во скольок") == "следующий урок во сколько")
    out = write(111, "дз на субботу")
    check("«дз на субботу» — уроков нет", "уроков нет" in out)
    out = write(111, "привет")
    check("«привет» — что умею, без черновика", out.startswith("Я умею") and "Записать" not in out)
    llm_answers.append({"intent": "schedule", "day": "пятница", "subject": None})
    out = write(111, "а что у нас интересного в пятницу?")
    check("непонятное правилам спрашиваем у модели: расписание пт", asked and "10:00 Алгебра" in out)
    llm_answers.append(ConnectionError("Ollama"))
    out = write(111, "а что там завтра интересного?")
    check("модель не ответила — подсказка, не падаем", out.strip().startswith("Я умею"))
    answers.append([{"quote": "алгебра к пятнице № 7", "type": "homework", "summary": "№ 7", "date": "2099-10-23"}])
    out = write(111, "алгебра к пятнице № 7")
    check("задание без вопроса — по-прежнему черновик ДЗ", "✅ Записать" in buttons() and "алгебра к пятнице № 7" not in asked)
    out = write(111, "а по алгебре?")
    check("«а по алгебре?» — домашка по алгебре, без модели", out.strip().startswith("Алгебра (завтра)"))
    press(111, "no")

    # нестандартные сообщения: слабые правила спрашивают модель, отмена и правка черновика, учитель, текущий урок
    asked.clear()
    llm_answers.append({"intent": "schedule", "day": "завтра", "subject": "физика"})
    out = write(111, "у нас завтра физика или нет")
    check("«у нас завтра физика или нет» — модель, ответ про физику завтра", asked and "Физика" in out and "Алгебра" not in out
          and "Записать" not in out)
    llm_answers.append({"intent": "homework", "day": "прошлая неделя", "subject": "алгебра"})
    out = write(111, "я болел, что было по алгебре на прошлой неделе")
    check("«что было на прошлой неделе» без «?» — не черновик ДЗ", "Записать" not in out and "Не понял предмет" not in out)
    llm_answers.append({"intent": "unclear", "day": None, "subject": None})
    out = write(111, "ну короче там это самое")
    check("модель не поняла — переспрашиваем", out.strip().startswith("Не совсем понял") and "Я умею" in out)
    asked.clear()
    out = write(111, "физика к четвергу выучить формулы")
    check("задание с предметом без вопроса — черновик без модели", "Записать" in out and not asked)
    out = write(111, "забей, не надо записывать")
    d = list(dm.load().values())[-1]
    check("«забей» — последний черновик отменён", d["status"] == "cancelled" and "не записываю" in out)
    out = write(111, "забей")
    check("отменять уже нечего — честно говорим", "отменено" in out)
    out = write(111, "физика к четвергу выучить формулы")
    out = write(111, "ой, не на четверг а на вторник")
    d = list(dm.load().values())[-1]
    check("«ой, не на четверг а на вторник» — черновик перенесён на вт 20.10", d["status"] == "draft"
          and d["items"][0]["date"] == "2099-10-20" and "Поправил" in out and "вт 20.10" in out)
    out = write(111, "нет, я имел в виду алгебру")
    d = list(dm.load().values())[-1]
    check("«я имел в виду алгебру» — другой предмет, его ближайший урок", d["items"][0]["subject"] == "Алгебра"
          and d["items"][0]["date"] == "2099-10-20")
    press(111, "no")
    LESSONS["2099-10-20"][0]["teachers"] = ["Петров Пётр"]
    out = write(111, "кто ведет физику")
    check("«кто ведет физику» — учитель ближайшего урока", out.startswith("Физика ведёт Петров Пётр") and not asked)
    out = write(111, "кто ведет химию")
    check("«кто ведет химию» — такого предмета у класса нет: так и говорим", "Не понял предмет «химию»" in out)
    out = write(111, "кто ведет?")
    out = write(111, "физика")
    check("«физика» сразу после вопроса про учителя — учитель физики", out.startswith("Физика ведёт Петров Пётр"))
    LESSONS["2099-10-22"][0]["teachers"] = ["Петров Пётр"]
    dm._days.clear()
    dm.NOW = lambda: datetime(2099, 10, 24, 12, 0)  # сб: дальше уроков нет, физика была в чт
    out = write(111, "кто ведет физику")
    check("уроков впереди нет — учитель с прошедшего урока", out.startswith("Физика ведёт Петров Пётр"))
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    LESSONS["2099-10-20"][0].pop("teachers")
    LESSONS["2099-10-22"][0].pop("teachers")
    dm._days.clear()
    dm.NOW = lambda: datetime(2099, 10, 20, 9, 30)
    out = write(111, "какой урок сейчас")
    check("«какой урок сейчас» — идущий урок", out.startswith("Сейчас Физика, кабинет 305, до 09:45"))
    dm.NOW = lambda: datetime(2099, 10, 20, 9, 50)
    out = write(111, "какой урок сейчас")
    check("на перемене — следующий урок", out.startswith("Сейчас урока нет") and "Алгебра" in out)
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    out = write(111, "сколько завтра уроков")
    check("«сколько завтра уроков» — число и список", out.strip().startswith("2 урока.") and "09:55 Алгебра" in out)
    out = write(111, "помоги решить номер 5 по алгебре")
    check("«помоги решить номер 5» — не ДЗ", out.startswith("Я умею") and "Записать" not in out)
    ctx = dm.context(111, ["Физика", "Алгебра"])
    check("контекст для модели: дата, предметы, прошлый вопрос", "пн 19.10.2099" in ctx and "Алгебра, Физика" in ctx)

    # число месяца без месяца: «на 22», «25-го»; просьбы «что надо сделать», «пришли все дз» — вопрос, а не новое ДЗ
    asked.clear()
    out = write(111, "Привет, скажи что мне надо сделать на 22?")
    check("«что мне надо сделать на 22?» — ДЗ на чт 22.10, не черновик", "чт 22.10" in out and "Записать" not in out
          and "Не понял" not in out and not asked)
    out = write(111, "Пришли все дз по всем предметам на 20")
    check("«пришли все дз по всем предметам на 20» — всё ДЗ на завтра", out.startswith("ДЗ на завтра")
          and "Алгебра: № 101–104" in out and not asked)
    out = write(111, "Какое расписание 22?")
    check("«какое расписание 22?» — уроки чт 22.10, а не сегодня", out.strip().startswith("Чт 22.10:") and "11:00 Физика" in out)
    out = write(111, "Пришли расписание на 23")
    check("«пришли расписание на 23» — уроки пт", "пт 23.10" in out.lower() and "10:00 Алгебра" in out)
    out = write(111, "что задали на 22-е по физике")
    check("«на 22-е по физике» — физика чт", out.startswith("Физика (чт 22.10)"))
    out = write(111, "дз на 23.10")
    check("«дз на 23.10» — вопрос, дата не номер задачи", out.startswith("ДЗ на пт 23.10") or "пт 23.10" in out)
    pd = lambda t, today=date(2026, 11, 22): dm.questions.parse_day(t, today, loose=True)
    check("даты числом: 25-го, 25 числа, 25 ноября, 25/11, 25.11.2026",
          {pd(t) for t in ("на 25-е", "25 числа", "к 25 ноября", "расписание 25/11", "25.11.2026")} == {date(2026, 11, 25)})
    check("«на 3» 28.11 — это 3.12, «на 31» в ноябре — 31.12",
          pd("на 3", date(2026, 11, 28)) == date(2026, 12, 3) and pd("расписание на 31") == date(2026, 12, 31))
    check("«через 2 дня», «через неделю»", pd("расписание через 2 дня") == date(2026, 11, 24)
          and pd("дз через неделю") == date(2026, 11, 29))
    check("номер урока, кабинета, задачи — не дата", pd("где 5 урок?") is None and pd("какой кабинет 25?") is None
          and pd("к 3-му уроку") is None and pd("на 5-й урок что задали?") is None and pd("номер 25?") is None)
    out = write(111, "расписание на неделю")
    check("«расписание на неделю» — все учебные дни", out.startswith("Уроки на") and "Вт 20.10:" in out
          and "Чт 22.10:\n11:00 Физика" in out and "Пт 23.10:" in out)
    out = write(111, "дз на эту неделю")
    check("«дз на эту неделю» — ДЗ по дням", out.startswith("ДЗ на") and "Алгебра: № 101–104" in out)
    out = write(111, "расписание на следующей неделе")
    check("«на следующей неделе» — уроков нет (их нет в расписании)", "уроков нет" in out and "26.10" in out)
    out = write(111, "расписание на двадцать второе")
    check("«на двадцать второе» — чт 22.10", out.strip().startswith("Чт 22.10:"))
    out = write(111, "расписание на завтра")
    out = write(111, "а на 22?")
    check("«а на 22?» после расписания — тоже расписание", out.strip().startswith("Чт 22.10:") and "11:00 Физика" in out)
    dm._last_q.clear()
    out = write(111, "а на 20?")
    check("«а на 20?» без прошлого вопроса — ДЗ", out.startswith("ДЗ на завтра") and "Алгебра: № 101–104" in out)
    dm.NOW = lambda: datetime(2099, 10, 21, 15, 0)  # ср: вчера были физика и алгебра
    out = write(111, "что задали вчера?")
    check("«что задали вчера?» — ДЗ с уроков вт к следующим урокам", out.startswith("Задали вчера")
          and "Физика (к завтра):" in out)
    out = write(111, "расписание на вчера")
    check("«расписание на вчера» — уроки вт", out.strip().startswith("Вчера") and "09:00 Физика" in out)
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    check("«в следующую среду» — среда следующей недели, «в эту пятницу» — этой",
          pd("что в следующую среду?", date(2026, 11, 23)) == date(2026, 12, 2)
          and pd("дз на эту пятницу", date(2026, 11, 23)) == date(2026, 11, 27)
          and dm.questions.rule_intent("расписание на следующую среду") == "schedule")
    check("порядковые словами — только как дата: «к пятому уроку», «вторая задача» — не дата",
          pd("дз на тридцать первое") == date(2026, 12, 31) and pd("к пятому уроку что?") is None
          and dm.questions.rule_intent("вторая задача") == "add")
    out = write(111, "что у нас во вторник?")
    check("«что у нас во вторник?» — уроки вместе с ДЗ, без модели", out.strip().startswith("Завтра, вт 20.10:")
          and "09:00 Физика, каб. 305 — ДЗ: сделать упр. 5" in out and "09:55 Алгебра — ДЗ: № 101–104" in out)
    out = write(111, "расписание через день")
    check("«через день» — послезавтра, ср 21.10", "ср 21.10" in out and "уроков нет" in out)
    out = write(111, "что будет на выходных?")
    check("«что будет на выходных?» — сб и вс", "24.10" in out and "25.10" in out and "нет" in out)
    dm.NOW = lambda: datetime(2099, 10, 21, 15, 0)  # ср: уроки были вчера, после пт расписания нет
    out = write(111, "расписание после каникул")
    check("«после каникул», а расписание дальше не выложено — так и говорим", "после каникул" in out and "Не нашёл" in out)
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    real_on = dm.lessons_on
    dm.lessons_on = lambda cid, d: [] if d.weekday() > 4 or date(2099, 10, 26) <= d <= date(2099, 11, 3) else [{"x": 1}]
    check("первый день после каникул 26.10–3.11 — ср 4.11", dm.after_break_day(CLASS, date(2099, 10, 21)) == date(2099, 11, 4)
          and dm.after_break_day(CLASS, date(2099, 10, 28)) == date(2099, 11, 4))
    dm.lessons_on = real_on
    check("дата не делает задание вопросом и наоборот",
          dm.questions.rule_intent("алгебра к 25-му №5") == "add" and dm.questions.rule_intent("дз по алгебре 7, 9") == "add"
          and dm.questions.rule_intent("скинь домашку") == "homework"
          and dm.questions.rule_intent("что надо сделать по физике?") == "homework")

    # болтовня в личке: фильтр (подменён) — без модели, сразу подсказка; похожее на ДЗ — черновик
    dm.WORTH = lambda text: "главу" in text
    out = write(111, "ну и погодка сегодня жесть")
    check("болтовня без предмета и дня — подсказка, модель не вызывается", out.strip().startswith("Я умею") and not answers)
    answers.append([])
    out = write(111, "прочитай главу пять")
    check("фильтр счёл похожим на ДЗ — черновик с выбором предмета", "Не понял предмет" in out)
    press(111, "no")
    dm.WORTH = None
    answers.append([{"quote": "дз по алгебре номер 7", "type": "homework", "summary": "№ 7", "date": None}])
    out = write(111, "дз по алгебре номер 7")
    check("«дз по алгебре номер 7» — это новое ДЗ, а не вопрос", "✅ Записать" in buttons() and "Алгебра" in out)
    press(111, "no")

    # быстрый путь: короткое сообщение про один предмет — без модели, дату ставят правила
    dm.REFINE = chat_agent.refine
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    out = write(111, "физика к четвергу выучить формулы 3-5")
    d = list(dm.load().values())[-1]
    check("быстрый путь: физика к чт без модели", not answers and d["items"][0]["subject"] == "Физика"
          and d["items"][0]["date"] == "2099-10-22" and "✅ Записать" in buttons())
    press(111, "no")
    out = write(111, "алгебра в пятницу контрольная")
    d = list(dm.load().values())[-1]
    check("быстрый путь: контрольная по алгебре в пт", d["items"][0]["type"] == "test" and d["items"][0]["date"] == "2099-10-23")
    press(111, "no")
    out = write(111, "алгебра к 23-му выучить теорему")
    d = list(dm.load().values())[-1]
    check("быстрый путь: «к 23-му» — пт 23.10, а не ближайший урок", d["items"][0]["date"] == "2099-10-23")
    press(111, "no")
    answers.append([{"quote": "физика §3", "type": "homework", "summary": "§3"},
                    {"quote": "алгебра №7", "type": "homework", "summary": "№7"}])
    out = write(111, "физика §3, алгебра №7")
    check("два предмета — всё-таки модель", not answers and len(list(dm.load().values())[-1]["items"]) == 2)
    press(111, "no")
    dm.REFINE = None

    # опечатки в дне и предмете
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    dm.NOW = lambda: datetime(2099, 10, 21, 15, 0)  # ср: «завтра» был бы четверг
    out = write(111, "дз на вторний")
    check("«дз на вторний» — вторник 27.10, а не «завтра»", "В вт 27.10 уроков нет" in out)
    dm.NOW = lambda: datetime(2099, 10, 19, 15, 0)
    out = write(111, "что по алгерба?")
    check("«что по алгерба?» — алгебра", out.strip().startswith("Алгебра (завтра)"))
    out = write(111, "расписание на четвег")
    check("«расписание на четвег» — четверг", "чт 22.10" in out.lower())

    # сдвоенный урок: одно ДЗ на двух уроках показываем один раз
    real = dm.lessons_now
    dm.lessons_now = lambda cid, d: [{"id": "a", "start_time": "09:00", "subject_name": "Химия", "homework": {"text": "§5"}},
                                     {"id": "b", "start_time": "09:55", "subject_name": "Химия", "homework": {"text": "§5"}}]
    out = dm.answer_question("homework", CLASS, date(2099, 10, 20))
    check("сдвоенная химия — ДЗ один раз", out.count("Химия: §5") == 1)
    dm.lessons_now = real

    # один бот: основной бот (бот Яши) пересылает обновления агенту, тут — его JSON (из теста agent_forward.rs)
    import socket
    import urllib.error
    import urllib.request
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    inbox = chat_agent.listen(f"127.0.0.1:{port}")
    upd = {"message": {"chat": {"id": -1001, "is_forum": False, "title": "Физика 11Б", "type": "supergroup"},
                       "date": 1792400000, "entities": [], "from": {"first_name": "Тест", "id": 42, "is_bot": False},
                       "message_id": 5, "message_thread_id": None, "text": "дз к пятнице §12", "via_bot": None},
           "update_id": 10}

    def post(key):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/telegram/update", data=json.dumps(upd).encode(),
                                     headers={"Content-Type": "application/json", "X-Agent-Key": key})
        try:
            return urllib.request.urlopen(req, timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code
    check("чужой ключ: 403, в очередь не попало", post("wrong") == 403 and inbox.empty())
    check("пересланное обновление принято", post(KEY) == 200)
    got = chat_agent.next_updates(inbox, 1)
    m = got and chat_agent.from_bot(got[0]["message"])
    check("агент читает его как сообщение из чата", m and m["chat"] == "Физика 11Б" and m["text"] == "дз к пятнице §12"
          and m["author_id"] == "user42")

    # учитель + уверенные метки: пишем без кнопки «Записать» (Max, 25.10)
    before = len(FILES)
    hw_before = HOMEWORK.get(phys22, {}).get("text", "")
    out = write(222, "11Б физика к четвергу §12 №5", [{"quote": "11Б физика к четвергу §12 №5",
                                                       "type": "homework", "summary": "§12 №5", "date": "2099-10-22"}],
                doc("auto-1", "ДЗ-15.pdf"))
    check("учитель + high: записал без подтверждения", "Записал" in out and "✅ Записать" not in buttons())
    f = FILES[-1] if len(FILES) > before else {}
    check("... файл загружен к уроку от имени учителя", f.get("lesson") == phys22 and f.get("by") == TEACHER)
    check("... текст домашки дописан", "§12 №5" in HOMEWORK.get(phys22, {}).get("text", "")
          and HOMEWORK.get(phys22, {}).get("text", "") != hw_before)

    out = write(222, "11Б физика к четвергу", [{"quote": "11Б физика к четвергу", "type": "homework",
                                                 "summary": "файл без типа в имени", "date": "2099-10-22"}],
                doc("auto-2", "скан0042.pdf"))
    check("учитель + метки unknown: остаётся черновик с кнопкой", "✅ Записать" in buttons() and "Записал" not in out)

    out = write(111, "физика к четвергу", [{"quote": "физика к четвергу", "type": "homework",
                                            "summary": "ДЗ-16", "date": "2099-10-22"}],
                doc("auto-3", "ДЗ-16.pdf"))
    check("ученик даже с high: черновик и модерация, не авто", "✅ Записать" in buttons() and "Записал" not in out)

    print(f"{ok}/{total}")
    server.shutdown()
    raise SystemExit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
