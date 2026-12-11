"""Проверяет связи и полноту курса. Запуск без зависимостей из любой папки."""
import argparse
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def add(seen, key):
    check(key and key not in seen, f"Пустой или повторный ID {key}")
    seen.add(key)


def strings(obj, names):
    for name in names.split():
        check(isinstance(obj.get(name), str) and obj[name].strip(),
              f"Нет поля {name} в {str(obj)[:80]}")


def code(block):
    if block is not None:
        strings(block, "language code")
        if block["language"] == "python":
            ast.parse(block["code"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true", help="Требовать все 800 вопросов")
    args = parser.parse_args()
    raw = read("questions.json")["sections"]
    catalog = read("course.json")["subjects"]
    bank, chapters = {}, {}
    for section in raw:
        sid = section["id"]
        check(sid not in chapters, f"Повтор раздела {sid}")
        chapters[sid] = set()
        for q in section["questions"]:
            n = q["id"]
            check(n not in bank, f"Повтор вопроса {n}")
            strings(q, "question")
            check(isinstance(q["is_priority"], bool), f"Приоритет {n}")
            code(q["source_code"])
            bank[n] = q
            chapters[sid].add(n)
    check(set(bank) == set(range(1, 801)), "Исходный банк должен содержать №1–800")
    check(set(chapters) == set(range(1, 30)), "Ожидаются 29 исходных разделов")
    check(sum(q["is_priority"] for q in bank.values()) == 241, "Проверь приоритеты")
    subjects, handled, lessons, items, covered, core = (set() for _ in range(6))
    links = {}
    extra = 0
    for sub in catalog:
        name = sub["id"]
        add(subjects, name)
        theory, tests = read(sub["theory_file"]), read(sub["test_file"])
        check(theory["subject_id"] == tests["subject_id"] == name, name)
        check([c["source_section_id"] for c in theory["chapters"]] == sub["source_section_ids"], name)
        wanted, ready = set(), set()
        for ch in theory["chapters"]:
            sid = ch["source_section_id"]
            add(handled, sid)
            check(next(s for s in raw if s["id"] == sid)["subject_id"] == name, name)
            wanted.update(chapters[sid])
            check(ch["status"] in ("planned", "published"), ch["id"])
            if ch["status"] == "planned":
                check(not ch["lessons"], "Незавершённые черновики храни отдельно")
                continue
            chapter_coverage = set()
            for lesson in ch["lessons"]:
                add(lessons, lesson["id"])
                strings(lesson, "title overview practice")
                check(lesson["version"] >= 1 and lesson["concepts"], lesson["id"])
                for part in lesson["concepts"]:
                    cid = part["id"]
                    check(cid not in links, cid)
                    strings(part, "title explanation details common_mistake")
                    strings(part["interview"], "sample_answer follow_up follow_up_answer")
                    example = part["example"]
                    strings(example, "walkthrough")
                    code(example.get("snippet"))
                    if "code" in example:
                        code(example)
                        check("output" in example, cid)
                    else:
                        strings(example, "scenario outcome")
                    table = part.get("table")
                    if table:
                        check(table["columns"] and table["rows"] and all(
                            len(r) == len(table["columns"]) for r in table["rows"]), cid)
                    ids = set(part["source_question_ids"])
                    check(ids and ids <= chapters[sid], cid)
                    links[cid] = (name, lesson["id"], ids)
                    chapter_coverage.update(ids)
            check(chapter_coverage == chapters[sid], f"Пробелы в теории {sid}: {chapters[sid]-chapter_coverage}")
            ready.update(chapter_coverage)
        covered.update(ready)
        for group in ("questions", "extra_practice"):
            for q in tests[group]:
                label, n = q["id"], q["source_question_id"]
                add(items, label)
                strings(q, "prompt")
                check(q["version"] >= 1 and q["type"] == "single_choice", label)
                owner, lesson, ids = links[q["concept_id"]]
                check(owner == name and q["lesson_id"] == lesson and n in ids, label)
                code(q["code"])
                opts = q["options"]
                check(3 <= len(opts) <= 5, label)
                keys, texts = set(), set()
                for opt in opts:
                    strings(opt, "id text explanation")
                    add(keys, opt["id"])
                    add(texts, opt["text"].strip().casefold())
                check(q["correct_option_id"] in keys, label)
                if group == "questions":
                    add(core, n)
                    check(label == f"bank-{n:03}", label)
                    if q["prompt"] != bank[n]["question"]:
                        strings(q, "adaptation_reason")
                    if bank[n]["source_code"]:
                        check(q["code"] == bank[n]["source_code"], label)
                else:
                    extra += 1
        check(core & wanted == ready, f"Проверь основной тест {name}: {(core & wanted) ^ ready}")
        print(f"{sub['title']} — теория и основной тест {len(ready)}/{len(wanted)}")
    check(handled == set(chapters), "Есть главы без раздела")
    print(f"Уроков {len(lessons)}. Теория {len(covered)}/800. Основной тест {len(core)}/800. Практика {extra}.")
    if args.release:
        check(core == covered == set(bank), "Полное покрытие пока не достигнуто")
    print("Структура и связи корректны. Смысл и точность требуют редакторской проверки.")


if __name__ == "__main__":
    main()
