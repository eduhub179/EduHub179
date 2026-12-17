"""Сравнение моделей на сообщениях в личку (dm_intents.tsv): угадала ли модель намерение и сколько думала.

  cd EduHub179/agent && ../agent/.venv/bin/python tests/eval_dm_intents.py qwen2.5:7b qwen3.5:4b qwen3.5:9b

Две оценки: «модель» — только модель на всех сообщениях (насколько она умная сама по себе),
«бот» — как в боте: уверенные правила, остальное модели. Нужна Ollama (OLLAMA_URL).
Время честное только для первого прогона модели: Ollama грузит её в память при первом запросе (его не считаем).
"""
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from eduhub_agent.telegram import questions  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CTX = "Сегодня пн 19.10.2099, 15:00.\nПредметы класса: Алгебра, Английский язык, Биология, География, Геометрия, " \
      "Информатика, История, Литература, Русский язык, Физика, Физкультура, Химия."
DRAFT = "\nТолько что прислал задание, бот показал черновик: Физика, к чт 22.10, ещё не записано."


def rows():
    with open(os.path.join(HERE, "dm_intents.tsv"), encoding="utf-8") as f:
        lines = [l for l in f if not l.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t"))


def run(model):
    questions.MODEL = model
    data = rows()
    questions.llm_intent("привет", CTX)  # загрузка модели в память — не считаем
    alone = bot = 0
    times, wrong = [], []
    for r in data:
        ok = r["intent"].split("|")
        ctx = CTX + (DRAFT if r["draft"] else "")
        t0 = time.time()
        try:
            got = questions.llm_intent(r["text"], ctx)["intent"]
        except Exception as e:
            got = f"ошибка {e!r}"[:40]
        times.append(time.time() - t0)
        alone += got in ok
        intent, sure = questions.rules(r["text"])
        final = intent if sure else got if not got.startswith("ошибка") else intent or "other"
        bot += final in ok
        if final not in ok:
            wrong.append(f"   {r['text']!r}: нужно {r['intent']}, бот {final} ({'правила' if sure else 'модель'})")
    n = len(data)
    times.sort()
    print(f"{model}: модель одна {alone}/{n}, бот (правила+модель) {bot}/{n}, "
          f"время среднее {sum(times) / n:.1f} с, медиана {times[n // 2]:.1f} с, худшее {times[-1]:.1f} с")
    print("\n".join(wrong))
    return model, alone, bot, n, sum(times) / n


if __name__ == "__main__":
    models = sys.argv[1:] or [questions.MODEL]
    res = [run(m) for m in models]
    print("\nИтог:")
    for m, a, b, n, t in res:
        print(f"  {m:24} модель {a}/{n}  бот {b}/{n}  {t:.1f} с/сообщение")
