import { useData } from "../../api/client";
import {
  Group,
  Head,
  Notice,
  Pill,
  Row,
  Skeleton,
  errorText,
  when,
} from "./kit";

type Health = {
  measured_at: string;
  database: {
    ping_ms: number;
    version: string;
    size_bytes: number;
    connections: number;
    migration: string;
    migration_head: string | null;
    tables: { name: string; rows: number }[];
  };
  process: {
    uptime_s: number;
    python: string;
    environment: string;
    internal_errors: number;
  };
  configuration: Record<string, boolean>;
  queue: { pending: number; sending: number };
  unavailable: Record<string, string>;
  errors?: { at: string; type: string; method: string; route: string }[];
};
const CONFIG: Record<string, string> = {
  bot: "Токен бота",
  webapp_url: "Адрес Mini App",
  owner: "Владелец",
  bot_username: "Имя бота для приглашений",
  broadcast_worker: "Отправитель рассылок",
};
const mb = (b: number) => `${(b / 1024 / 1024).toFixed(1)} МБ`;
const dur = (s: number) =>
  s < 3600
    ? `${Math.floor(s / 60)} мин`
    : s < 86400
      ? `${Math.floor(s / 3600)} ч`
      : `${Math.floor(s / 86400)} дн`;

export default function System() {
  const q = useData<Health>("/control/system");
  if (q.isPending) return <Skeleton rows={8} />;
  if (q.isError) return <Notice tone="error">{errorText(q.error)}</Notice>;
  const d = q.data;
  const fresh =
    d.database.migration_head == null ||
    d.database.migration === d.database.migration_head;
  return (
    <>
      <Head
        title="Состояние системы"
        sub={`Измерено ${when(d.measured_at)}. Только реальные значения.`}
      />
      <Group title="PostgreSQL">
        <Row title="Задержка запроса" value={`${d.database.ping_ms} мс`} />
        <Row title="Версия" value={d.database.version} />
        <Row title="Размер базы" value={mb(d.database.size_bytes)} />
        <Row title="Соединений" value={d.database.connections} />
        <Row
          title="Миграция"
          detail={<span className="c-mono">{d.database.migration}</span>}
          value={
            <Pill tone={fresh ? "green" : "orange"}>
              {fresh ? "Актуальна" : "Есть новее"}
            </Pill>
          }
        />
      </Group>
      <Group
        title="Таблицы"
        footer="Оценка PostgreSQL (reltuples), обновляется при ANALYZE."
      >
        {d.database.tables.map((t) => (
          <Row
            key={t.name}
            title={<span className="c-mono">{t.name}</span>}
            value={t.rows.toLocaleString("ru")}
          />
        ))}
      </Group>
      <Group title="Процесс API">
        <Row title="Работает" value={dur(d.process.uptime_s)} />
        <Row title="Среда" value={d.process.environment} />
        <Row title="Python" value={d.process.python} />
        <Row
          title="Внутренних ошибок с запуска"
          value={d.process.internal_errors}
        />
        <Row
          title="Очередь рассылок"
          value={`${d.queue.pending} ждут · ${d.queue.sending} в работе`}
        />
      </Group>
      <Group
        title="Конфигурация"
        footer="Показывается только, задано ли значение. Секреты не выводятся и не редактируются."
      >
        {Object.entries(d.configuration).map(([k, v]) => (
          <Row
            key={k}
            title={CONFIG[k] ?? k}
            value={<Pill tone={v ? "green" : ""}>{v ? "Задано" : "Нет"}</Pill>}
          />
        ))}
      </Group>
      <Group title="Не измеряется">
        {Object.entries(d.unavailable).map(([k, v]) => (
          <Row
            key={k}
            title={k === "cpu_memory" ? "CPU и память" : "Задержка запросов"}
            detail={v}
          />
        ))}
      </Group>
      {d.errors && (
        <Group
          title="Последние внутренние ошибки"
          footer="Тип и маршрут без сообщений и данных запроса."
        >
          {d.errors.length === 0 ? (
            <p className="c-empty">С момента запуска ошибок не было</p>
          ) : (
            d.errors.map((e, i) => (
              <Row
                key={i}
                title={e.type}
                detail={`${e.method} ${e.route}`}
                value={when(e.at)}
              />
            ))
          )}
        </Group>
      )}
    </>
  );
}
