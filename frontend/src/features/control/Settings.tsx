import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { haptic } from "../../platform/telegram";
import { Group, Head, Notice, Row, Skeleton, Switch, errorText } from "./kit";

type Values = Record<string, unknown>;
const SWITCHES = [
  [
    "registration_open",
    "Регистрация новых пользователей",
    "Выключено — войти могут только уже зарегистрированные",
  ],
  [
    "feedback_enabled",
    "Обратная связь",
    "Кнопка «Сообщить об ошибке» и приём сообщений",
  ],
  [
    "notify_access_requests",
    "Уведомлять о заявках",
    "Сообщение владельцу в Telegram через очередь рассылок",
  ],
] as const;
const NUMBERS = [
  ["invite_default_days", "Срок приглашения по умолчанию, дней", 365],
  ["invite_default_uses", "Использований приглашения по умолчанию", 10000],
] as const;

export default function Settings() {
  const qc = useQueryClient();
  const q = useData<Values>("/control/settings");
  const [error, setError] = useState<string | null>(null);
  async function save(key: string, value: unknown) {
    setError(null);
    try {
      await write("/control/settings/" + key, "PUT", { value });
      haptic("selection");
      await qc.invalidateQueries({ queryKey: ["/control/settings"] });
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
  }
  if (q.isPending) return <Skeleton />;
  if (q.isError) return <Notice tone="error">{errorText(q.error)}</Notice>;
  const v = q.data;
  return (
    <>
      <Head
        title="Настройки"
        sub="Только параметры продукта. Секреты и окружение здесь не редактируются."
      />
      {error && <Notice tone="error">{error}</Notice>}
      <Group>
        {SWITCHES.map(([k, t, d]) => (
          <div className="c-row" key={k}>
            <span className="c-text">
              <strong>{t}</strong>
              <small>{d}</small>
            </span>
            <Switch
              label={t}
              checked={v[k] === true}
              onChange={(x) => save(k, x)}
            />
          </div>
        ))}
      </Group>
      <Group title="Приглашения" footer="0 — без ограничения.">
        {NUMBERS.map(([k, t, max]) => (
          <label className="c-field" key={k}>
            <span>{t}</span>
            <input
              type="number"
              min={0}
              max={max}
              defaultValue={String(v[k])}
              onBlur={(e) => {
                const n = Number(e.target.value);
                if (Number.isInteger(n) && n !== v[k]) void save(k, n);
              }}
            />
          </label>
        ))}
      </Group>
      <Group title="Другие разделы">
        <Row
          icon="lock"
          tone="green"
          title="Режим доступа и обслуживание"
          to="/control/access"
        />
        <Row icon="toggle" tone="blue" title="Функции" to="/control/features" />
        <Row
          icon="key"
          tone="gold"
          title="Администраторы"
          to="/control/admins"
        />
        <Row
          icon="layers"
          tone="graphite"
          title="Наборы прав"
          to="/control/presets"
        />
      </Group>
    </>
  );
}
