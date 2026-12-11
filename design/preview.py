"""Локальный стенд интерактивного макета. Запуск: python design/preview.py."""

import argparse
import json
import random
import secrets
from datetime import datetime, timedelta
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
MATERIAL = ROOT.parent / "source_materials/source_materials"
STATIC = ROOT / "prototype"
type Doc = dict[str, Any]


def load(name: str) -> Doc:
    """Читает файл исходного курса только на стороне стенда."""
    return json.loads((MATERIAL / name).read_text())


def read_course() -> tuple[list[Doc], dict[str, Doc], dict[str, Doc]]:
    """Выбирает для прототипа опубликованные уроки и связанные задания."""
    subjects, lessons, questions = [], {}, {}
    bank = load("questions.json")["sections"]
    for sub in load("course.json")["subjects"]:
        chapters = []
        for ch in load(sub["theory_file"])["chapters"]:
            items = ch["lessons"] if ch["status"] == "published" else []
            for item in items:
                lessons[item["id"]] = item
            chapters.append(
                dict(
                    id=ch["id"],
                    title=ch["title"],
                    lessons=[
                        {
                            "id": x["id"],
                            "title": x["title"],
                            "parts": len(x["concepts"]),
                        }
                        for x in items
                    ],
                )
            )
        pools = load(sub["test_file"])
        counts = {}
        for field, group in (("questions", "main"), ("extra_practice", "extra")):
            eligible = [q for q in pools[field] if q["lesson_id"] in lessons]
            counts[group] = len(eligible)
            for q in eligible:
                questions[q["id"]] = dict(q, bank=group)
        subjects.append(
            dict(
                id=sub["id"],
                title=sub["title"],
                chapters=chapters,
                total=sum(
                    len(s["questions"]) for s in bank if s["subject_id"] == sub["id"]
                ),
                **counts,
            )
        )
    return subjects, lessons, questions


SUBJECTS, LESSONS, QUESTIONS = read_course()


class Demo:
    """Изолированные попытки одного посетителя, только в оперативной памяти."""

    def __init__(self) -> None:
        """Подготавливает воспроизводимый пример истории обучения."""
        self.attempts: dict[str, Doc] = {}
        rng = random.Random(71)
        now = datetime.now().astimezone()
        for i, days in enumerate([46, 22, 16, 9, 6, 4, 3, 2, 1, 0]):
            stamp = (now - timedelta(days=days, minutes=45)).timestamp()
            a = self.make("subject", "practice", 10, rng)
            a["started"] = stamp
            for j, row in enumerate(a["items"][: 4 if days == 0 else 10]):
                q = QUESTIONS[row["key"]]
                correct = q["correct_option_id"]
                row["selected"] = (
                    next(k for k in row["order"] if k != correct)
                    if (j + i) % 10 >= [7, 6, 9, 6, 4, 4, 7, 5, 4, 5][i]
                    else correct
                )
                row["at"] = stamp + j * 31
            a["pos"] = 4 if days == 0 else 9
            if days:
                a["finished"] = stamp + 310

    def make(
        self,
        kind: str,
        mode: str,
        count: int,
        rng: random.Random,
        subset: list[str] | None = None,
    ) -> Doc:
        """Создаёт отдельный порядок вопросов и вариантов."""
        keys = (
            subset
            if subset is not None
            else [
                key
                for key, q in QUESTIONS.items()
                if q["bank"] == ("extra" if kind == "extra" else "main")
            ]
        )
        if not 1 <= count <= len(keys):
            raise ValueError("Выберите доступное количество вопросов")
        rows = []
        for key in rng.sample(keys, count):
            order = [o["id"] for o in QUESTIONS[key]["options"]]
            rng.shuffle(order)
            rows.append(
                dict(
                    key=key,
                    order=order,
                    public={k: secrets.token_hex(8) for k in order},
                    selected=None,
                    at=None,
                )
            )
        a = dict(
            id=secrets.token_hex(6),
            kind=kind,
            mode=mode,
            items=rows,
            pos=0,
            started=datetime.now().timestamp(),
            finished=None,
        )
        self.attempts[a["id"]] = a
        return a

    def summary(self, a: Doc) -> Doc:
        """Возвращает публичные счётчики и разрешённые события макета."""
        visible = a["mode"] == "practice" or bool(a["finished"])
        events = []
        for pos, row in enumerate(a["items"]):
            if row["selected"] and visible:
                q = QUESTIONS[row["key"]]
                events.append(
                    dict(
                        position=pos,
                        key=q["id"],
                        source=q["source_question_id"],
                        lesson=q["lesson_id"],
                        concept=q["concept_id"],
                        prompt=q["prompt"],
                        correct=row["selected"] == q["correct_option_id"],
                        time=row["at"],
                    )
                )
        return {k: v for k, v in a.items() if k != "items"} | dict(
            total=len(a["items"]),
            answered=sum(bool(r["selected"]) for r in a["items"]),
            events=events,
        )

    def view(self, a: Doc, pos: int) -> Doc:
        """Выдаёт одну позицию и разрешённый разбор."""
        r = a["items"][pos]
        q = QUESTIONS[r["key"]]
        options = {o["id"]: o for o in q["options"]}
        show = a["finished"] or (a["mode"] == "practice" and r["selected"])
        return dict(
            key=q["id"],
            prompt=q["prompt"],
            code=q.get("code"),
            pos=pos,
            selected=r["public"].get(r["selected"]),
            options=[
                dict(id=r["public"][k], text=options[k]["text"]) for k in r["order"]
            ],
            feedback=dict(
                right=r["public"][q["correct_option_id"]],
                lesson=q["lesson_id"],
                concept=q["concept_id"],
                why={r["public"][k]: o["explanation"] for k, o in options.items()},
            )
            if show
            else None,
            answered=[i for i, row in enumerate(a["items"]) if row["selected"]],
            skipped=[
                i
                for i, row in enumerate(a["items"])
                if row.get("skipped") and not row["selected"]
            ],
        )

    def command(self, body: Doc) -> Doc:
        """Обрабатывает действие пользователя без обращения к API приложения."""
        op = body["op"]
        if op == "start":
            kind, mode = body["kind"], body["mode"]
            if kind not in {"subject", "course", "extra", "review"} or mode not in {
                "practice",
                "exam",
            }:
                raise ValueError("Неизвестный формат")
            keys = None
            if kind == "review":
                events = sorted(
                    (
                        e
                        for a in self.attempts.values()
                        for e in self.summary(a)["events"]
                        if QUESTIONS[e["key"]]["bank"] == "main"
                    ),
                    key=lambda e: e["time"],
                )
                latest = {e["key"]: e["correct"] for e in events}
                keys = [k for k, ok in latest.items() if not ok]
                mode = "practice"
            a = self.make(kind, mode, int(body["count"]), random.SystemRandom(), keys)
        else:
            a = self.attempts[body["id"]]
            if a["finished"]:
                raise ValueError("Попытка завершена")
            if op == "answer":
                row = a["items"][a["pos"]]
                if (
                    body["key"] != row["key"]
                    or body["option"] not in row["public"].values()
                    or row["selected"]
                ):
                    raise ValueError("Ответ уже подтверждён или вопрос изменился")
                row.update(
                    selected=next(
                        k for k, v in row["public"].items() if v == body["option"]
                    ),
                    at=datetime.now().timestamp(),
                )
            elif op == "move" and 0 <= int(body["pos"]) < len(a["items"]):
                if (
                    int(body["pos"]) != a["pos"]
                    and not a["items"][a["pos"]]["selected"]
                ):
                    a["items"][a["pos"]]["skipped"] = True
                a["pos"] = int(body["pos"])
            elif op == "finish":
                a["finished"] = datetime.now().timestamp()
            else:
                raise ValueError("Недоступное действие")
        return self.summary(a)


class Handler(BaseHTTPRequestHandler):
    """Раздаёт только файлы макета и локальные демонстрационные ответы."""

    sessions: dict[str, Demo] = {}

    def reply(
        self, payload: bytes, mime: str, status: int = 200, token: str = ""
    ) -> None:
        """Отправляет результат без общего кеширования."""
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if token:
            self.send_header(
                "Set-Cookie",
                f"study_demo={token}; HttpOnly; SameSite=Strict; Path=/demo",
            )
        self.end_headers()
        self.wfile.write(payload)

    def api(self, method: str) -> None:
        """Выбирает действия только внутри демосессии текущего браузера."""
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        token = cookies["study_demo"].value if "study_demo" in cookies else ""
        new = ""
        if token not in self.sessions:
            if len(self.sessions) >= 32:
                del self.sessions[next(iter(self.sessions))]
            new = token = secrets.token_hex(20)
            self.sessions[token] = Demo()
        demo = self.sessions[token]
        path = self.path.strip("/").split("/")
        try:
            if method == "POST":
                if self.headers.get("Origin") not in {
                    None,
                    "http://" + self.headers["Host"],
                }:
                    raise ValueError("Другой источник")
                size = int(self.headers.get("Content-Length", "0"))
                if size > 4096 or path != ["demo", "command"]:
                    raise ValueError("Некорректный запрос")
                value = demo.command(json.loads(self.rfile.read(size)))
            elif path == ["demo", "state"]:
                value = dict(
                    subjects=SUBJECTS,
                    attempts=[demo.summary(a) for a in demo.attempts.values()],
                )
            elif len(path) == 3 and path[1] == "lesson":
                value = LESSONS[path[2]]
            elif len(path) == 4 and path[1] == "question":
                value = demo.view(demo.attempts[path[2]], int(path[3]))
            else:
                raise KeyError
            self.reply(
                json.dumps(value, ensure_ascii=False).encode(),
                "application/json; charset=utf-8",
                token=new,
            )
        except (ValueError, KeyError, IndexError, TypeError):
            self.reply(b"{}", "application/json", HTTPStatus.BAD_REQUEST)

    def do_GET(self) -> None:
        """Ограничивает статическую раздачу каталогом прототипа."""
        path = urlsplit(self.path).path
        if path.startswith("/demo/"):
            self.api("GET")
            return
        file = STATIC / (path.strip("/") or "index.html")
        types = {
            ".html": "text/html",
            ".css": "text/css",
            ".js": "text/javascript",
            ".svg": "image/svg+xml",
        }
        if (
            file.resolve().parent != STATIC
            or file.suffix not in types
            or not file.is_file()
        ):
            self.send_error(404)
            return
        self.reply(file.read_bytes(), types[file.suffix] + "; charset=utf-8")

    def do_POST(self) -> None:
        """Принимает явные команды учебного сценария."""
        self.api("POST")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8077)
    args = parser.parse_args()
    server = HTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Прототип: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
