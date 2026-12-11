import { useEffect, useMemo, useState } from "react";
import { Icon } from "../../components/Icon";
import { setDirty } from "../../platform/leave";
import { haptic } from "../../platform/telegram";
import { Notice, Search, Switch, errorText, useConfirm } from "./kit";

export type Perm = {
  key: string;
  group: string;
  title: string;
  description: string;
  requires: string[];
  sensitive: boolean;
};
export type Registry = {
  groups: { key: string; title: string }[];
  permissions: Perm[];
  presets: PresetInfo[];
};
export type PresetInfo = {
  key: string;
  name: string;
  permissions: string[];
  builtin: boolean;
};

/** Включение тянет зависимости, выключение снимает зависящие права. */
export function toggle(
  reg: Perm[],
  current: Set<string>,
  key: string,
  on: boolean,
) {
  const next = new Set(current);
  const by = new Map(reg.map((p) => [p.key, p]));
  if (on) {
    const stack = [key];
    while (stack.length) {
      const k = stack.pop()!;
      if (next.has(k) && k !== key) continue;
      next.add(k);
      stack.push(...(by.get(k)?.requires ?? []));
    }
  } else {
    const stack = [key];
    while (stack.length) {
      const k = stack.pop()!;
      next.delete(k);
      for (const p of reg)
        if (next.has(p.key) && p.requires.includes(k)) stack.push(p.key);
    }
  }
  return next;
}
export const diff = (from: Set<string>, to: Set<string>) => ({
  add: [...to].filter((k) => !from.has(k)).sort(),
  remove: [...from].filter((k) => !to.has(k)).sort(),
});
export function DiffList({
  reg,
  add,
  remove,
}: {
  reg: Perm[];
  add: string[];
  remove: string[];
}) {
  const title = (k: string) => reg.find((p) => p.key === k)?.title ?? k;
  if (!add.length && !remove.length) return <p>Права не изменятся.</p>;
  return (
    <ul className="c-diff">
      {add.map((k) => (
        <li key={k} className="add">
          + {title(k)}
        </li>
      ))}
      {remove.map((k) => (
        <li key={k} className="remove">
          − {title(k)}
        </li>
      ))}
    </ul>
  );
}

/**
 * Редактор прав: черновик живёт локально до «Сохранить», ошибка сохранения
 * черновик не теряет. Права владельца сюда не попадают — их нет в реестре.
 */
export function PermissionEditor({
  registry,
  initial,
  presets,
  initialPreset,
  onSave,
  label = "Сохранить",
  readOnly,
}: {
  registry: Registry;
  initial: string[];
  presets: PresetInfo[];
  initialPreset?: string | null;
  onSave: (perms: string[], preset: string | null) => Promise<unknown>;
  label?: string;
  readOnly?: boolean;
}) {
  const reg = registry.permissions;
  const base = useMemo(() => new Set(initial), [initial]);
  const [draft, setDraft] = useState(base);
  const [preset, setPreset] = useState<string | null>(initialPreset ?? null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const { confirm, element } = useConfirm();
  useEffect(() => setDraft(new Set(initial)), [initial]);
  const change = diff(base, draft);
  const dirty = change.add.length + change.remove.length > 0;
  useEffect(() => {
    setDirty(
      dirty ? "Изменения прав не сохранены. Уйти без сохранения?" : null,
    );
    return () => setDirty(null);
  }, [dirty]);
  const needle = q.trim().toLowerCase();
  const match = (p: Perm) =>
    !needle ||
    p.title.toLowerCase().includes(needle) ||
    p.key.includes(needle) ||
    p.description.toLowerCase().includes(needle);
  const set = (next: Set<string>) => {
    setDraft(next);
    setPreset(presets.find((p) => sameSet(p.permissions, next))?.name ?? null);
    setState("idle");
  };
  async function save() {
    const sensitive = change.add.filter(
      (k) => reg.find((p) => p.key === k)?.sensitive,
    );
    const ok = await confirm("Сохранить права?", {
      body: (
        <>
          {sensitive.length > 0 && (
            <p>
              <strong>Чувствительные права:</strong>{" "}
              {sensitive
                .map((k) => reg.find((p) => p.key === k)?.title)
                .join(", ")}
            </p>
          )}
          <DiffList reg={reg} {...change} />
        </>
      ),
      confirm: label,
    });
    if (!ok) return;
    setState("saving");
    setError(null);
    try {
      await onSave([...draft].sort(), preset);
      haptic("success");
      setState("saved");
    } catch (e) {
      haptic("error");
      setError(errorText(e));
      setState("idle");
    }
  }
  return (
    <div className="c-perms">
      {element}
      {!readOnly && (
        <div className="c-chips" role="group" aria-label="Наборы прав">
          {presets.map((p) => (
            <button
              type="button"
              key={p.key}
              aria-pressed={preset === p.name}
              onClick={() => {
                haptic();
                setDraft(new Set(p.permissions));
                setPreset(p.name);
                setState("idle");
              }}
            >
              {p.name}
            </button>
          ))}
          <button type="button" aria-pressed={!preset} disabled>
            Custom
          </button>
        </div>
      )}
      <Search value={q} onChange={setQ} placeholder="Поиск права" />
      {registry.groups.map((g) => {
        const items = reg.filter((p) => p.group === g.key);
        const shown = items.filter(match);
        if (!shown.length) return null;
        const on = items.filter((p) => draft.has(p.key)).length;
        const expanded = needle
          ? true
          : (open[g.key] ?? items.some((p) => base.has(p.key)));
        return (
          <section className="c-group" key={g.key}>
            <div className="c-group-title">
              <h2>
                <button
                  type="button"
                  className="c-fold"
                  aria-expanded={expanded}
                  onClick={() => setOpen({ ...open, [g.key]: !expanded })}
                >
                  <Icon name="chev" size={12} /> {g.title}{" "}
                  <span className="c-count">
                    {on}/{items.length}
                  </span>
                </button>
              </h2>
              {!readOnly && expanded && (
                <span className="c-bulk">
                  <button
                    type="button"
                    onClick={() =>
                      set(
                        items.reduce(
                          (s, p) => toggle(reg, s, p.key, true),
                          draft,
                        ),
                      )
                    }
                  >
                    Все
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      set(
                        items.reduce(
                          (s, p) => toggle(reg, s, p.key, false),
                          draft,
                        ),
                      )
                    }
                  >
                    Ничего
                  </button>
                </span>
              )}
            </div>
            {expanded && (
              <div className="c-list">
                {shown.map((p) => (
                  <div className="c-row" key={p.key}>
                    <span className="c-text">
                      <strong>
                        {p.title}
                        {p.sensitive && (
                          <span className="c-flag" title="Чувствительное право">
                            {" "}
                            ●
                          </span>
                        )}
                      </strong>
                      <small>
                        {p.description}
                        {p.requires.length > 0 && (
                          <>
                            {p.description && " · "}
                            Требует:{" "}
                            {p.requires
                              .map(
                                (r) => reg.find((x) => x.key === r)?.title ?? r,
                              )
                              .join(", ")}
                          </>
                        )}
                      </small>
                    </span>
                    <Switch
                      label={p.title}
                      checked={draft.has(p.key)}
                      disabled={readOnly || state === "saving"}
                      onChange={(v) => set(toggle(reg, draft, p.key, v))}
                    />
                  </div>
                ))}
              </div>
            )}
          </section>
        );
      })}
      {error && (
        <Notice tone="error">
          {error} Черновик сохранён — можно повторить.
        </Notice>
      )}
      {!readOnly && (
        <div className="c-bar">
          <span data-dirty={dirty}>
            {draft.size} из {reg.length}
            {dirty
              ? " · не сохранено"
              : state === "saved"
                ? " · сохранено"
                : ""}
          </span>
          <button
            type="button"
            className="c-btn"
            disabled={!dirty || state === "saving"}
            onClick={() => {
              setDraft(new Set(base));
              setPreset(initialPreset ?? null);
              setError(null);
            }}
          >
            Сбросить
          </button>
          <button
            type="button"
            className="c-btn primary"
            disabled={!dirty || state === "saving"}
            onClick={save}
          >
            {state === "saving" ? "Сохранение…" : label}
          </button>
        </div>
      )}
    </div>
  );
}
export const sameSet = (a: string[], b: Set<string>) =>
  a.length === b.size && a.every((k) => b.has(k));
