import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { params, useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Pager,
  Pill,
  Seg,
  Skeleton,
  errorText,
  when,
} from "./kit";

type Status = "new" | "in_progress" | "resolved" | "dismissed";
type Item = {
  id: number;
  category: string;
  body: string;
  question_id: string | null;
  lesson_id: string | null;
  status: Status;
  assignee: string | null;
  admin_note: string | null;
  created_at: string;
  user: {
    telegram_id: string;
    username: string | null;
    first_name: string | null;
  } | null;
};
const STATUS: Record<Status, [string, string]> = {
  new: ["Новое", "orange"],
  in_progress: ["В работе", "blue"],
  resolved: ["Решено", "green"],
  dismissed: ["Отклонено", ""],
};
const CATEGORY: Record<string, string> = {
  question: "Неверный вопрос",
  answer: "Неверный ответ",
  explanation: "Непонятное объяснение",
  code: "Ошибка в коде",
  technical: "Техническая проблема",
  general: "Другое",
};

export default function Inbox() {
  const [status, setStatus] = useState<Status | "">("new");
  const [page, setPage] = useState(1);
  const path = "/control/feedback" + params({ status, page });
  const q = useData<{
    items: Item[];
    more: boolean;
    counts: Record<string, number>;
  }>(path);
  const n = (s: string) => q.data?.counts[s] ?? 0;
  return (
    <>
      <Head
        title="Обратная связь"
        sub="Сообщения учащихся. Текст показывается как есть, без разметки."
      />
      <Seg
        label="Статус"
        value={status}
        onChange={(v) => (setStatus(v), setPage(1))}
        options={[
          ["new", `Новые ${n("new")}`],
          ["in_progress", `В работе ${n("in_progress")}`],
          ["resolved", "Решено"],
          ["dismissed", "Отклонено"],
          ["", "Все"],
        ]}
      />
      {q.isPending ? (
        <Skeleton />
      ) : q.isError ? (
        <Notice tone="error">{errorText(q.error)}</Notice>
      ) : q.data.items.length === 0 ? (
        <Group>
          <p className="c-empty">Сообщений нет</p>
        </Group>
      ) : (
        <>
          {q.data.items.map((i) => (
            <Card key={i.id} i={i} />
          ))}
          <Pager page={page} more={q.data.more} onPage={setPage} />
        </>
      )}
    </>
  );
}

function Card({ i }: { i: Item }) {
  const c = useControl();
  const qc = useQueryClient();
  const [note, setNote] = useState(i.admin_note ?? "");
  const [error, setError] = useState<string | null>(null);
  async function change(body: Record<string, unknown>) {
    setError(null);
    try {
      await write("/control/feedback/" + i.id, "PUT", body);
      haptic("success");
      await qc.invalidateQueries({
        predicate: ({ queryKey }) =>
          String(queryKey[0]).startsWith("/control/feedback"),
      });
    } catch (e) {
      setError(errorText(e));
    }
  }
  const who = i.user
    ? `${i.user.first_name ?? ""}${i.user.username ? " @" + i.user.username : ""} · ID ${i.user.telegram_id}`
    : "Пользователь удалён";
  return (
    <Group
      title={
        <>
          {CATEGORY[i.category] ?? i.category}{" "}
          <Pill tone={STATUS[i.status][1]}>{STATUS[i.status][0]}</Pill>
        </>
      }
      footer={`${who} · ${when(i.created_at)}${i.assignee ? ` · исполнитель ID ${i.assignee}` : ""}`}
    >
      <p className="c-pre">{i.body}</p>
      {(i.question_id || i.lesson_id) && (
        <p className="c-links">
          {i.question_id &&
            (c.can("content.read") ? (
              <Link
                to={`/control/content/quiz/${encodeURIComponent(i.question_id)}`}
              >
                Задание {i.question_id}
              </Link>
            ) : (
              <span className="c-mono">{i.question_id}</span>
            ))}
          {i.lesson_id &&
            (c.can("content.read") ? (
              <Link
                to={`/control/content/lesson/${encodeURIComponent(i.lesson_id)}`}
              >
                Урок {i.lesson_id}
              </Link>
            ) : (
              <span className="c-mono">{i.lesson_id}</span>
            ))}
        </p>
      )}
      {c.can("feedback.manage") && (
        <label className="c-field">
          <span>Заметка команды</span>
          <textarea
            rows={2}
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            onBlur={() =>
              note !== (i.admin_note ?? "") && void change({ admin_note: note })
            }
          />
        </label>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        {c.can("feedback.manage") && i.status === "new" && (
          <button
            type="button"
            className="c-btn"
            onClick={() =>
              change({ status: "in_progress", assign_to_me: true })
            }
          >
            Взять в работу
          </button>
        )}
        {c.can("feedback.resolve") &&
          (i.status === "new" || i.status === "in_progress") && (
            <>
              <button
                type="button"
                className="c-btn primary"
                onClick={() => change({ status: "resolved" })}
              >
                Решено
              </button>
              <button
                type="button"
                className="c-btn"
                onClick={() => change({ status: "dismissed" })}
              >
                Отклонить
              </button>
            </>
          )}
        {c.can("feedback.manage") &&
          (i.status === "resolved" || i.status === "dismissed") && (
            <button
              type="button"
              className="c-btn"
              onClick={() => change({ status: "new" })}
            >
              Открыть снова
            </button>
          )}
      </div>
    </Group>
  );
}
