"""Календарные границы и критерии рекомендаций."""

from datetime import date, timedelta

import pytest

from interview_app.modules.analytics.activity import bucket_start, streaks
from interview_app.modules.analytics.service import topics


@pytest.mark.parametrize(
    ("offsets", "current", "longest"),
    [
        ([], 0, 0),
        ([1, 1, 2, 3], 3, 3),
        ([2, 3, 4], 0, 3),
        ([0, 2, 3], 1, 2),
        ([0, 1, 2], 3, 3),
    ],
)
def test_calendar_streak(offsets: list[int], current: int, longest: int) -> None:
    today = date(2026, 1, 1)
    days = [today - timedelta(days=d) for d in offsets]
    result = streaks(days, today)
    assert (result["current"], result["longest"], result["active_days"]) == (
        current,
        longest,
        len(set(days)),
    )
    assert bucket_start(today, "week") == date(2025, 12, 29)
    assert bucket_start(today, "month") == today


@pytest.mark.parametrize(
    ("accuracy", "recent", "graded", "covered", "expected"),
    [
        (50, 55, 10, 15, "weak"),
        (90, 80, 10, 15, "strong"),
        (80, 59, 10, 15, None),
        (50, 40, 9, 15, None),
        (80, 80, 10, 9, None),
    ],
)
def test_topics(
    accuracy: int, recent: int, graded: int, covered: int, expected: str | None
) -> None:
    sample = dict(
        theory={"title": "Python"},
        accuracy_percent=accuracy,
        recent_accuracy_percent=recent,
        graded_answers=graded,
        recent_graded=5,
        unique_attempted=25,
        coverage_percent=20,
        unique_graded=10,
        graded_coverage_percent=covered,
    )
    groups = topics({"subject:python": sample})
    assert {k for k, v in groups.items() if v} == ({expected} if expected else set())
