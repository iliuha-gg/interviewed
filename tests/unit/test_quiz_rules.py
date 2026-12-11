"""Детерминированные проверки правил перемешивания и формул."""

import pytest

from interview_app.modules.quiz.service import percent, shuffled


def test_shuffle_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("random.shuffle", lambda values: None)
    for ids in (["bank-1", "bank-2"], ["a", "b", "c"]):
        changed = shuffled(ids, ids, len(ids))
        assert changed != ids and sorted(changed) == sorted(ids)
    assert shuffled(["a", "b"], ["a"], 1) == ["b"]
    assert shuffled(["a"], ["a"], 1) == ["a"]


def test_percentages() -> None:
    assert [percent(12, 20), percent(9, 12), percent(9, 20)] == [60, 75, 45]
    assert percent(0, 0) is None
