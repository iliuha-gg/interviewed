"""Возобновляемый конвейер учебного контента: проверка, публикация и статус.

Черновик главы хранится в ``content/drafts/chapter-NN.json`` и пополняется
пакетами по 20–30 исходных вопросов. Опубликованные главы живут только в
файлах предметов ``source_materials/source_materials/{theory,tests}``.

Команды (из корня проекта)::

    .venv/bin/python scripts/content_pipeline.py add chapter-02 batch.json
    .venv/bin/python scripts/content_pipeline.py check chapter-02
    .venv/bin/python scripts/content_pipeline.py publish chapter-02
    .venv/bin/python scripts/content_pipeline.py status
"""

from __future__ import annotations

import argparse
import ast
import difflib
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source_materials/source_materials"
DRAFTS = ROOT / "content/drafts"
MANIFEST = ROOT / "content/manifest.json"
SKIPS = ROOT / "content/verification.json"
PROGRESS = ROOT / "docs/CONTENT_PROGRESS.md"
PYTHON = Path(sys.executable)  # .venv локально, интерпретатор CI на GitHub
THIRD_PARTY = re.compile(r"No module named '([\w.]+)'")

type Json = dict[str, Any]


def load(path: Path) -> Any:
    """Читает JSON в UTF-8."""
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, data: Any) -> None:
    """Пишет JSON атомарно и детерминированно: отступ 2, кириллица как есть."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(tmp, path)


@contextmanager
def manifest_lock() -> Iterator[None]:
    """Сериализует обновления манифеста между параллельными авторами."""
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST.with_suffix(".lock"), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def bank() -> tuple[dict[int, Json], dict[int, Json]]:
    """Возвращает исходные вопросы по номеру и разделы по номеру."""
    sections = load(SOURCE / "questions.json")["sections"]
    questions = {q["id"]: q for s in sections for q in s["questions"]}
    return questions, {s["id"]: s for s in sections}


def subjects() -> dict[str, Json]:
    """Предметы каталога по ID."""
    return {s["id"]: s for s in load(SOURCE / "course.json")["subjects"]}


def chapter_meta(chapter_id: str) -> tuple[Json, Json]:
    """Находит предмет и главу каталога по ID главы."""
    for subject in subjects().values():
        theory = load(SOURCE / subject["theory_file"])
        for chapter in theory["chapters"]:
            if chapter["id"] == chapter_id:
                return subject, chapter
    raise SystemExit(f"Глава {chapter_id} не найдена")


def published_ids() -> tuple[set[str], set[str], set[str], list[str]]:
    """ID уроков, концептов, заданий и тексты заданий из опубликованных файлов."""
    lessons, concepts, items, prompts = set(), set(), set(), []
    for subject in subjects().values():
        theory = load(SOURCE / subject["theory_file"])
        for chapter in theory["chapters"]:
            for lesson in chapter["lessons"]:
                lessons.add(lesson["id"])
                concepts.update(c["id"] for c in lesson["concepts"])
        tests = load(SOURCE / subject["test_file"])
        for group in ("questions", "extra_practice"):
            for item in tests[group]:
                items.add(item["id"])
                prompts.append(item["prompt"])
    return lessons, concepts, items, prompts


def text(obj: Json, names: str, where: str, errors: list[str]) -> None:
    """Проверяет непустые строковые поля."""
    for name in names.split():
        value = obj.get(name)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}: нет поля {name}")


def parse(block: Json | None, where: str, errors: list[str]) -> None:
    """Проверяет блок кода так же, как validate.py."""
    if block is None:
        return
    text(block, "language code", where, errors)
    if block.get("language") == "python":
        try:
            ast.parse(block["code"])
        except SyntaxError as exc:
            errors.append(f"{where}: синтаксис Python: {exc}")


def run_example(code: str) -> tuple[str, str]:
    """Выполняет пример изолированно и возвращает (статус, подробность)."""
    with tempfile.TemporaryDirectory(prefix="content-check-") as cwd:
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONHASHSEED": "0"}
        try:
            done = subprocess.run(
                [str(PYTHON), "-I", "-c", code],
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            return "error", "превышено время выполнения"
    missing = THIRD_PARTY.search(done.stderr)
    if done.returncode and missing:
        return "skipped", f"нет пакета {missing.group(1)}"
    if done.returncode:
        return "error", done.stderr.strip().splitlines()[-1][:200]
    return "ok", done.stdout


def check_chapter(chapter_id: str, execute: bool = True) -> tuple[list[str], Json]:
    """Проверяет черновик главы. Возвращает ошибки и сводку."""
    errors: list[str] = []
    warnings: list[str] = []
    path = DRAFTS / f"{chapter_id}.json"
    if not path.exists():
        raise SystemExit(f"Нет черновика {path}")
    draft = load(path)
    questions, sections = bank()
    subject, chapter = chapter_meta(chapter_id)
    sid = chapter["source_section_id"]
    wanted = {q["id"] for q in sections[sid]["questions"]}
    if (
        draft.get("chapter_id") != chapter_id
        or draft.get("subject_id") != subject["id"]
    ):
        errors.append("chapter_id/subject_id черновика не совпадают с каталогом")
    if chapter["status"] == "published":
        errors.append("Глава уже опубликована: черновик не нужен")
    used_lessons, used_concepts, used_items, prompts = published_ids()
    skips = load(SKIPS) if SKIPS.exists() else {}

    links: dict[str, tuple[str, set[int]]] = {}
    covered: Counter[int] = Counter()
    executed = Counter[str]()
    for lesson in draft.get("lessons", []):
        lid = lesson.get("id", "")
        if not lid or lid in used_lessons:
            errors.append(f"Пустой или занятый ID урока {lid}")
        used_lessons.add(lid)
        text(lesson, "title overview practice", lid, errors)
        if lesson.get("version", 0) < 1 or not lesson.get("concepts"):
            errors.append(f"{lid}: version >= 1 и непустые concepts")
        for part in lesson.get("concepts", []):
            cid = part.get("id", "")
            if not cid or cid in used_concepts:
                errors.append(f"Пустой или занятый ID концепта {cid}")
            used_concepts.add(cid)
            text(part, "title explanation details common_mistake", cid, errors)
            text(
                part.get("interview", {}),
                "sample_answer follow_up follow_up_answer",
                cid,
                errors,
            )
            ids = set(part.get("source_question_ids", []))
            if not ids or not ids <= wanted:
                errors.append(f"{cid}: source_question_ids вне главы: {ids - wanted}")
            covered.update(ids)
            links[cid] = (lid, ids)
            refs = part.get("references", [])
            if not refs or any(not str(r).startswith("https://") for r in refs):
                errors.append(f"{cid}: нужны https-ссылки на документацию")
            example = part.get("example", {})
            text(example, "walkthrough", cid, errors)
            parse(example.get("snippet"), cid, errors)
            if "code" in example:
                parse(example, cid, errors)
                if "output" not in example:
                    errors.append(f"{cid}: у примера с кодом нет output")
                elif execute and example.get("language") == "python":
                    if cid in skips:
                        executed["skipped"] += 1
                        continue
                    status, detail = run_example(example["code"])
                    executed[status] += 1
                    if status == "error":
                        errors.append(f"{cid}: пример падает: {detail}")
                    elif (
                        status == "ok" and detail.rstrip() != example["output"].rstrip()
                    ):
                        errors.append(
                            f"{cid}: вывод отличается.\n"
                            f"ожидалось: {example['output']!r}\nполучено: {detail!r}"
                        )
                    elif status == "skipped":
                        warnings.append(f"{cid}: пример не выполнен ({detail})")
            else:
                text(example, "scenario outcome", cid, errors)
            table = part.get("table")
            if table and not (
                table.get("columns")
                and table.get("rows")
                and all(len(r) == len(table["columns"]) for r in table["rows"])
            ):
                errors.append(f"{cid}: некорректная таблица")
    for n, count in covered.items():
        if count > 1:
            errors.append(f"№{n} привязан к нескольким концептам")

    core: set[int] = set()
    positions: Counter[int] = Counter()
    longest = 0
    for group in ("questions", "extra_practice"):
        for item in draft.get(group, []):
            label = item.get("id", "")
            if not label or label in used_items:
                errors.append(f"Пустой или занятый ID задания {label}")
            used_items.add(label)
            text(item, "prompt", label, errors)
            n = item.get("source_question_id")
            if item.get("version", 0) < 1 or item.get("type") != "single_choice":
                errors.append(f"{label}: version/type")
            link = links.get(item.get("concept_id", ""))
            if not link or item.get("lesson_id") != link[0] or n not in link[1]:
                errors.append(f"{label}: lesson_id/concept_id не покрывают №{n}")
            parse(item.get("code"), label, errors)
            opts = item.get("options", [])
            if not 3 <= len(opts) <= 5:
                errors.append(f"{label}: нужно 3–5 вариантов")
            keys = [o.get("id") for o in opts]
            texts = [o.get("text", "").strip().casefold() for o in opts]
            if len(set(keys)) != len(keys) or len(set(texts)) != len(texts):
                errors.append(f"{label}: повтор ID или текста варианта")
            for opt in opts:
                text(opt, "id text explanation", label, errors)
            if item.get("correct_option_id") not in keys:
                errors.append(f"{label}: correct_option_id вне вариантов")
                continue
            if group != "questions":
                continue
            positions[keys.index(item["correct_option_id"])] += 1
            lengths = sorted((len(o["text"]), o["id"]) for o in opts)
            if (
                lengths[-1][1] == item["correct_option_id"]
                and lengths[-1][0] > 1.5 * lengths[-2][0]
            ):
                longest += 1
                warnings.append(f"{label}: верный вариант заметно длиннее остальных")
            if label != f"bank-{n:03}":
                errors.append(f"{label}: основной ID должен быть bank-{n:03}")
            if n in core:
                errors.append(f"№{n}: второе основное задание")
            core.add(n)
            source = questions.get(n)
            if not source or n not in wanted:
                errors.append(f"{label}: №{n} не из главы")
                continue
            if item["prompt"] != source["question"]:
                text(item, "adaptation_reason", label, errors)
            if source["source_code"] and item.get("code") != source["source_code"]:
                errors.append(f"{label}: код должен совпадать с исходным")
            for other in prompts:
                if difflib.SequenceMatcher(None, item["prompt"], other).ratio() > 0.92:
                    warnings.append(f"{label}: почти дубликат опубликованного задания")
                    break
    if set(covered) != core:
        errors.append(
            f"Теория и основной тест расходятся: {sorted(set(covered) ^ core)}"
        )
    if core and max(positions.values()) > 0.5 * len(core) and len(core) >= 6:
        errors.append(f"Предсказуемая позиция верного ответа: {dict(positions)}")
    summary = {
        "chapter_id": chapter_id,
        "subject_id": subject["id"],
        "covered": sorted(core),
        "pending": sorted(wanted - core),
        "complete": core == wanted,
        "examples": dict(executed),
        "positions": dict(sorted(positions.items())),
        "longest_correct": longest,
        "warnings": warnings,
    }
    return errors, summary


def record(chapter_id: str, errors: list[str], summary: Json) -> None:
    """Сохраняет результат проверки в манифест."""
    with manifest_lock():
        _record(chapter_id, errors, summary)


def _record(chapter_id: str, errors: list[str], summary: Json) -> None:
    manifest = load(MANIFEST) if MANIFEST.exists() else {"chapters": {}}
    entry = manifest["chapters"].setdefault(chapter_id, {"batches": []})
    entry.update(
        subject_id=summary["subject_id"],
        covered=summary["covered"],
        pending=summary["pending"],
        last_check=datetime.now(UTC).isoformat(timespec="seconds"),
        valid=not errors,
        examples=summary["examples"],
        failures=errors[:20],
    )
    if not errors:
        batch = summary["covered"]
        done = {n for b in entry["batches"] for n in b["ids"]}
        new = [n for n in batch if n not in done]
        if new:
            entry["batches"].append({"ids": new, "validated_at": entry["last_check"]})
    dump(MANIFEST, manifest)


def publish(chapter_id: str) -> None:
    """Переносит полностью проверенную главу в файлы предмета."""
    errors, summary = check_chapter(chapter_id)
    record(chapter_id, errors, summary)
    if errors:
        raise SystemExit("Публикация невозможна:\n" + "\n".join(errors))
    if not summary["complete"]:
        raise SystemExit(f"Глава неполна, осталось: {summary['pending']}")
    draft = load(DRAFTS / f"{chapter_id}.json")
    subject = subjects()[draft["subject_id"]]
    theory_path, tests_path = (
        SOURCE / subject["theory_file"],
        SOURCE / subject["test_file"],
    )
    theory, tests = load(theory_path), load(tests_path)
    chapter = next(c for c in theory["chapters"] if c["id"] == chapter_id)
    chapter["lessons"] = draft["lessons"]
    chapter["status"] = "published"
    for group in ("questions", "extra_practice"):
        tests[group].extend(draft.get(group, []))
        tests[group].sort(key=lambda q: (q["source_question_id"], q["id"]))
    dump(theory_path, theory)
    dump(tests_path, tests)
    (DRAFTS / f"{chapter_id}.json").unlink()
    with manifest_lock():
        manifest = load(MANIFEST)
        manifest["chapters"][chapter_id]["published_at"] = datetime.now(UTC).isoformat(
            timespec="seconds"
        )
        dump(MANIFEST, manifest)
    subprocess.run([str(PYTHON), str(SOURCE / "validate.py")], check=True)


def add(chapter_id: str, batch_path: Path) -> None:
    """Атомарно добавляет пакет в черновик: при ошибках черновик не меняется."""
    batch = load(batch_path)
    subject, _ = chapter_meta(chapter_id)
    path = DRAFTS / f"{chapter_id}.json"
    before = path.read_text("utf-8") if path.exists() else None
    draft = (
        load(path)
        if before
        else {
            "chapter_id": chapter_id,
            "subject_id": subject["id"],
            "lessons": [],
            "questions": [],
            "extra_practice": [],
        }
    )
    lessons = {lesson["id"]: lesson for lesson in draft["lessons"]}
    for lesson in batch.get("lessons", []):
        if lesson["id"] in lessons:
            lessons[lesson["id"]]["concepts"].extend(lesson["concepts"])
        else:
            draft["lessons"].append(lesson)
            lessons[lesson["id"]] = lesson
    for group in ("questions", "extra_practice"):
        draft[group].extend(batch.get(group, []))
        draft[group].sort(key=lambda q: (q["source_question_id"], q["id"]))
    dump(path, draft)
    errors, summary = check_chapter(chapter_id)
    if errors:
        if before is None:
            path.unlink()
        else:
            path.write_text(before, "utf-8")
        print("Пакет отклонён, черновик не изменён:\n" + "\n".join(errors))
        sys.exit(1)
    record(chapter_id, errors, summary)
    batch_path.unlink()
    for warning in summary["warnings"]:
        print("предупреждение:", warning)
    print(
        f"Пакет принят. Готово {len(summary['covered'])}, осталось {summary['pending']}"
    )


def ranges(ids: list[int]) -> str:
    """Сжимает номера в диапазоны: 1–3, 7."""
    out: list[str] = []
    for n in sorted(ids):
        if out and int(out[-1].split("–")[-1]) == n - 1:
            out[-1] = out[-1].split("–")[0] + f"–{n:03}"
        else:
            out.append(f"{n:03}")
    return ", ".join(out) or "—"


def status() -> None:
    """Пересобирает docs/CONTENT_PROGRESS.md из файлов и манифеста."""
    questions, sections = bank()
    manifest = load(MANIFEST) if MANIFEST.exists() else {"chapters": {}}
    done: set[int] = set()
    rows = []
    current = None
    for subject in subjects().values():
        theory = load(SOURCE / subject["theory_file"])
        for chapter in theory["chapters"]:
            sid = chapter["source_section_id"]
            ids = sorted(q["id"] for q in sections[sid]["questions"])
            entry = manifest["chapters"].get(chapter["id"], {})
            if chapter["status"] == "published":
                state, ready = "опубликована", ids
            elif (DRAFTS / f"{chapter['id']}.json").exists():
                ready = entry.get("covered", []) if entry.get("valid") else []
                state = "черновик" + (
                    "" if entry.get("valid", True) else ", есть ошибки"
                )
            else:
                state, ready = "не начата", []
            done.update(ready)
            pending = [n for n in ids if n not in ready]
            if pending and current is None:
                current = (chapter["id"], pending[0])
            rows.append(
                f"| {chapter['id']} | {subject['id']} | {ids[0]:03}–{ids[-1]:03} | "
                f"{len(ready)}/{len(ids)} | {state} |"
            )
    pending_all = sorted(set(questions) - done)
    failed = [
        f"- {cid}: " + "; ".join(e.splitlines()[0] for e in entry["failures"][:3])
        for cid, entry in manifest["chapters"].items()
        if entry.get("failures") and not entry.get("published_at")
    ]
    batches = [
        f"- {cid}: {ranges(b['ids'])} ({b['validated_at']})"
        for cid, entry in manifest["chapters"].items()
        for b in entry.get("batches", [])
    ]
    nxt = f"{current[0]}, вопрос №{current[1]:03}" if current else "нет — 800/800"
    PROGRESS.write_text(
        "\n".join(
            [
                "# Прогресс учебного контента",
                "",
                "Файл генерируется командой "
                "`.venv/bin/python scripts/content_pipeline.py status`.",
                "Не редактируйте вручную; порядок работы — в разделе «Конвейер» ниже.",
                "",
                f"- Всего исходных вопросов: {len(questions)}",
                f"- Проверено (опубликовано или в валидном черновике): {len(done)}/800",
                f"- **Следующий вопрос: {nxt}**",
                "",
                "| Глава | Предмет | Номера | Готово | Состояние |",
                "| --- | --- | --- | --- | --- |",
                *rows,
                "",
                "## Готовые номера",
                "",
                ranges(sorted(done)),
                "",
                "## Ожидают",
                "",
                ranges(pending_all),
                "",
                "## Проверенные пакеты (кроме исходной главы 1)",
                "",
                *(batches or ["—"]),
                "",
                "## Неудачные проверки",
                "",
                *(failed or ["—"]),
                "",
                "## Конвейер",
                "",
                "1. Взять следующий номер из таблицы;",
                "   черновик — `content/drafts/<глава>.json`.",
                "2. Добавить пакет 20–30 вопросов: концепты уроков + `bank-NNN`.",
                "3. `scripts/content_pipeline.py check <глава>`: схема, ID,",
                "   исходный код,",
                "   позиции ответов, выполнение Python-примеров; затем `status`.",
                "4. Когда глава покрыта целиком: `publish <глава>` и `validate.py`.",
                "5. Невыполнимые автономно примеры перечислены с причиной",
                "   в `content/verification.json`.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"{len(done)}/800, следующий: {nxt}")


def bias(subject_ids: list[str]) -> None:
    """Печатает задания, где верный вариант строго длиннее всех остальных."""
    for subject in subjects().values():
        if subject_ids and subject["id"] not in subject_ids:
            continue
        items = load(SOURCE / subject["test_file"])["questions"]
        longest = [
            q["id"]
            for q in items
            if q["source_question_id"] > 30
            and max(q["options"], key=lambda o: len(o["text"]))["id"]
            == q["correct_option_id"]
            and sorted(len(o["text"]) for o in q["options"])[-2]
            < len(
                next(o for o in q["options"] if o["id"] == q["correct_option_id"])[
                    "text"
                ]
            )
        ]
        total = sum(1 for q in items if q["source_question_id"] > 30)
        share = len(longest) / total if total else 0
        print(f"{subject['id']}: {len(longest)}/{total} ({share:.0%})", *longest)


def main() -> None:
    """Точка входа командной строки."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "publish"):
        sub.add_parser(name).add_argument("chapter")
    adder = sub.add_parser("add")
    adder.add_argument("chapter")
    adder.add_argument("batch", type=Path)
    sub.add_parser("status")
    sub.add_parser("bias").add_argument("subjects", nargs="*")
    args = parser.parse_args()
    if args.command == "check":
        errors, summary = check_chapter(args.chapter)
        record(args.chapter, errors, summary)
        for warning in summary["warnings"]:
            print("предупреждение:", warning)
        print(
            json.dumps(
                {k: v for k, v in summary.items() if k != "warnings"},
                ensure_ascii=False,
            )
        )
        if errors:
            print("ОШИБКИ:\n" + "\n".join(errors))
            sys.exit(1)
        print("Черновик корректен.")
    elif args.command == "add":
        add(args.chapter, args.batch)
    elif args.command == "bias":
        bias(args.subjects)
    elif args.command == "publish":
        publish(args.chapter)
    else:
        status()


if __name__ == "__main__":
    main()
