"""Целостность опубликованного учебного контента (этап 10)."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "source_materials/source_materials"
sys.path.insert(0, str(ROOT / "scripts"))

import content_pipeline as pipeline  # noqa: E402


def published() -> tuple[list[dict], list[dict]]:
    """Опубликованные концепты и основные задания всех предметов."""
    concepts, items = [], []
    for subject in json.loads((SOURCE / "course.json").read_text())["subjects"]:
        theory = json.loads((SOURCE / subject["theory_file"]).read_text())
        for chapter in theory["chapters"]:
            for lesson in chapter["lessons"]:
                concepts.extend(lesson["concepts"])
        items += json.loads((SOURCE / subject["test_file"]).read_text())["questions"]
    return concepts, items


def test_validator_passes() -> None:
    """Штатный validate.py проходит; при 800/800 — и строгий режим."""
    concepts, items = published()
    args = [sys.executable, str(SOURCE / "validate.py")]
    if len(items) == 800:
        args.append("--release")
    done = subprocess.run(args, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_bank_items_are_unique_and_balanced() -> None:
    """Один bank-NNN на номер, ключ среди вариантов, позиции не предсказуемы."""
    _, items = published()
    ids = [q["source_question_id"] for q in items]
    assert len(ids) == len(set(ids))
    positions = Counter(
        [o["id"] for o in q["options"]].index(q["correct_option_id"]) for q in items
    )
    assert max(positions.values()) <= 0.5 * len(items)
    prompts = [q["prompt"].strip().casefold() for q in items]
    assert len(prompts) == len(set(prompts))


@pytest.mark.content
def test_python_examples_match_output() -> None:
    """Каждый автономный Python-пример печатает ровно заявленный вывод."""
    skips = json.loads((ROOT / "content/verification.json").read_text())
    concepts, _ = published()
    failures = []
    for concept in concepts:
        example = concept["example"]
        if example.get("language") != "python" or concept["id"] in skips:
            continue
        status, out = pipeline.run_example(example["code"])
        if status == "error" or (
            status == "ok" and out.rstrip() != example["output"].rstrip()
        ):
            failures.append(concept["id"])
    assert not failures
