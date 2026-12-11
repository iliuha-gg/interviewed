"""Проверки изолированной модели прототипа без PostgreSQL и Telegram."""

import random
import unittest

from design.preview import QUESTIONS, SUBJECTS, Demo


class PreviewTests(unittest.TestCase):
    """Проверяет границу раскрытия ответов и связь макета с исходным курсом."""

    def setUp(self) -> None:
        """Создаёт независимую временную историю."""
        self.demo = Demo()

    def test_exam_visibility(self) -> None:
        """Проверяет сдачу с пропуском и неизменность подтверждения."""
        attempt = self.demo.make("course", "exam", 2, random.Random(12))
        question = self.demo.view(attempt, 0)
        self.assertIsNone(question["feedback"])
        payload = dict(
            id=attempt["id"],
            op="answer",
            key=question["key"],
            option=question["options"][0]["id"],
        )
        self.assertEqual(self.demo.command(payload)["events"], [])
        self.assertIsNone(self.demo.view(attempt, 0)["feedback"])
        with self.assertRaises(ValueError):
            self.demo.command(payload)
        final = self.demo.command(dict(op="finish", id=attempt["id"]))
        self.assertEqual((final["answered"], final["total"]), (1, 2))
        self.assertEqual(len(final["events"]), 1)
        self.assertIsNotNone(self.demo.view(attempt, 0)["feedback"])

    def test_skip_and_review(self) -> None:
        """Возвращается к пропуску, подтверждает ошибку и исправляет её."""
        attempt = self.demo.make("subject", "practice", 3, random.Random(7))
        self.demo.command(dict(op="move", id=attempt["id"], pos=1))
        self.demo.command(dict(op="move", id=attempt["id"], pos=0))
        self.assertIn(0, self.demo.view(attempt, 0)["skipped"])
        item = attempt["items"][0]
        right = QUESTIONS[item["key"]]["correct_option_id"]
        wrong = next(k for k in item["order"] if k != right)
        self.demo.command(
            dict(
                op="answer",
                id=attempt["id"],
                key=item["key"],
                option=item["public"][wrong],
            )
        )
        self.assertEqual(self.demo.view(attempt, 0)["skipped"], [1])
        self.assertIsNotNone(self.demo.view(attempt, 0)["feedback"])
        self.demo.attempts = {attempt["id"]: attempt}
        summary = self.demo.command(
            dict(op="start", kind="review", mode="practice", count=1)
        )
        again = self.demo.attempts[summary["id"]]["items"][0]
        self.assertEqual(again["key"], item["key"])
        self.demo.command(
            dict(
                op="answer",
                id=summary["id"],
                key=again["key"],
                option=again["public"][right],
            )
        )
        with self.assertRaises(ValueError):
            self.demo.command(dict(op="start", kind="review", mode="practice", count=1))

    def test_banks_and_sessions(self) -> None:
        """Отделяет доппрактику, опции попыток и демо-профили."""
        attempt = self.demo.make("extra", "practice", 4, random.Random(3))
        self.assertEqual(len({q["key"] for q in attempt["items"]}), 4)
        self.assertTrue(
            all(QUESTIONS[q["key"]]["bank"] == "extra" for q in attempt["items"])
        )
        with self.assertRaises(KeyError):
            Demo().command(dict(op="finish", id=attempt["id"]))
        self.assertEqual(sum(s["total"] for s in SUBJECTS), 800)
        self.assertEqual(sum(s["main"] + s["extra"] for s in SUBJECTS), len(QUESTIONS))
