import { useState } from "react";
import { params, useData } from "../../api/client";
import {
  Group,
  Head,
  Notice,
  Pill,
  Row,
  Search,
  Seg,
  Skeleton,
  errorText,
  when,
} from "./kit";
import { ACTIONS } from "./Admins";

type Entry = {
  id: number;
  at: string;
  actor: string | null;
  role: string;
  action: string;
  target: string;
  before: unknown;
  after: unknown;
  result: "ok" | "denied" | "failed";
};
const GROUPS = [
  ["", "Все"],
  ["admin.", "Команда"],
  ["user.", "Пользователи"],
  ["content.", "Контент"],
  ["broadcast.", "Рассылки"],
  ["feature.", "Функции"],
  ["settings.", "Настройки"],
  ["authorization.", "Отказы"],
] as const;
const TONE = { ok: "green", denied: "red", failed: "orange" } as const;

export default function Audit() {
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [cursor, setCursor] = useState<number[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const before = cursor.at(-1);
  const q = useData<{ items: Entry[]; next: number | null }>(
    "/control/audit" +
      params({ action, actor: /^\d+$/.test(actor) ? actor : "", before }),
  );
  return (
    <>
      <Head
        title="Журнал аудита"
        sub="Записи нельзя изменить. Хранение — scripts/audit_retention.py."
      />
      <Seg
        label="Раздел"
        value={action}
        onChange={(v) => (setAction(v), setCursor([]))}
        options={GROUPS}
      />
      <Search
        value={actor}
        onChange={(v) => (setActor(v.replace(/\D/g, "")), setCursor([]))}
        placeholder="Telegram ID исполнителя"
      />
      {q.isPending ? (
        <Skeleton />
      ) : q.isError ? (
        <Notice tone="error">{errorText(q.error)}</Notice>
      ) : (
        <>
          <Group>
            {q.data.items.length === 0 ? (
              <p className="c-empty">Записей нет</p>
            ) : (
              q.data.items.map((e) => (
                <div key={e.id}>
                  <Row
                    title={
                      (ACTIONS as Record<string, string>)[e.action] ?? e.action
                    }
                    detail={`${e.actor ? "ID " + e.actor : "система"} · ${e.role} · ${e.target}`}
                    value={
                      <>
                        <Pill tone={TONE[e.result]}>{e.result}</Pill>{" "}
                        {when(e.at)}
                      </>
                    }
                    onClick={() => setOpen(open === e.id ? null : e.id)}
                  />
                  {open === e.id && (
                    <pre className="c-pre">
                      {JSON.stringify(
                        { before: e.before, after: e.after },
                        null,
                        2,
                      )}
                    </pre>
                  )}
                </div>
              ))
            )}
          </Group>
          <div className="c-actions">
            <button
              type="button"
              className="c-btn"
              disabled={!cursor.length}
              onClick={() => setCursor(cursor.slice(0, -1))}
            >
              Новее
            </button>
            <button
              type="button"
              className="c-btn"
              disabled={q.data.next == null}
              onClick={() =>
                q.data.next != null && setCursor([...cursor, q.data.next])
              }
            >
              Старше
            </button>
          </div>
        </>
      )}
    </>
  );
}
