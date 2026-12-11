import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { Icon } from "../../components/Icon";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Row,
  Skeleton,
  Switch,
  errorText,
  useConfirm,
  when,
} from "./kit";
import { personName, type Person } from "./Users";

type Center = {
  access_mode: "public" | "invite" | "approval";
  registration_open: boolean;
  maintenance: boolean;
  maintenance_message: string;
  pending: number;
  approved: number;
  beta: number;
  can_policy: boolean;
  can_maintenance: boolean;
};
const MODES = [
  ["public", "Открытый", "Любой пользователь Telegram может учиться"],
  ["invite", "По приглашению", "Только одобренные и приглашённые"],
  ["approval", "По заявке", "Новые отправляют заявку, администратор решает"],
] as const;

export default function AccessCenter() {
  const c = useControl();
  const qc = useQueryClient();
  const center = useData<Center>("/control/access");
  const requests = useData<{
    items: (Person & { requested_at: string; note: string | null })[];
  }>("/control/access/requests", c.can("users.access.grant"));
  const { confirm, element } = useConfirm();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () =>
    qc.invalidateQueries({
      predicate: ({ queryKey }) =>
        String(queryKey[0]).startsWith("/control/access"),
    });
  async function save(path: string, body: object) {
    setError(null);
    try {
      await write(path, "PUT", body);
      haptic("success");
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
    await refresh();
  }
  if (center.isPending) return <Skeleton rows={6} />;
  if (center.isError)
    return <Notice tone="error">{errorText(center.error)}</Notice>;
  const d = center.data;
  return (
    <>
      {element}
      <Head title="Доступ" sub="Кто может учиться в interviewed." />
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-stats">
        <div className="c-stat">
          <span>Заявки</span>
          <strong>{d.pending}</strong>
        </div>
        <div className="c-stat">
          <span>Одобрены</span>
          <strong>{d.approved}</strong>
        </div>
        <div className="c-stat">
          <span>Бета</span>
          <strong>{d.beta}</strong>
        </div>
      </div>
      {d.can_policy && (
        <Group
          title="Режим доступа"
          footer="Владелец и действующие администраторы проходят в любом режиме — заблокировать себя нельзя."
        >
          {MODES.map(([mode, title, detail]) => (
            <button
              type="button"
              key={mode}
              className="c-row"
              role="radio"
              aria-checked={d.access_mode === mode}
              onClick={async () => {
                if (mode === d.access_mode) return;
                if (
                  await confirm(`Режим «${title}»?`, {
                    body:
                      mode === "public"
                        ? "Доступ откроется всем пользователям."
                        : "Пользователи без одобрения потеряют доступ со следующего запроса. Прогресс сохранится.",
                    confirm: "Сменить режим",
                  })
                )
                  await save("/control/access/policy", { access_mode: mode });
              }}
            >
              <span className="c-text">
                <strong>{title}</strong>
                <small>{detail}</small>
              </span>
              {d.access_mode === mode && (
                <span className="c-check">
                  <Icon name="check" size={18} />
                </span>
              )}
            </button>
          ))}
          <div className="c-row">
            <span className="c-text">
              <strong>Регистрация новых</strong>
              <small>Выключено — новые аккаунты не создаются</small>
            </span>
            <Switch
              label="Регистрация новых"
              checked={d.registration_open}
              onChange={(v) =>
                save("/control/access/policy", { registration_open: v })
              }
            />
          </div>
        </Group>
      )}
      {d.can_maintenance && (
        <Group
          title="Обслуживание"
          footer="Закрывает обучение всем, кроме владельца и администраторов. Прогресс не меняется."
        >
          <div className="c-row">
            <span className="c-text">
              <strong>Режим обслуживания</strong>
              <small>{d.maintenance ? "Включён" : "Выключен"}</small>
            </span>
            <Switch
              label="Режим обслуживания"
              checked={d.maintenance}
              onChange={async (v) => {
                if (
                  await confirm(
                    v ? "Включить обслуживание?" : "Выключить обслуживание?",
                    {
                      danger: v,
                      confirm: v ? "Включить" : "Выключить",
                    },
                  )
                )
                  await save("/control/access/maintenance", { maintenance: v });
              }}
            />
          </div>
          <label className="c-field">
            <span>Сообщение для пользователей</span>
            <textarea
              maxLength={500}
              value={message ?? d.maintenance_message}
              onChange={(e) => setMessage(e.target.value)}
            />
          </label>
          {message !== null &&
            message.trim() &&
            message !== d.maintenance_message && (
              <Row
                title="Сохранить сообщение"
                onClick={async () => {
                  await save("/control/access/maintenance", {
                    maintenance: d.maintenance,
                    maintenance_message: message.trim(),
                  });
                  setMessage(null);
                }}
              />
            )}
        </Group>
      )}
      {c.can("users.access.grant") && (
        <Group title="Заявки">
          {requests.isPending ? (
            <Skeleton rows={2} />
          ) : !requests.data?.items.length ? (
            <p className="c-empty">Новых заявок нет</p>
          ) : (
            requests.data.items.map((p) => (
              <Row
                key={p.telegram_id}
                title={personName(p)}
                detail={(p.note ? `«${p.note}» · ` : "") + when(p.requested_at)}
                to={"/control/users/" + p.telegram_id}
              />
            ))
          )}
        </Group>
      )}
    </>
  );
}
