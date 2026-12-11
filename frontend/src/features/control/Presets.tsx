import { useMemo, useState } from "react";
import { Route, Routes, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useData, write } from "../../api/client";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Row,
  Sheet,
  Skeleton,
  Switch,
  errorText,
  useConfirm,
} from "./kit";
import {
  DiffList,
  PermissionEditor,
  type PresetInfo,
  type Registry,
} from "./perm";
import { nameOf, type AdminCard } from "./Admins";

export default function Presets() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":key" element={<Editor />} />
    </Routes>
  );
}

function List() {
  const presets = useData<PresetInfo[]>("/control/presets");
  if (presets.isPending) return <Skeleton />;
  if (presets.isError)
    return <Notice tone="error">{errorText(presets.error)}</Notice>;
  const builtin = presets.data.filter((p) => p.builtin);
  const custom = presets.data.filter((p) => !p.builtin);
  return (
    <>
      <Head
        title="Наборы прав"
        sub="Шаблоны для быстрого назначения. Изменение набора не меняет права уже назначенных администраторов."
      />
      <Group
        title="Встроенные"
        footer="Full Administrator — все делегируемые права, но не права владельца."
      >
        {builtin.map((p) => (
          <Row
            key={p.key}
            icon="layers"
            tone="graphite"
            title={p.name}
            value={p.permissions.length}
            to={"/control/presets/" + encodeURIComponent(p.key)}
          />
        ))}
      </Group>
      <Group title="Собственные">
        {custom.map((p) => (
          <Row
            key={p.key}
            icon="layers"
            tone="gold"
            title={p.name}
            value={p.permissions.length}
            to={"/control/presets/" + encodeURIComponent(p.key)}
          />
        ))}
        <Row
          icon="pen"
          tone="blue"
          title="Новый набор"
          to="/control/presets/new"
        />
      </Group>
    </>
  );
}

function Editor() {
  const { key = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const registry = useData<Registry>("/control/registry");
  const presets = useData<PresetInfo[]>("/control/presets");
  const { confirm, element } = useConfirm();
  const [name, setName] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isNew = key === "new";
  const preset = presets.data?.find((p) => p.key === key);
  const initial = useMemo(() => preset?.permissions ?? [], [preset]);
  const refresh = () =>
    qc.invalidateQueries({ queryKey: ["/control/presets"] });
  if (registry.isPending || presets.isPending) return <Skeleton rows={6} />;
  if (registry.isError || presets.isError)
    return <Notice tone="error">Не удалось загрузить наборы.</Notice>;
  if (!isNew && !preset) return <Notice tone="error">Набор не найден.</Notice>;
  const title = name ?? preset?.name ?? "";
  const id = key.startsWith("custom:") ? key.slice(7) : null;
  async function duplicate() {
    try {
      const made = await write<{ key: string }>("/control/presets", "POST", {
        name: `${preset!.name} (копия)`.slice(0, 64),
        permissions: preset!.permissions,
      });
      haptic("success");
      await refresh();
      nav("/control/presets/" + encodeURIComponent(made.key), {
        replace: true,
      });
    } catch (e) {
      setError(errorText(e));
    }
  }
  return (
    <>
      {element}
      <Head
        title={isNew ? "Новый набор" : (preset?.name ?? "")}
        sub={preset?.builtin ? "Встроенный набор — только просмотр" : undefined}
      />
      {error && <Notice tone="error">{error}</Notice>}
      {!preset?.builtin && (
        <Group title="Название">
          <label className="c-field">
            <span className="sr-only">Название</span>
            <input
              maxLength={64}
              value={title}
              placeholder="Например, Поддержка выходного дня"
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          {!isNew && name !== null && name.trim() && name !== preset?.name && (
            <Row
              title="Сохранить название"
              onClick={async () => {
                try {
                  await write("/control/presets/" + id, "PUT", {
                    name: name.trim(),
                    permissions: preset!.permissions,
                  });
                  setName(null);
                  await refresh();
                } catch (e) {
                  setError(errorText(e));
                }
              }}
            />
          )}
        </Group>
      )}
      <Group>
        {!isNew && (
          <Row
            icon="copy"
            tone="blue"
            title="Дублировать"
            onClick={duplicate}
          />
        )}
        {!isNew && (
          <Row
            icon="users"
            tone="indigo"
            title="Применить к администраторам"
            onClick={() => setApplying(true)}
          />
        )}
      </Group>
      <PermissionEditor
        registry={registry.data}
        presets={[]}
        initial={initial}
        readOnly={preset?.builtin}
        label={isNew ? "Создать" : "Сохранить"}
        onSave={async (permissions) => {
          if (!title.trim()) throw new Error("Укажите название набора.");
          if (isNew) {
            const made = await write<{ key: string }>(
              "/control/presets",
              "POST",
              {
                name: title.trim(),
                permissions,
              },
            );
            await refresh();
            nav("/control/presets/" + encodeURIComponent(made.key), {
              replace: true,
            });
          } else {
            await write("/control/presets/" + id, "PUT", {
              name: title.trim(),
              permissions,
            });
            await refresh();
          }
        }}
      />
      {id && (
        <Group>
          <button
            type="button"
            className="c-row c-danger"
            onClick={async () => {
              if (
                await confirm("Удалить набор?", {
                  body: "Права администраторов, которым он применялся, не изменятся.",
                  confirm: "Удалить",
                  danger: true,
                })
              ) {
                try {
                  await write("/control/presets/" + id, "DELETE");
                  await refresh();
                  nav("/control/presets", { replace: true });
                } catch (e) {
                  setError(errorText(e));
                }
              }
            }}
          >
            Удалить набор
          </button>
        </Group>
      )}
      {applying && preset && (
        <Apply
          preset={preset}
          registry={registry.data}
          onClose={() => setApplying(false)}
        />
      )}
    </>
  );
}

type Change = { telegram_id: string; add: string[]; remove: string[] };
function Apply({
  preset,
  registry,
  onClose,
}: {
  preset: PresetInfo;
  registry: Registry;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const admins = useData<AdminCard[]>("/control/admins?q=&status=");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<Change[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const list = admins.data?.filter((a) => a.status !== "revoked") ?? [];
  async function run(dry: boolean) {
    setError(null);
    try {
      const r = await write<{ changes: Change[] }>(
        "/control/presets/apply",
        "POST",
        {
          preset: preset.key,
          telegram_ids: [...picked],
          dry_run: dry,
        },
      );
      if (dry) setPreview(r.changes);
      else {
        haptic("success");
        setDone(true);
        await qc.invalidateQueries({
          predicate: ({ queryKey }) =>
            String(queryKey[0]).startsWith("/control/admins"),
        });
      }
    } catch (e) {
      setError(errorText(e));
    }
  }
  return (
    <Sheet title={`Применить «${preset.name}»`} onClose={onClose}>
      {done ? (
        <Notice tone="ok">Набор применён. Права действуют сразу.</Notice>
      ) : preview ? (
        <>
          <p className="c-sheet-body">Проверьте изменения перед применением:</p>
          {preview.map((c) => {
            const a = list.find((x) => x.telegram_id === c.telegram_id);
            return (
              <div key={c.telegram_id} className="c-change">
                <strong>{a ? nameOf(a) : c.telegram_id}</strong>
                <DiffList
                  reg={registry.permissions}
                  add={c.add}
                  remove={c.remove}
                />
              </div>
            );
          })}
        </>
      ) : list.length === 0 ? (
        <p className="c-empty">Нет администраторов для применения.</p>
      ) : (
        <div className="c-list">
          {list.map((a) => (
            <div className="c-row" key={a.telegram_id}>
              <span className="c-text">
                <strong>{nameOf(a)}</strong>
                <small>
                  ID {a.telegram_id} · {a.permission_count} прав
                </small>
              </span>
              <Switch
                label={nameOf(a)}
                checked={picked.has(a.telegram_id)}
                onChange={(v) => {
                  const next = new Set(picked);
                  if (v) next.add(a.telegram_id);
                  else next.delete(a.telegram_id);
                  setPicked(next);
                }}
              />
            </div>
          ))}
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="c-actions">
        <button type="button" className="c-btn" onClick={onClose}>
          {done ? "Готово" : "Отмена"}
        </button>
        {!done && (
          <button
            type="button"
            className="c-btn primary"
            disabled={picked.size === 0}
            onClick={() => run(!preview)}
          >
            {preview ? "Применить" : "Показать изменения"}
          </button>
        )}
      </div>
    </Sheet>
  );
}
