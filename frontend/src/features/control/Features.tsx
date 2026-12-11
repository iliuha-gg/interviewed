import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Seg,
  Skeleton,
  Switch,
  errorText,
  when,
} from "./kit";

type Flag = {
  key: string;
  title: string;
  description: string;
  enabled: boolean;
  audience: "everyone" | "owner" | "admins" | "beta" | "selected";
  users: string[];
  updated_at: string | null;
};
const AUD = [
  ["everyone", "Все"],
  ["beta", "Бета"],
  ["admins", "Команда"],
  ["owner", "Владелец"],
  ["selected", "Выбранные"],
] as const;

export default function Features() {
  const q = useData<{ items: Flag[]; can_manage: boolean }>(
    "/control/features",
  );
  return (
    <>
      <Head
        title="Функции"
        sub="Защиты безопасности не являются флагами и не выключаются."
      />
      {q.isPending ? (
        <Skeleton />
      ) : q.isError ? (
        <Notice tone="error">{errorText(q.error)}</Notice>
      ) : (
        q.data.items.map((f) => (
          <FlagCard key={f.key} f={f} manage={q.data.can_manage} />
        ))
      )}
    </>
  );
}

function FlagCard({ f, manage }: { f: Flag; manage: boolean }) {
  const qc = useQueryClient();
  const [ids, setIds] = useState(f.users.join(", "));
  const [error, setError] = useState<string | null>(null);
  async function save(
    patch: Partial<Pick<Flag, "enabled" | "audience">>,
    users = ids,
  ) {
    setError(null);
    try {
      await write("/control/features/" + f.key, "PUT", {
        enabled: patch.enabled ?? f.enabled,
        audience: patch.audience ?? f.audience,
        users: users
          .split(/[^\d]+/)
          .filter(Boolean)
          .map(Number),
      });
      haptic("selection");
      await qc.invalidateQueries({ queryKey: ["/control/features"] });
      await qc.invalidateQueries({ queryKey: ["/features"] });
    } catch (e) {
      haptic("error");
      setError(errorText(e));
    }
  }
  return (
    <Group
      footer={f.updated_at ? `Изменено ${when(f.updated_at)}` : "По умолчанию"}
    >
      <div className="c-row">
        <span className="c-text">
          <strong>{f.title}</strong>
          <small>{f.description}</small>
        </span>
        <Switch
          label={f.title}
          checked={f.enabled}
          disabled={!manage}
          onChange={(v) => save({ enabled: v })}
        />
      </div>
      {f.enabled && (
        <div className="c-pad">
          {manage ? (
            <Seg
              label={`Аудитория: ${f.title}`}
              value={f.audience}
              onChange={(v) => save({ audience: v })}
              options={AUD}
            />
          ) : (
            <p className="c-empty">
              Аудитория: {AUD.find(([k]) => k === f.audience)?.[1]}
            </p>
          )}
        </div>
      )}
      {f.enabled && f.audience === "selected" && manage && (
        <label className="c-field">
          <span>Telegram ID через запятую</span>
          <input
            value={ids}
            inputMode="numeric"
            onChange={(e) => setIds(e.target.value)}
            onBlur={() => save({}, ids)}
          />
        </label>
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </Group>
  );
}
