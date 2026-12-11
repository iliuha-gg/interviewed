import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Pager,
  Pill,
  Row,
  Sheet,
  Skeleton,
  Switch,
  day,
  errorText,
  useConfirm,
} from "./kit";

type Invite = {
  id: number;
  label: string | null;
  code: string;
  link: string | null;
  start_param: string;
  created_by: string;
  created_at: string;
  expires_at: string | null;
  max_uses: number | null;
  uses: number;
  remaining: number | null;
  grants_beta: boolean;
  access_days: number | null;
  status: "active" | "expired" | "exhausted" | "revoked";
};
type Listing = {
  items: Invite[];
  more: boolean;
  defaults: { expires_in_days: number | null; max_uses: number | null };
  bot_configured: boolean;
};
const STATUS: Record<Invite["status"], [string, string]> = {
  active: ["Активно", "green"],
  expired: ["Истекло", "orange"],
  exhausted: ["Исчерпано", "orange"],
  revoked: ["Отозвано", "red"],
};

export default function Invitations() {
  const c = useControl();
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = useData<Listing>("/control/invitations?page=" + page);
  const { confirm, element } = useConfirm();
  const refresh = () =>
    qc.invalidateQueries({
      predicate: ({ queryKey }) =>
        String(queryKey[0]).startsWith("/control/invitations"),
    });
  async function copy(i: Invite) {
    try {
      await navigator.clipboard.writeText(i.link ?? i.code);
      haptic("success");
      setCopied(i.id);
      setTimeout(() => setCopied(null), 1600);
    } catch {
      setError("Не удалось скопировать. Выделите ссылку вручную.");
    }
  }
  return (
    <>
      {element}
      <Head
        title="Приглашения"
        sub="Ссылки дают доступ к обучению, но никогда — права администратора"
      >
        {c.can("invitations.create") && (
          <button
            type="button"
            className="c-btn gold"
            onClick={() => setCreating(true)}
          >
            Создать
          </button>
        )}
      </Head>
      {error && <Notice tone="error">{error}</Notice>}
      {list.data && !list.data.bot_configured && (
        <Notice>
          Имя бота не задано (APP_BOT_USERNAME): копируется код приглашения. Его
          можно ввести на экране доступа или передать как
          start=invite_&lt;код&gt;.
        </Notice>
      )}
      {list.isPending ? (
        <Skeleton />
      ) : list.isError ? (
        <Notice tone="error">{errorText(list.error)}</Notice>
      ) : list.data.items.length === 0 ? (
        <Group>
          <p className="c-empty">
            Приглашений пока нет. Создайте первое — например, на одного человека
            и 14 дней.
          </p>
        </Group>
      ) : (
        <>
          {list.data.items.map((i) => (
            <Group
              key={i.id}
              title={i.label || `Приглашение №${i.id}`}
              action={
                <Pill tone={STATUS[i.status][1]}>{STATUS[i.status][0]}</Pill>
              }
            >
              <Row
                title="Использовано"
                value={
                  i.max_uses
                    ? `${i.uses} из ${i.max_uses} · осталось ${i.remaining}`
                    : `${i.uses} · без лимита`
                }
              />
              <Row
                title="Создано"
                detail={`ID ${i.created_by}`}
                value={day(i.created_at)}
              />
              <Row
                title="Действует до"
                value={i.expires_at ? day(i.expires_at) : "Бессрочно"}
              />
              <Row
                title="Даёт"
                value={[
                  i.grants_beta ? "бета" : null,
                  i.access_days
                    ? `доступ на ${i.access_days} дн.`
                    : "бессрочный доступ",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              />
              {i.status === "active" && (
                <Row
                  title={
                    copied === i.id
                      ? "Скопировано"
                      : i.link
                        ? "Скопировать ссылку"
                        : "Скопировать код"
                  }
                  detail={<span className="c-mono">{i.link ?? i.code}</span>}
                  onClick={() => copy(i)}
                />
              )}
              {i.status === "active" && c.can("invitations.revoke") && (
                <button
                  type="button"
                  className="c-row c-danger"
                  onClick={async () => {
                    if (
                      await confirm("Отозвать приглашение?", {
                        body: "Ссылка перестанет работать. Уже выданный доступ сохранится.",
                        danger: true,
                        confirm: "Отозвать",
                      })
                    ) {
                      try {
                        await write("/control/invitations/" + i.id, "DELETE");
                        await refresh();
                      } catch (e) {
                        setError(errorText(e));
                      }
                    }
                  }}
                >
                  Отозвать
                </button>
              )}
            </Group>
          ))}
          <Pager page={page} more={list.data.more} onPage={setPage} />
        </>
      )}
      {creating && list.data && (
        <Create
          defaults={list.data.defaults}
          onClose={() => setCreating(false)}
          onDone={async () => {
            setCreating(false);
            setPage(1);
            await refresh();
          }}
        />
      )}
    </>
  );
}

function Create({
  defaults,
  onClose,
  onDone,
}: {
  defaults: Listing["defaults"];
  onClose: () => void;
  onDone: () => void;
}) {
  const [label, setLabel] = useState("");
  const [uses, setUses] = useState(String(defaults.max_uses ?? ""));
  const [days, setDays] = useState(String(defaults.expires_in_days ?? ""));
  const [access, setAccess] = useState("");
  const [beta, setBeta] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const num = (v: string) => (v.trim() ? Number(v) : null);
  return (
    <Sheet title="Новое приглашение" onClose={onClose}>
      <div className="c-list c-form">
        <label className="c-field">
          <span>Название (необязательно)</span>
          <input
            maxLength={120}
            value={label}
            onChange={(e) => setLabel(e.target.value)}
          />
        </label>
        <label className="c-field">
          <span>Сколько раз можно использовать (пусто — без лимита)</span>
          <input
            inputMode="numeric"
            value={uses}
            onChange={(e) => setUses(e.target.value.replace(/\D/g, ""))}
          />
        </label>
        <label className="c-field">
          <span>Ссылка действует, дней (пусто — бессрочно)</span>
          <input
            inputMode="numeric"
            value={days}
            onChange={(e) => setDays(e.target.value.replace(/\D/g, ""))}
          />
        </label>
        <label className="c-field">
          <span>Доступ после принятия, дней (пусто — бессрочно)</span>
          <input
            inputMode="numeric"
            value={access}
            onChange={(e) => setAccess(e.target.value.replace(/\D/g, ""))}
          />
        </label>
        <div className="c-row">
          <span className="c-text">
            <strong>Бета-доступ</strong>
            <small>Открывает функции для бета-пользователей</small>
          </span>
          <Switch label="Бета-доступ" checked={beta} onChange={setBeta} />
        </div>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        <button type="button" className="c-btn" onClick={onClose}>
          Отмена
        </button>
        <button
          type="button"
          className="c-btn primary"
          onClick={async () => {
            try {
              await write("/control/invitations", "POST", {
                label: label.trim() || null,
                max_uses: num(uses),
                expires_in_days: num(days),
                access_days: num(access),
                grants_beta: beta,
              });
              haptic("success");
              onDone();
            } catch (e) {
              setError(errorText(e));
            }
          }}
        >
          Создать
        </button>
      </div>
    </Sheet>
  );
}
