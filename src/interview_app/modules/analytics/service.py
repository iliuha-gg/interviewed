"""Сводки, сопоставимые результаты и прозрачные критерии рекомендаций."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.analytics import queries as q
from interview_app.modules.learning.schemas import Metrics, Scope
from interview_app.modules.learning.service import summary
from interview_app.modules.quiz.service import percent

Record = dict[str, Any]


async def reports(
    db: AsyncSession,
    uid: UUID,
    bank: str,
    *,
    theory_summary: tuple[Metrics, dict[str, Scope], dict[str, list[Scope]]]
    | None = None,
) -> dict[str, Record]:
    """Соединяет готовые агрегаты по ключу области, сохраняя пустые разделы."""
    overall, subjects, chapters = theory_summary or await summary(db, uid)
    scopes = {
        "overall": overall,
        **{"subject:" + s.id: s for s in subjects.values()},
        **{"chapter:" + c.id: c for group in chapters.values() for c in group},
    }
    stats = {r["scope"]: r for r in await q.rows(db, q.METRICS, uid, bank)}
    available = {r["scope"]: r["n"] for r in await q.rows(db, q.AVAILABLE, uid, bank)}
    reading = {r["scope"]: r["opened"] for r in await q.rows(db, q.READING, uid, bank)}
    scores = {r.pop("scope"): r for r in await q.rows(db, q.SCORES, uid, bank)}
    result = {}
    for key, theory in scopes.items():
        metrics = stats.get(key, {})
        counts = {
            name: metrics.get(name, 0)
            for name in (
                "submitted_answers",
                "graded_answers",
                "correct",
                "incorrect",
                "unique_attempted",
                "unique_correct",
                "unique_graded",
                "completed_tests",
                "unanswered_completed",
                "recent_graded",
                "recent_correct",
            )
        }
        dates = [v for v in (metrics.get("last_activity_at"), reading.get(key)) if v]
        result[key] = dict(
            bank=bank,
            theory=theory.model_dump(),
            **counts,
            available_quiz_questions=available.get(key, 0),
            accuracy_percent=percent(counts["correct"], counts["graded_answers"]),
            coverage_percent=percent(
                counts["unique_attempted"], theory.total_source_questions
            ),
            graded_coverage_percent=percent(
                counts["unique_graded"], theory.total_source_questions
            ),
            recent_accuracy_percent=percent(
                counts["recent_correct"], counts["recent_graded"]
            ),
            comparable_scores=scores.get(key),
            last_activity_at=max(dates, default=None),
        )
    result["overall"].update((await q.rows(db, q.TOTALS, uid, bank))[0])
    return result


def topics(scopes: dict[str, Record]) -> dict[str, list[Record]]:
    """Отбирает темы с достаточной выборкой и согласованным недавним результатом."""
    weak, strong = [], []
    for key, r in scopes.items():
        if (
            key == "overall"
            or r["graded_answers"] < 10
            or r["recent_graded"] < 5
            or r["unique_graded"] < 5
            or (r["graded_coverage_percent"] or 0) < 10
        ):
            continue
        accuracy, recent = r["accuracy_percent"], r["recent_accuracy_percent"]
        evidence = {
            k: r[k]
            for k in (
                "graded_answers",
                "graded_coverage_percent",
                "unique_graded",
                "unique_attempted",
                "coverage_percent",
                "accuracy_percent",
                "recent_graded",
                "recent_accuracy_percent",
            )
        }
        item = dict(scope=key, title=r["theory"]["title"], **evidence)
        if max(accuracy, recent) < 60:
            weak.append(item)
        elif min(accuracy, recent) >= 80:
            strong.append(item)
    return {
        "weak": sorted(weak, key=lambda r: (r["recent_accuracy_percent"], r["scope"])),
        "strong": sorted(
            strong, key=lambda r: (-r["recent_accuracy_percent"], r["scope"])
        ),
    }


async def history(
    db: AsyncSession,
    uid: UUID,
    bank: str | None,
    *,
    subject_id: str | None = None,
    mode: str | None = None,
    status: str | None = None,
    attempt_type: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    sort: str = "date",
    descending: bool = True,
    limit: int = 25,
    offset: int = 0,
) -> list[Record]:
    """Отбирает страницу истории после применения правил видимости оценок."""
    where = []
    params = {}
    filters = [
        ("subject_id", subject_id, ":subject_id=ANY(included_subjects)"),
        ("mode", mode, "mode=:mode"),
        ("status", status, "status=:status"),
        ("attempt_type", attempt_type, "attempt_type=:attempt_type"),
        ("since", since, "started_at>=:since"),
        ("until", until, "started_at<:until"),
        ("min_score", min_score, "final_score>=:min_score"),
        ("max_score", max_score, "final_score<=:max_score"),
    ]
    for name, val, clause in filters:
        if val is not None:
            where.append(clause)
            params[name] = val
    column = {
        "date": "started_at",
        "finished": "finished_at",
        "score": "final_score",
        "duration": "duration_seconds",
    }[sort]
    direction = "DESC" if descending else "ASC"
    sql = q.ATTEMPTS + " SELECT * FROM history"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {column} {direction} NULLS LAST,id LIMIT :limit OFFSET :offset"
    return await q.rows(db, sql, uid, bank, **params, limit=limit, offset=offset)
