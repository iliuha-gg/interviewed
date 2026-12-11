import { useState } from "react";
import { Route, Routes, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { download, params, useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Meter,
  Notice,
  Pager,
  Pill,
  Row,
  Search,
  Seg,
  Skeleton,
  day,
  errorText,
  useConfirm,
  when,
} from "./kit";

export type Person = {
  telegram_id: string;
  username: string | null;
  first_name: string | null;
  last_name: string | null;
  photo_url: string | null;
  created_at: string;
  last_seen: string | null;
  access: string;
  beta: boolean;
  access_expires_at: string | null;
  attempts: number;
  lessons: number;
  role: "owner" | "admin" | "user";
};
type Detail = Person & {
  request_note: string | null;
  stats: Record<string, number | null>;
  subjects: { title: string; answered: number; accuracy: number }[];
  history: {
    at: string;
    action: string;
    actor: string | null;
    role: string;
    before: Record<string, unknown> | null;
    after: Record<string, unknown> | null;
  }[];
  notes: { id: number; author: string; body: string; at: string }[] | null;
};
export const ACCESS: Record<string, [string, string]> = {
  none: ["Обычный", ""],
  approved: ["Одобрен", "green"],
  requested: ["Заявка", "blue"],
  rejected: ["Отклонён", "red"],
  revoked: ["Отозван", "red"],
  blocked: ["Заблокирован", "red"],
};
export const personName = (
  p: Pick<Person, "first_name" | "last_name" | "username">,
) =>
  [p.first_name, p.last_name].filter(Boolean).join(" ") ||
  (p.username ? "@" + p.username : "Без имени");
const USER_ACTIONS: Record<string, string> = {
  "user.approve": "Доступ выдан",
  "user.reject": "Заявка отклонена",
  "user.revoke": "Доступ отозван",
  "user.beta_on": "Бета включена",
  "user.beta_off": "Бета выключена",
  "user.block": "Заблокирован",
  "user.unblock": "Разблокирован",
  "user.note": "Заметка",
};

export default function Users() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":id" element={<UserDetail />} />
    </Routes>
  );
}

function List() {
  const c = useControl();
  const [q, setQ] = useState("");
  const [access, setAccess] = useState("");
  const [activity, setActivity] = useState("");
  const [engaged, setEngaged] = useState("");
  const [sort, setSort] = useState("created");
  const [page, setPage] = useState(1);
  const [from, setFrom] = useState("");
  const query = params({
    q: q.trim(),
    access,
    engaged,
    sort,
    page,
    registered_from: from,
    active_days: activity.startsWith("a") ? activity.slice(1) : "",
    inactive_days: activity.startsWith("i") ? activity.slice(1) : "",
  });
  const list = useData<{ items: Person[]; more: boolean }>(
    "/control/users" + query,
  );
  const reset =
    <T,>(f: (v: T) => void) =>
    (v: T) => {
      f(v);
      setPage(1);
    };
  return (
    <>
      <Head
        title="Пользователи"
        sub="Поиск по имени, @username или Telegram ID"
      >
        {c.can("users.export") && (
          <button
            type="button"
            className="c-btn"
            onClick={() =>
              void download("/control/users/export", "interviewed-users.csv")
            }
          >
            CSV
          </button>
        )}
      </Head>
      <Search
        value={q}
        onChange={reset(setQ)}
        placeholder="Поиск пользователя"
      />
      <Seg
        label="Доступ"
        value={access}
        onChange={reset(setAccess)}
        options={[
          ["", "Все"],
          ["approved", "Одобрены"],
          ["requested", "Заявки"],
          ["beta", "Бета"],
          ["blocked", "Блок"],
          ["revoked", "Отозваны"],
        ]}
      />
      <div className="c-filters">
        <label>
          <span>Активность</span>
          <select
            value={activity}
            onChange={(e) => reset(setActivity)(e.target.value)}
          >
            <option value="">Любая</option>
            <option value="a1">Активны за сутки</option>
            <option value="a7">Активны за 7 дней</option>
            <option value="a30">Активны за 30 дней</option>
            <option value="i30">Неактивны 30+ дней</option>
          </select>
        </label>
        <label>
          <span>Обучение</span>
          <select
            value={engaged}
            onChange={(e) => reset(setEngaged)(e.target.value)}
          >
            <option value="">Все</option>
            <option value="learning">Учатся</option>
            <option value="none">Ещё не начали</option>
          </select>
        </label>
        <label>
          <span>С даты регистрации</span>
          <input
            type="date"
            value={from}
            onChange={(e) => reset(setFrom)(e.target.value)}
          />
        </label>
        <label>
          <span>Сортировка</span>
          <select value={sort} onChange={(e) => reset(setSort)(e.target.value)}>
            <option value="created">Новые</option>
            <option value="seen">Недавняя активность</option>
            <option value="attempts">Попытки</option>
            <option value="lessons">Уроки</option>
            <option value="name">Имя</option>
          </select>
        </label>
      </div>
      {list.isPending ? (
        <Skeleton />
      ) : list.isError ? (
        <Notice tone="error">{errorText(list.error)}</Notice>
      ) : list.data.items.length === 0 ? (
        <Group>
          <p className="c-empty">
            Никого не найдено. Попробуйте изменить фильтры.
          </p>
        </Group>
      ) : (
        <>
          <Group>
            {list.data.items.map((p) => (
              <Row
                key={p.telegram_id}
                title={personName(p)}
                detail={
                  <>
                    {p.username ? "@" + p.username + " · " : ""}ID{" "}
                    {p.telegram_id} · {p.lessons} ур. · {p.attempts} поп. ·{" "}
                    {day(p.last_seen)}
                  </>
                }
                value={<Badges p={p} />}
                to={"/control/users/" + p.telegram_id}
              />
            ))}
          </Group>
          <Pager page={page} more={list.data.more} onPage={setPage} />
        </>
      )}
    </>
  );
}

function Badges({ p }: { p: Person }) {
  return (
    <span className="c-inline">
      {p.role === "owner" && <Pill tone="gold">Владелец</Pill>}
      {p.role === "admin" && <Pill tone="blue">Админ</Pill>}
      {p.beta && <Pill tone="gold">Бета</Pill>}
      {p.access !== "none" && (
        <Pill tone={ACCESS[p.access]?.[1]}>
          {ACCESS[p.access]?.[0] ?? p.access}
        </Pill>
      )}
    </span>
  );
}

function UserDetail() {
  const { id = "" } = useParams();
  const path = "/control/users/" + id;
  const c = useControl();
  const qc = useQueryClient();
  const d = useData<Detail>(path);
  const { confirm, element } = useConfirm();
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [until, setUntil] = useState("");
  const refresh = () =>
    qc.invalidateQueries({
      predicate: ({ queryKey }) =>
        String(queryKey[0]).startsWith("/control/users"),
    });
  async function act(
    action: string,
    title: string,
    danger = false,
    body?: string,
  ) {
    if (!(await confirm(title, { body, danger, confirm: "Подтвердить" })))
      return;
    setError(null);
    try {
      await write(path + "/access", "POST", {
        action,
        expires_at:
          action === "approve" && until
            ? new Date(until + "T23:59:59").toISOString()
            : null,
      });
      haptic("success");
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
    await refresh();
  }
  if (d.isPending) return <Skeleton rows={6} />;
  if (d.isError) return <Notice tone="error">{errorText(d.error)}</Notice>;
  const u = d.data;
  const protectedAccount =
    u.role === "owner" || (u.role === "admin" && c.role !== "owner");
  const blocked = u.access === "blocked";
  return (
    <>
      {element}
      <header className="c-profile">
        <span
          className="c-face"
          style={{ width: 64, height: 64 }}
          aria-hidden="true"
        >
          {u.photo_url?.startsWith("https://") ? (
            <img src={u.photo_url} alt="" />
          ) : (
            [u.first_name, u.last_name].map((n) => n?.[0]).join("") || "#"
          )}
        </span>
        <div>
          <h1>{personName(u)}</h1>
          <p>
            {u.username && <>@{u.username} · </>}
            <span className="c-mono">ID {u.telegram_id}</span>
          </p>
          <Badges p={u} />
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <Group title="Профиль">
        <Row title="Регистрация" value={day(u.created_at)} />
        <Row title="Последняя активность" value={when(u.last_seen)} />
        {u.access_expires_at && (
          <Row title="Доступ до" value={when(u.access_expires_at)} />
        )}
        {u.request_note && (
          <Row title="Комментарий к заявке" detail={u.request_note} />
        )}
      </Group>
      {protectedAccount ? (
        <Notice>
          {u.role === "owner"
            ? "Учётная запись владельца защищена: её нельзя заблокировать или изменить."
            : "Учётную запись администратора меняет только владелец."}
        </Notice>
      ) : (
        <Group
          title="Доступ"
          footer="Отзыв и блокировка не удаляют прогресс: при возврате доступа всё сохранится."
        >
          {c.can("users.access.grant") &&
            u.access !== "approved" &&
            !blocked && (
              <>
                <label className="c-row">
                  <span className="c-text">
                    <strong>Срок доступа</strong>
                    <small>Необязательно: пусто — бессрочно</small>
                  </span>
                  <input
                    type="date"
                    className="c-date"
                    aria-label="Срок доступа"
                    value={until}
                    onChange={(e) => setUntil(e.target.value)}
                  />
                </label>
                <Row
                  title="Выдать доступ"
                  onClick={() => act("approve", "Выдать доступ?")}
                />
              </>
            )}
          {c.can("users.access.grant") && u.access === "requested" && (
            <Row
              title="Отклонить заявку"
              onClick={() => act("reject", "Отклонить заявку?", true)}
            />
          )}
          {c.can("users.access.revoke") && u.access === "approved" && (
            <Row
              title="Отозвать доступ"
              onClick={() =>
                act(
                  "revoke",
                  "Отозвать доступ?",
                  true,
                  "Пользователь сразу потеряет доступ к обучению. Прогресс сохранится.",
                )
              }
            />
          )}
          {!u.beta && c.can("users.access.grant") && (
            <Row
              title="Включить бета-доступ"
              onClick={() => act("beta_on", "Включить бета-доступ?")}
            />
          )}
          {u.beta && c.can("users.access.revoke") && (
            <Row
              title="Выключить бета-доступ"
              onClick={() => act("beta_off", "Выключить бета-доступ?")}
            />
          )}
          {!blocked && c.can("users.block") && (
            <Row
              title="Заблокировать"
              onClick={() =>
                act(
                  "block",
                  "Заблокировать пользователя?",
                  true,
                  "Все его сессии перестанут работать сразу.",
                )
              }
            />
          )}
          {blocked && c.can("users.unblock") && (
            <Row
              title="Разблокировать"
              onClick={() => act("unblock", "Разблокировать пользователя?")}
            />
          )}
        </Group>
      )}
      <Group title="Прогресс">
        <Row
          title="Уроки завершены"
          value={`${u.stats.lessons_completed} из ${u.stats.lessons_opened} открытых`}
        />
        <Row title="Тренировки" value={u.stats.practice} />
        <Row title="Экзамены" value={u.stats.exams} />
        <Row
          title="Средний балл тренировок"
          value={
            u.stats.practice_score == null ? "—" : `${u.stats.practice_score}%`
          }
        />
        <Row
          title="Средний балл экзаменов"
          value={u.stats.exam_score == null ? "—" : `${u.stats.exam_score}%`}
        />
      </Group>
      {u.subjects.length > 0 && (
        <Group
          title="По предметам"
          footer="Точность по подтверждённым ответам; в скобках — число ответов."
        >
          {u.subjects.map((s) => (
            <Row
              key={s.title}
              title={s.title}
              value={`${s.accuracy}% (${s.answered})`}
            >
              <Meter value={s.accuracy} label={s.title} />
            </Row>
          ))}
        </Group>
      )}
      {u.notes && (
        <Group
          title="Заметки"
          footer="Видны только администраторам с правом чтения заметок."
        >
          {u.notes.length === 0 && <p className="c-empty">Заметок нет</p>}
          {u.notes.map((n) => (
            <Row
              key={n.id}
              title={n.body}
              detail={`ID ${n.author} · ${when(n.at)}`}
            />
          ))}
          {c.can("users.notes.write") && !protectedAccount && (
            <>
              <label className="c-field">
                <span>Новая заметка</span>
                <textarea
                  maxLength={2000}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
              {note.trim() && (
                <Row
                  title="Добавить заметку"
                  onClick={async () => {
                    try {
                      await write(path + "/notes", "POST", {
                        body: note.trim(),
                      });
                      setNote("");
                      await refresh();
                    } catch (e) {
                      setError(errorText(e));
                    }
                  }}
                />
              )}
            </>
          )}
        </Group>
      )}
      <Group title="История решений">
        {u.history.length === 0 ? (
          <p className="c-empty">Решений по доступу пока не было</p>
        ) : (
          u.history.map((h, i) => (
            <Row
              key={i}
              title={USER_ACTIONS[h.action] ?? h.action}
              detail={`${h.role === "owner" ? "Владелец" : h.role === "admin" ? "Админ" : "Сам"}${h.actor ? " · ID " + h.actor : ""}`}
              value={when(h.at)}
            />
          ))
        )}
      </Group>
    </>
  );
}
