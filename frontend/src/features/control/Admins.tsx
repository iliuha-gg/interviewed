import { useMemo, useState } from "react";
import { Route, Routes, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Pill,
  Row,
  Search,
  Seg,
  Sheet,
  Skeleton,
  day,
  errorText,
  useConfirm,
  when,
} from "./kit";
import { PermissionEditor, type PresetInfo, type Registry } from "./perm";

type Person = {
  username: string | null;
  first_name: string | null;
  last_name: string | null;
  photo_url: string | null;
  last_login_at: string;
} | null;
export type AdminCard = {
  telegram_id: string;
  status: "pending" | "active" | "suspended" | "expired" | "revoked";
  preset: string | null;
  note: string | null;
  expires_at: string | null;
  appointed_at: string;
  last_active_at: string | null;
  revision: number;
  permission_count: number;
  user: Person;
};
type Profile = AdminCard & {
  permissions: string[];
  history: {
    at: string;
    action: string;
    target: string;
    result: string;
    by_self: boolean;
  }[];
};
export const STATUS: Record<AdminCard["status"], [string, string]> = {
  pending: ["Ожидает входа", "blue"],
  active: ["Активен", "green"],
  suspended: ["Приостановлен", "orange"],
  expired: ["Срок истёк", "orange"],
  revoked: ["Отозван", "red"],
};
export const ACTIONS: Record<string, string> = {
  "admin.appoint": "Назначение",
  "admin.permissions": "Изменение прав",
  "admin.suspend": "Приостановка",
  "admin.reactivate": "Возобновление",
  "admin.expiry": "Срок полномочий",
  "admin.note": "Заметка",
  "admin.revoke": "Отзыв прав",
  "preset.apply": "Применён набор",
  "authorization.denied": "Отказ в доступе",
};
export const nameOf = (a: { user: Person; telegram_id: string }) =>
  a.user
    ? [a.user.first_name, a.user.last_name].filter(Boolean).join(" ") ||
      (a.user.username ? "@" + a.user.username : "Без имени")
    : "Ещё не входил";

export default function Admins() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":id" element={<AdminProfile />} />
    </Routes>
  );
}

function Face({ a, size = 30 }: { a: AdminCard; size?: number }) {
  const photo = a.user?.photo_url;
  const letters =
    [a.user?.first_name, a.user?.last_name].map((n) => n?.[0]).join("") || "#";
  return (
    <span
      className="c-face"
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      {photo?.startsWith("https://") ? <img src={photo} alt="" /> : letters}
    </span>
  );
}

function List() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<"" | AdminCard["status"]>("");
  const [adding, setAdding] = useState(false);
  const list = useData<AdminCard[]>(
    "/control/admins?q=" + encodeURIComponent(q.trim()) + "&status=" + status,
  );
  return (
    <>
      <Head
        title="Администраторы"
        sub="Только владелец назначает и меняет права"
      >
        <button
          type="button"
          className="c-btn gold"
          onClick={() => setAdding(true)}
        >
          Назначить
        </button>
      </Head>
      <Search
        value={q}
        onChange={setQ}
        placeholder="Имя, @username или Telegram ID"
      />
      <Seg
        label="Статус"
        value={status}
        onChange={setStatus}
        options={[
          ["", "Все"],
          ["active", "Активные"],
          ["pending", "Ожидают"],
          ["suspended", "Пауза"],
          ["expired", "Истекли"],
          ["revoked", "Отозваны"],
        ]}
      />
      {list.isPending ? (
        <Skeleton />
      ) : list.isError ? (
        <Notice tone="error">{errorText(list.error)}</Notice>
      ) : list.data.length === 0 ? (
        <Group>
          <p className="c-empty">
            {q || status
              ? "Никого не найдено."
              : "Администраторов пока нет. Назначьте первого по Telegram ID — права выдаются точечно."}
          </p>
        </Group>
      ) : (
        <Group>
          {list.data.map((a) => (
            <Row
              key={a.telegram_id}
              title={
                <span className="c-inline">
                  <Face a={a} /> {nameOf(a)}
                </span>
              }
              detail={
                <>
                  {a.user?.username ? "@" + a.user.username + " · " : ""}ID{" "}
                  {a.telegram_id} · {a.permission_count} прав
                  {a.preset ? " · " + a.preset : ""}
                </>
              }
              value={
                <Pill tone={STATUS[a.status][1]}>{STATUS[a.status][0]}</Pill>
              }
              to={"/control/admins/" + a.telegram_id}
            />
          ))}
        </Group>
      )}
      {adding && <Appoint onClose={() => setAdding(false)} />}
    </>
  );
}

function Appoint({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const presets = useData<PresetInfo[]>("/control/presets");
  const [id, setId] = useState("");
  const [preset, setPreset] = useState("");
  const [expires, setExpires] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = /^[1-9]\d{0,15}$/.test(id.trim());
  const chosen = presets.data?.find((p) => p.key === preset);
  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await write("/control/admins", "POST", {
        telegram_id: id.trim(),
        permissions: chosen?.permissions ?? [],
        preset: chosen?.name ?? null,
        expires_at: expires
          ? new Date(expires + "T23:59:59").toISOString()
          : null,
        note: note.trim() || null,
      });
      haptic("success");
      await qc.invalidateQueries({
        queryKey: ["/control/admins"],
        exact: false,
      });
      onClose();
      nav("/control/admins/" + id.trim());
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet title="Новый администратор" onClose={onClose}>
      <p className="c-sheet-body">
        Права начнут действовать после первого входа через Telegram — личность
        подтверждается подписью, а не именем пользователя.
      </p>
      <div className="c-list c-form">
        <label className="c-field">
          <span>Telegram ID</span>
          <input
            inputMode="numeric"
            autoComplete="off"
            placeholder="Например, 123456789"
            value={id}
            onChange={(e) => setId(e.target.value.replace(/\D/g, ""))}
            aria-invalid={id !== "" && !valid}
          />
        </label>
        <label className="c-field">
          <span>Набор прав</span>
          <select value={preset} onChange={(e) => setPreset(e.target.value)}>
            <option value="">Без прав — настроить позже</option>
            {presets.data?.map((p) => (
              <option key={p.key} value={p.key}>
                {p.name} · {p.permissions.length}
              </option>
            ))}
          </select>
        </label>
        <label className="c-field">
          <span>Действует до (необязательно)</span>
          <input
            type="date"
            value={expires}
            onChange={(e) => setExpires(e.target.value)}
          />
        </label>
        <label className="c-field">
          <span>Заметка (видна только владельцу)</span>
          <textarea
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        <button type="button" className="c-btn" onClick={onClose}>
          Отмена
        </button>
        <button
          type="button"
          className="c-btn primary"
          disabled={!valid || busy}
          onClick={submit}
        >
          {busy ? "Назначение…" : "Назначить"}
        </button>
      </div>
    </Sheet>
  );
}

function AdminProfile() {
  const { id = "" } = useParams();
  const path = "/control/admins/" + id;
  const qc = useQueryClient();
  const nav = useNavigate();
  const a = useData<Profile>(path);
  const registry = useData<Registry>("/control/registry");
  const presets = useData<PresetInfo[]>("/control/presets");
  const { confirm, element } = useConfirm();
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const initial = useMemo(
    () => a.data?.permissions ?? [],
    [a.data?.permissions],
  );
  const refresh = () =>
    qc.invalidateQueries({
      predicate: ({ queryKey }) =>
        String(queryKey[0]).startsWith("/control/admins"),
    });
  async function act(body: Record<string, unknown>) {
    setError(null);
    try {
      await write(path, "PUT", { ...body, revision: a.data!.revision });
      haptic("success");
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
    await refresh();
  }
  if (a.isPending || registry.isPending || presets.isPending)
    return <Skeleton rows={6} />;
  if (a.isError) return <Notice tone="error">{errorText(a.error)}</Notice>;
  if (registry.isError || presets.isError)
    return <Notice tone="error">Не удалось загрузить права.</Notice>;
  const d = a.data;
  const revoked = d.status === "revoked";
  return (
    <>
      {element}
      <header className="c-profile">
        <Face a={d} size={64} />
        <div>
          <h1>{nameOf(d)}</h1>
          <p>
            {d.user?.username && <>@{d.user.username} · </>}
            <span className="c-mono">ID {d.telegram_id}</span>
          </p>
          <Pill tone={STATUS[d.status][1]}>{STATUS[d.status][0]}</Pill>
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <Group title="Сведения">
        <Row title="Назначен" value={day(d.appointed_at)} />
        <Row title="Последняя активность" value={when(d.last_active_at)} />
        <Row title="Набор" value={d.preset ?? "Custom"} />
        <Row
          title="Прав"
          value={`${d.permission_count} из ${registry.data.permissions.length}`}
        />
      </Group>
      {!revoked && (
        <Group
          title="Полномочия"
          footer="Приостановка и истечение срока снимают доступ сразу, со следующего запроса. Права сохраняются."
        >
          <Row
            title={d.status === "suspended" ? "Возобновить" : "Приостановить"}
            detail={
              d.status === "suspended"
                ? "Вернуть доступ с прежними правами"
                : "Временно закрыть доступ"
            }
            onClick={async () => {
              const suspend = d.status !== "suspended";
              if (
                await confirm(
                  suspend
                    ? "Приостановить администратора?"
                    : "Возобновить доступ?",
                  {
                    confirm: suspend ? "Приостановить" : "Возобновить",
                    danger: suspend,
                  },
                )
              )
                await act({ status: suspend ? "suspended" : "active" });
            }}
          />
          <label className="c-row">
            <span className="c-text">
              <strong>Действует до</strong>
              <small>{d.expires_at ? when(d.expires_at) : "Без срока"}</small>
            </span>
            <input
              type="date"
              aria-label="Новый срок"
              className="c-date"
              onChange={async (e) => {
                const v = e.target.value;
                if (v)
                  await act({
                    expires_at: new Date(v + "T23:59:59").toISOString(),
                  });
              }}
            />
          </label>
          {d.expires_at && (
            <Row
              title="Убрать срок"
              onClick={() => act({ clear_expiry: true })}
            />
          )}
        </Group>
      )}
      {!revoked && (
        <Group title="Заметка" footer="Видна только владельцу.">
          <label className="c-field">
            <span className="sr-only">Заметка</span>
            <textarea
              maxLength={2000}
              value={note ?? d.note ?? ""}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          {note !== null && note !== (d.note ?? "") && (
            <Row
              title="Сохранить заметку"
              onClick={async () => {
                await act({ note });
                setNote(null);
              }}
            />
          )}
        </Group>
      )}
      {!revoked ? (
        <>
          <h2 className="c-section">Права</h2>
          <PermissionEditor
            registry={registry.data}
            presets={presets.data}
            initial={initial}
            initialPreset={d.preset}
            onSave={async (permissions, preset) => {
              await write(path + "/permissions", "PUT", {
                permissions,
                preset,
                revision: d.revision,
              });
              await refresh();
            }}
          />
        </>
      ) : (
        <Notice>
          Права отозваны. Чтобы вернуть доступ, назначьте администратора заново.
        </Notice>
      )}
      <Group title="Последние действия">
        {d.history.length === 0 ? (
          <p className="c-empty">Действий пока нет</p>
        ) : (
          d.history.map((h, i) => (
            <Row
              key={i}
              title={ACTIONS[h.action] ?? h.action}
              detail={(h.by_self ? "Сам · " : "Владелец · ") + h.target}
              value={
                <span className="c-inline">
                  {h.result !== "ok" && <Pill tone="red">отказ</Pill>}{" "}
                  {when(h.at)}
                </span>
              }
            />
          ))
        )}
      </Group>
      {!revoked && (
        <Group footer="Отзыв удаляет все права. История сохраняется, назначить можно снова.">
          <button
            type="button"
            className="c-row c-danger"
            onClick={async () => {
              if (
                await confirm("Отозвать все права?", {
                  body: `${nameOf(d)} сразу потеряет доступ к разделу Admin. Учебный прогресс сохранится.`,
                  confirm: "Отозвать",
                  danger: true,
                })
              ) {
                try {
                  await write(path, "DELETE");
                  haptic("success");
                  await refresh();
                  nav("/control/admins", { replace: true });
                } catch (e) {
                  setError(errorText(e));
                }
              }
            }}
          >
            Отозвать права администратора
          </button>
        </Group>
      )}
    </>
  );
}
