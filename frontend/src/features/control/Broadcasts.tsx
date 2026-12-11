import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Pill,
  Row,
  Seg,
  Skeleton,
  errorText,
  useConfirm,
  when,
} from "./kit";

type Audience =
  "all" | "approved" | "beta" | "active" | "inactive" | "selected";
type Item = {
  id: number;
  text: string;
  audience: Audience;
  selected: string[];
  status: "draft" | "sending" | "done" | "cancelled";
  recipients: number;
  sent: number;
  failed: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  created_by: string;
};
const AUDIENCES = [
  ["all", "Все"],
  ["approved", "С доступом"],
  ["beta", "Бета"],
  ["active", "Активные 7 дн"],
  ["inactive", "Неактивные 30 дн"],
  ["selected", "Выбранные"],
] as const;
const STATUS: Record<Item["status"], [string, string]> = {
  draft: ["Черновик", "orange"],
  sending: ["Отправляется", "blue"],
  done: ["Завершена", "green"],
  cancelled: ["Отменена", ""],
};
const refresh = (qc: ReturnType<typeof useQueryClient>) =>
  qc.invalidateQueries({
    predicate: ({ queryKey }) =>
      String(queryKey[0]).startsWith("/control/broadcasts"),
  });

export default function Broadcasts() {
  const c = useControl();
  const list = useData<{ items: Item[]; worker: boolean; can_test: boolean }>(
    "/control/broadcasts",
  );
  return (
    <>
      <Head
        title="Рассылки"
        sub="Обычный текст. Заблокированные пользователи не получают сообщений."
      />
      {list.data && !list.data.worker && (
        <Notice>
          Отправитель выключен (APP_BROADCAST_WORKER) или бот не настроен:
          запущенные рассылки ждут в очереди.
        </Notice>
      )}
      {c.can("broadcasts.create") && <Composer />}
      {list.isPending ? (
        <Skeleton />
      ) : list.isError ? (
        <Notice tone="error">{errorText(list.error)}</Notice>
      ) : (
        <Group title="История">
          {list.data.items.length === 0 ? (
            <p className="c-empty">Рассылок ещё не было</p>
          ) : (
            list.data.items.map((b) => (
              <Card key={b.id} b={b} canTest={list.data.can_test} />
            ))
          )}
        </Group>
      )}
    </>
  );
}

function Composer() {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [audience, setAudience] = useState<Audience>("approved");
  const [ids, setIds] = useState("");
  const [count, setCount] = useState<number | null>(null);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [error, setError] = useState<string | null>(null);
  const selected = ids
    .split(/[^\d]+/)
    .filter(Boolean)
    .map(Number);
  const target = {
    audience,
    selected: audience === "selected" ? selected : [],
  };
  return (
    <Group
      title="Новая рассылка"
      footer="Черновик можно проверить тестовым сообщением владельцу перед запуском."
    >
      <label className="c-field">
        <span>Текст ({text.length}/4096)</span>
        <textarea
          rows={5}
          maxLength={4096}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <Seg
        label="Аудитория"
        value={audience}
        onChange={(v) => (setAudience(v), setCount(null))}
        options={AUDIENCES}
      />
      {audience === "selected" && (
        <label className="c-field">
          <span>Telegram ID через запятую</span>
          <input
            inputMode="numeric"
            value={ids}
            onChange={(e) => (setIds(e.target.value), setCount(null))}
          />
        </label>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        <button
          type="button"
          className="c-btn"
          onClick={async () => {
            try {
              setCount(
                (
                  await write<{ count: number }>(
                    "/control/broadcasts/count",
                    "POST",
                    target,
                  )
                ).count,
              );
            } catch (e) {
              setError(errorText(e));
            }
          }}
        >
          {count == null ? "Посчитать получателей" : `Получателей: ${count}`}
        </button>
        <button
          type="button"
          className="c-btn primary"
          disabled={!text.trim()}
          onClick={async () => {
            setError(null);
            try {
              await write("/control/broadcasts", "POST", {
                ...target,
                text,
                request_key: key,
              });
              haptic("success");
              setText("");
              setKey(crypto.randomUUID());
              setCount(null);
              await refresh(qc);
            } catch (e) {
              setError(errorText(e));
            }
          }}
        >
          Сохранить черновик
        </button>
      </div>
    </Group>
  );
}

function Card({ b, canTest }: { b: Item; canTest: boolean }) {
  const c = useControl();
  const qc = useQueryClient();
  const { confirm, element } = useConfirm();
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setError(null);
    try {
      await fn();
      haptic("success");
      if (ok) setNote(ok);
      await refresh(qc);
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
  };
  const label = AUDIENCES.find(([k]) => k === b.audience)?.[1] ?? b.audience;
  return (
    <div className="c-broadcast">
      {element}
      <Row
        title={b.text.slice(0, 90) + (b.text.length > 90 ? "…" : "")}
        detail={`${label} · ${when(b.created_at)}${
          b.status !== "draft"
            ? ` · отправлено ${b.sent} из ${b.recipients}, ошибок ${b.failed}`
            : ""
        }`}
        value={<Pill tone={STATUS[b.status][1]}>{STATUS[b.status][0]}</Pill>}
      />
      {note && <Notice tone="ok">{note}</Notice>}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        {b.status === "draft" && canTest && (
          <button
            type="button"
            className="c-btn"
            onClick={() =>
              run(
                () => write(`/control/broadcasts/${b.id}/test`, "POST"),
                "Тест отправлен владельцу",
              )
            }
          >
            Тест владельцу
          </button>
        )}
        {b.status === "draft" && c.can("broadcasts.send") && (
          <button
            type="button"
            className="c-btn primary"
            onClick={() =>
              run(async () => {
                const { count } = await write<{ count: number }>(
                  "/control/broadcasts/count",
                  "POST",
                  {
                    audience: b.audience,
                    selected: b.selected.map(Number),
                  },
                );
                if (
                  !(await confirm("Запустить рассылку?", {
                    body: `Сообщение получат ${count} чел. Отменить отправленное нельзя.`,
                    confirm: `Отправить ${count}`,
                    danger: true,
                  }))
                )
                  return;
                await write(`/control/broadcasts/${b.id}/send`, "POST", {
                  expected: count,
                });
              })
            }
          >
            Запустить
          </button>
        )}
        {(b.status === "draft" || b.status === "sending") &&
          c.can("broadcasts.cancel") && (
            <button
              type="button"
              className="c-btn"
              data-danger="true"
              onClick={async () => {
                if (
                  await confirm("Отменить рассылку?", {
                    body: "Неотправленные сообщения не уйдут.",
                    danger: true,
                  })
                )
                  await run(() =>
                    write(`/control/broadcasts/${b.id}/cancel`, "POST"),
                  );
              }}
            >
              Отменить
            </button>
          )}
      </div>
    </div>
  );
}
