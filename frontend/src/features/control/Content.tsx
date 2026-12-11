import { useEffect, useMemo, useState } from "react";
import { Link, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { download, params, request, useData, write } from "../../api/client";
import { useControl } from "../../api/control";
import { setDirty } from "../../platform/leave";
import { haptic } from "../../platform/telegram";
import {
  Group,
  Head,
  Notice,
  Pager,
  Pill,
  Row,
  Search,
  Seg,
  Skeleton,
  Switch,
  errorText,
  useConfirm,
  when,
} from "./kit";

type Kind = "quiz" | "lesson" | "chapter" | "subject";
type Doc = Record<string, unknown>;
type Item = { id: string; title: string; state: string; has_draft: boolean };
type Card = {
  kind: Kind;
  key: string;
  doc: Doc | null;
  live: Doc | null;
  has_draft: boolean;
  state: string;
  revision: string;
  source: { id: number; question: string; code: string | null } | null;
  stats: { answered: number; correct: number; versions: number } | null;
};
const KINDS = [
  ["quiz", "Задания"],
  ["lesson", "Уроки"],
  ["chapter", "Главы"],
  ["subject", "Предметы"],
] as const;
const STATES: Record<string, [string, string]> = {
  published: ["Опубликовано", "green"],
  draft: ["Черновик", "orange"],
  archived: ["Архив", ""],
  unpublished: ["Не опубликовано", "blue"],
};
const CREATE: Record<Kind, string> = {
  quiz: "content.questions.create",
  lesson: "content.lessons.create",
  chapter: "content.lessons.create",
  subject: "content.lessons.create",
};
const EDIT: Record<Kind, string> = {
  quiz: "content.questions.edit",
  lesson: "content.lessons.edit",
  chapter: "content.lessons.edit",
  subject: "content.lessons.edit",
};
const TEMPLATES: Record<Kind, Doc> = {
  quiz: {
    id: "",
    subject_id: "",
    lesson_id: "",
    concept_id: "",
    source_question_id: 0,
    is_extra_practice: true,
    type: "single_choice",
    prompt: "",
    code: null,
    options: [
      { id: "a", text: "", explanation: "" },
      { id: "b", text: "", explanation: "" },
      { id: "c", text: "", explanation: "" },
    ],
    correct_option_id: "a",
  },
  lesson: {
    id: "",
    chapter_id: "",
    title: "",
    overview: "",
    practice: "",
    concepts: [],
  },
  chapter: {
    id: "",
    subject_id: "",
    source_section_id: 1,
    title: "",
    status: "planned",
  },
  subject: { id: "", title: "" },
};

export default function Content() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":kind/:key" element={<Editor />} />
    </Routes>
  );
}

function List() {
  const c = useControl();
  const nav = useNavigate();
  const [kind, setKind] = useState<Kind>("quiz");
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [page, setPage] = useState(1);
  const list = useData<{ items: Item[]; more: boolean }>(
    "/control/content/" + kind + params({ q: q.trim(), state, page }),
  );
  return (
    <>
      <Head
        title="Content Studio"
        sub="Черновик → проверка → публикация. Старые попытки не меняются."
      >
        {c.can(CREATE[kind]) && (
          <button
            type="button"
            className="c-btn gold"
            onClick={() => nav(`/control/content/${kind}/new`)}
          >
            Создать
          </button>
        )}
      </Head>
      <Seg
        label="Тип"
        value={kind}
        onChange={(v) => (setKind(v), setPage(1))}
        options={KINDS}
      />
      <Search
        value={q}
        onChange={(v) => (setQ(v), setPage(1))}
        placeholder="Название или ID"
      />
      <Seg
        label="Статус"
        value={state}
        onChange={(v) => (setState(v), setPage(1))}
        options={[
          ["", "Все"],
          ["published", "Опубликованы"],
          ["draft", "Черновики"],
          ["archived", "Архив"],
        ]}
      />
      {list.isPending ? (
        <Skeleton />
      ) : list.isError ? (
        <Notice tone="error">{errorText(list.error)}</Notice>
      ) : list.data.items.length === 0 ? (
        <Group>
          <p className="c-empty">Ничего не найдено</p>
        </Group>
      ) : (
        <>
          <Group>
            {list.data.items.map((i) => (
              <Row
                key={i.id}
                title={i.title}
                detail={<span className="c-mono">{i.id}</span>}
                value={
                  <Pill tone={STATES[i.state]?.[1]}>
                    {STATES[i.state]?.[0] ?? i.state}
                  </Pill>
                }
                to={`/control/content/${kind}/${encodeURIComponent(i.id)}`}
              />
            ))}
          </Group>
          <Pager page={page} more={list.data.more} onPage={setPage} />
        </>
      )}
      {(c.can("content.export") || c.can("content.import")) && <Transfer />}
    </>
  );
}

type Plan = {
  counts: Record<string, number>;
  changes: unknown[];
  receipt: string;
};
function Transfer() {
  const c = useControl();
  const qc = useQueryClient();
  const { confirm, element } = useConfirm();
  const [bundle, setBundle] = useState<Doc | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function dry(doc: Doc) {
    setError(null);
    try {
      setPlan(
        await write<Plan>("/control/content/import", "POST", { bundle: doc }),
      );
    } catch (e) {
      setError(errorText(e));
    }
  }
  return (
    <Group
      title="Импорт и экспорт"
      footer="Импорт сначала показывает план изменений. Запись — только для того же плана."
    >
      {element}
      {c.can("content.export") && (
        <Row
          icon="box"
          tone="blue"
          title="Экспортировать курс (JSON)"
          onClick={() =>
            void download("/control/content-export", "interviewed-course.json")
          }
        />
      )}
      {c.can("content.import") && (
        <label className="c-row">
          <span className="c-text">
            <strong>Импортировать пакет</strong>
            <small>Файл, полученный экспортом</small>
          </span>
          <input
            type="file"
            accept="application/json,.json"
            className="c-file"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              try {
                const doc = JSON.parse(await f.text()) as Doc;
                setBundle(doc);
                setMessage(null);
                await dry(doc);
              } catch {
                setError("Файл не является JSON курса");
              }
            }}
          />
        </label>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {message && <Notice tone="ok">{message}</Notice>}
      {plan && bundle && (
        <>
          <Row
            title="План"
            detail={
              Object.entries(plan.counts)
                .map(([k, v]) => `${k}: ${v}`)
                .join(" · ") || "Изменений нет"
            }
          />
          <Row
            title="Применить импорт"
            onClick={async () => {
              if (
                !(await confirm("Применить импорт?", {
                  body: `Изменений: ${plan.changes.length}. Опубликованные материалы обновятся сразу.`,
                  confirm: "Применить",
                  danger: true,
                }))
              )
                return;
              try {
                await write("/control/content/import", "POST", {
                  bundle,
                  apply: true,
                  receipt: plan.receipt,
                });
                haptic("success");
                setMessage("Импорт применён");
                setPlan(null);
                await qc.invalidateQueries({
                  predicate: ({ queryKey }) =>
                    String(queryKey[0]).startsWith("/control/content"),
                });
              } catch (e) {
                setError(errorText(e));
              }
            }}
          />
        </>
      )}
    </Group>
  );
}

function Editor() {
  const { kind = "quiz", key = "" } = useParams() as {
    kind: Kind;
    key: string;
  };
  const isNew = key === "new";
  const path = `/control/content/${kind}/${encodeURIComponent(key)}`;
  const c = useControl();
  const nav = useNavigate();
  const qc = useQueryClient();
  const card = useData<Card>(path, !isNew);
  const { confirm, element } = useConfirm();
  const base = useMemo<Doc>(
    () => (isNew ? structuredClone(TEMPLATES[kind]) : (card.data?.doc ?? {})),
    [isNew, kind, card.data?.doc],
  );
  const [doc, setDoc] = useState<Doc>(base);
  const [mode, setMode] = useState<"form" | "json" | "preview">("form");
  const [json, setJson] = useState("");
  const [check, setCheck] = useState<{
    ok: boolean;
    error: string | null;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setDoc(base), [base]);
  const dirty = JSON.stringify(doc) !== JSON.stringify(base);
  useEffect(() => {
    setDirty(dirty ? "Изменения в материале не сохранены. Уйти?" : null);
    return () => setDirty(null);
  }, [dirty]);
  useEffect(() => {
    const t = setTimeout(async () => {
      try {
        setCheck(
          await request(`/control/content/${kind}/check`, undefined, "POST", {
            doc,
          }),
        );
      } catch {
        setCheck(null);
      }
    }, 600);
    return () => clearTimeout(t);
  }, [doc, kind]);
  if (!isNew && card.isPending) return <Skeleton rows={8} />;
  if (!isNew && card.isError)
    return <Notice tone="error">{errorText(card.error)}</Notice>;
  const live = card.data?.live ?? null;
  const canWrite = c.can(isNew || !live ? CREATE[kind] : EDIT[kind]);
  async function act(action: "draft" | "publish" | "archive" | "unpublish") {
    if (action !== "draft") {
      const titles = {
        publish: [
          "Опубликовать?",
          "Учащиеся увидят изменения сразу. Начатые попытки останутся на прежней версии.",
        ],
        archive: [
          "Архивировать?",
          "Материал скроется у учащихся. История результатов сохранится.",
        ],
        unpublish: [
          "Снять с публикации?",
          "Материал скроется у учащихся до следующей публикации.",
        ],
      } as const;
      const [t, body] = titles[action];
      if (
        !(await confirm(t, {
          body,
          danger: action !== "publish",
          confirm: "Подтвердить",
        }))
      )
        return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await write<{ key: string; revision: string }>(path, "POST", {
        doc,
        action,
        revision: card.data?.revision ?? "",
      });
      haptic("success");
      setSaved(
        {
          draft: "Черновик сохранён",
          publish: "Опубликовано",
          archive: "В архиве",
          unpublish: "Снято с публикации",
        }[action],
      );
      setDirty(null);
      await qc.invalidateQueries({
        predicate: ({ queryKey }) =>
          String(queryKey[0]).startsWith("/control/content"),
      });
      if (isNew)
        nav(`/control/content/${kind}/${encodeURIComponent(r.key)}`, {
          replace: true,
        });
    } catch (e) {
      haptic("error");
      setError(errorText(e) + " Изменения остались в редакторе.");
    } finally {
      setBusy(false);
    }
  }
  const set = (k: string, v: unknown) => setDoc({ ...doc, [k]: v });
  const title = String(doc.title ?? doc.prompt ?? key);
  return (
    <>
      {element}
      <Head
        title={isNew ? "Новый материал" : title.slice(0, 80)}
        sub={
          <>
            <span className="c-mono">{isNew ? kind : `${kind} · ${key}`}</span>{" "}
            {card.data && (
              <Pill tone={STATES[card.data.state]?.[1]}>
                {STATES[card.data.state]?.[0] ?? card.data.state}
              </Pill>
            )}{" "}
            {card.data?.has_draft && <Pill tone="orange">Есть черновик</Pill>}
          </>
        }
      />
      {card.data?.stats && (
        <Notice>
          Ответов: {card.data.stats.answered}
          {card.data.stats.answered > 0 &&
            ` · верно ${Math.round((100 * card.data.stats.correct) / card.data.stats.answered)}%`}
          {" · "}версий в попытках: {card.data.stats.versions}.{" "}
          {c.can("analytics.questions") && (
            <Link to="/control/analytics">Аналитика</Link>
          )}
        </Notice>
      )}
      <Seg
        label="Режим"
        value={mode}
        onChange={(m) => {
          if (m === "json") setJson(JSON.stringify(doc, null, 2));
          setMode(m);
        }}
        options={[
          ["form", "Форма"],
          ["json", "JSON"],
          ["preview", "Предпросмотр"],
        ]}
      />
      {mode === "form" &&
        (kind === "quiz" ? (
          <QuizForm
            doc={doc}
            set={set}
            source={card.data?.source ?? null}
            isNew={isNew}
          />
        ) : kind === "lesson" ? (
          <LessonForm doc={doc} setDoc={setDoc} isNew={isNew} />
        ) : (
          <Group title="Карточка">
            {Object.entries(doc).map(([k, v]) =>
              typeof v === "string" || typeof v === "number" ? (
                <Field
                  key={k}
                  label={k}
                  value={String(v)}
                  disabled={k === "id" && !isNew}
                  onChange={(x) =>
                    set(k, typeof v === "number" ? Number(x) || 0 : x)
                  }
                />
              ) : null,
            )}
          </Group>
        ))}
      {mode === "json" && (
        <Group
          title="Документ"
          footer="Полный документ, включая таблицы и служебные поля."
        >
          <label className="c-field">
            <span className="sr-only">JSON</span>
            <textarea
              className="code c-json"
              spellCheck={false}
              value={json}
              onChange={(e) => {
                setJson(e.target.value);
                try {
                  setDoc(JSON.parse(e.target.value) as Doc);
                  setError(null);
                } catch {
                  setError("JSON с ошибкой — изменения не применены");
                }
              }}
            />
          </label>
        </Group>
      )}
      {mode === "preview" && <Preview kind={kind} doc={doc} />}
      {check && (
        <Notice tone={check.ok ? "ok" : "error"}>
          {check.ok
            ? "Проверка пройдена: структура и синтаксис кода в порядке."
            : check.error}
        </Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {(canWrite || (!isNew && c.can("content.archive"))) && (
        <div className="c-bar">
          <span data-dirty={dirty}>
            {dirty ? "Не сохранено" : (saved ?? "Без изменений")}
          </span>
          {dirty && (
            <button
              type="button"
              className="c-btn"
              onClick={() => setDoc(base)}
            >
              Сбросить
            </button>
          )}
          {canWrite && (
            <button
              type="button"
              className="c-btn"
              disabled={busy || !dirty}
              onClick={() => act("draft")}
            >
              Черновик
            </button>
          )}
          {canWrite && c.can("content.publish") && (
            <button
              type="button"
              className="c-btn primary"
              disabled={busy || check?.ok === false}
              onClick={() => act("publish")}
            >
              Опубликовать
            </button>
          )}
        </div>
      )}
      {!isNew && live && c.can("content.archive") && (
        <Group>
          <Row title="Снять с публикации" onClick={() => act("unpublish")} />
          <button
            type="button"
            className="c-row c-danger"
            onClick={() => act("archive")}
          >
            Архивировать
          </button>
        </Group>
      )}
      {!isNew && c.can("content.history.read") && <History path={path} />}
    </>
  );
}

function Field({
  label,
  value,
  onChange,
  rows,
  code,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  rows?: number;
  code?: boolean;
  disabled?: boolean;
}) {
  return (
    <label className="c-field">
      <span>{label}</span>
      {rows ? (
        <textarea
          className={code ? "code" : undefined}
          rows={rows}
          spellCheck={!code}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      ) : (
        <input
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </label>
  );
}

type Option = { id: string; text: string; explanation: string };
function QuizForm({
  doc,
  set,
  source,
  isNew,
}: {
  doc: Doc;
  set: (k: string, v: unknown) => void;
  source: Card["source"];
  isNew: boolean;
}) {
  const options = (doc.options as Option[]) ?? [];
  const code = doc.code as { language: string; code: string } | null;
  const setOption = (i: number, patch: Partial<Option>) =>
    set(
      "options",
      options.map((o, j) => (j === i ? { ...o, ...patch } : o)),
    );
  return (
    <>
      {source && (
        <Group
          title={`Исходный вопрос №${source.id}`}
          footer="Привязка к банку из 800 вопросов неизменна. Если формулировка отличается от исходной, укажите причину адаптации."
        >
          <p className="c-pre">{source.question}</p>
        </Group>
      )}
      <Group title="Вопрос">
        <Field
          label="Формулировка"
          rows={3}
          value={String(doc.prompt ?? "")}
          onChange={(v) => set("prompt", v)}
        />
        <Field
          label="Причина адаптации (если текст отличается от исходного)"
          value={String(doc.adaptation_reason ?? "")}
          onChange={(v) => set("adaptation_reason", v || null)}
        />
        <div className="c-row">
          <span className="c-text">
            <strong>Пример кода</strong>
          </span>
          <Switch
            label="Пример кода"
            checked={!!code}
            onChange={(v) =>
              set("code", v ? { language: "python", code: "" } : null)
            }
          />
        </div>
        {code && (
          <>
            <Field
              label="Язык"
              value={code.language}
              onChange={(v) => set("code", { ...code, language: v })}
            />
            <Field
              label="Код"
              rows={8}
              code
              value={code.code}
              onChange={(v) => set("code", { ...code, code: v })}
            />
          </>
        )}
      </Group>
      <Group
        title={`Варианты (${options.length})`}
        action={
          options.length < 5 && (
            <button
              type="button"
              onClick={() =>
                set("options", [
                  ...options,
                  {
                    id:
                      "abcde"
                        .split("")
                        .find((l) => !options.some((o) => o.id === l)) ?? "x",
                    text: "",
                    explanation: "",
                  },
                ])
              }
            >
              Добавить
            </button>
          )
        }
        footer="От 3 до 5 вариантов; верный — ровно один. Пояснения видны после ответа."
      >
        {options.map((o, i) => (
          <div key={o.id} className="c-option">
            <label className="c-row">
              <input
                type="radio"
                name="correct"
                checked={doc.correct_option_id === o.id}
                onChange={() => set("correct_option_id", o.id)}
              />
              <span className="c-text">
                <strong>
                  Вариант {o.id.toUpperCase()}
                  {doc.correct_option_id === o.id && " · верный"}
                </strong>
              </span>
              {options.length > 3 && (
                <button
                  type="button"
                  className="c-mini"
                  onClick={() =>
                    set(
                      "options",
                      options.filter((_, j) => j !== i),
                    )
                  }
                >
                  Удалить
                </button>
              )}
            </label>
            <Field
              label="Текст"
              rows={2}
              value={o.text}
              onChange={(v) => setOption(i, { text: v })}
            />
            <Field
              label="Пояснение"
              rows={2}
              value={o.explanation}
              onChange={(v) => setOption(i, { explanation: v })}
            />
          </div>
        ))}
      </Group>
      <Group
        title="Привязка"
        footer={
          isNew
            ? "Для нового задания укажите урок, концепт и исходный вопрос."
            : "Предмет, урок и исходный вопрос стабильны."
        }
      >
        {(["subject_id", "lesson_id", "concept_id"] as const).map((k) => (
          <Field
            key={k}
            label={k}
            value={String(doc[k] ?? "")}
            disabled={!isNew && k === "subject_id"}
            onChange={(v) => set(k, v)}
          />
        ))}
        <Field
          label="source_question_id"
          value={String(doc.source_question_id ?? "")}
          disabled={!isNew}
          onChange={(v) =>
            set("source_question_id", Number(v.replace(/\D/g, "")) || 0)
          }
        />
        {isNew && (
          <Field
            label="id"
            value={String(doc.id ?? "")}
            onChange={(v) => set("id", v)}
          />
        )}
      </Group>
    </>
  );
}

type Concept = Record<string, unknown> & { id: string; title: string };
const CONCEPT_TEXT = [
  ["title", "Название", 0],
  ["explanation", "Объяснение", 4],
  ["details", "Подробности", 4],
  ["common_mistake", "Типичная ошибка", 3],
] as const;
function LessonForm({
  doc,
  setDoc,
  isNew,
}: {
  doc: Doc;
  setDoc: (d: Doc) => void;
  isNew: boolean;
}) {
  const c = useControl();
  const [open, setOpen] = useState<string | null>(null);
  const concepts = (doc.concepts as Concept[]) ?? [];
  const setConcept = (i: number, patch: Record<string, unknown>) =>
    setDoc({
      ...doc,
      concepts: concepts.map((x, j) => (j === i ? { ...x, ...patch } : x)),
    });
  return (
    <>
      <Group title="Урок">
        {isNew && (
          <Field
            label="id"
            value={String(doc.id ?? "")}
            onChange={(v) => setDoc({ ...doc, id: v })}
          />
        )}
        {isNew && (
          <Field
            label="chapter_id"
            value={String(doc.chapter_id ?? "")}
            onChange={(v) => setDoc({ ...doc, chapter_id: v })}
          />
        )}
        <Field
          label="Название"
          value={String(doc.title ?? "")}
          onChange={(v) => setDoc({ ...doc, title: v })}
        />
        <Field
          label="Обзор"
          rows={3}
          value={String(doc.overview ?? "")}
          onChange={(v) => setDoc({ ...doc, overview: v })}
        />
        <Field
          label="Практика"
          rows={3}
          value={String(doc.practice ?? "")}
          onChange={(v) => setDoc({ ...doc, practice: v })}
        />
      </Group>
      <Group
        title={`Концепты (${concepts.length})`}
        action={
          c.can("content.concepts.create") && (
            <button
              type="button"
              onClick={() => {
                const id = `${doc.id || "lesson"}-c${concepts.length + 1}`;
                setDoc({
                  ...doc,
                  concepts: [
                    ...concepts,
                    {
                      id,
                      title: "",
                      explanation: "",
                      details: "",
                      common_mistake: "",
                      source_question_ids: [],
                      example: {
                        language: "python",
                        code: "",
                        output: "",
                        walkthrough: "",
                      },
                      table: null,
                      interview: {
                        sample_answer: "",
                        follow_up: "",
                        follow_up_answer: "",
                      },
                      references: [],
                    },
                  ],
                });
                setOpen(id);
              }}
            >
              Добавить
            </button>
          )
        }
        footer="Таблицы сравнения редактируются в режиме JSON."
      >
        {concepts.map((x, i) => (
          <div key={x.id}>
            <button
              type="button"
              className="c-row"
              aria-expanded={open === x.id}
              onClick={() => setOpen(open === x.id ? null : x.id)}
            >
              <span className="c-text">
                <strong>
                  {i + 1}. {x.title || "Без названия"}
                </strong>
                <small className="c-mono">{x.id}</small>
              </span>
              {x.archived === true && <Pill>Архив</Pill>}
            </button>
            {open === x.id && (
              <ConceptForm x={x} set={(p) => setConcept(i, p)} />
            )}
          </div>
        ))}
      </Group>
    </>
  );
}

function ConceptForm({
  x,
  set,
}: {
  x: Concept;
  set: (p: Record<string, unknown>) => void;
}) {
  const example = (x.example as Record<string, string>) ?? {};
  const interview = (x.interview as Record<string, string>) ?? {};
  return (
    <div className="c-concept">
      {CONCEPT_TEXT.map(([k, label, rows]) => (
        <Field
          key={k}
          label={label}
          rows={rows || undefined}
          value={String(x[k] ?? "")}
          onChange={(v) => set({ [k]: v })}
        />
      ))}
      <Field
        label="Язык примера"
        value={example.language ?? ""}
        onChange={(v) => set({ example: { ...example, language: v } })}
      />
      <Field
        label="Код примера"
        rows={8}
        code
        value={example.code ?? ""}
        onChange={(v) => set({ example: { ...example, code: v } })}
      />
      <Field
        label="Ожидаемый вывод"
        rows={3}
        code
        value={example.output ?? ""}
        onChange={(v) => set({ example: { ...example, output: v } })}
      />
      <Field
        label="Разбор примера"
        rows={3}
        value={example.walkthrough ?? ""}
        onChange={(v) => set({ example: { ...example, walkthrough: v } })}
      />
      <Field
        label="Ответ на собеседовании"
        rows={4}
        value={interview.sample_answer ?? ""}
        onChange={(v) => set({ interview: { ...interview, sample_answer: v } })}
      />
      <Field
        label="Уточняющий вопрос"
        rows={2}
        value={interview.follow_up ?? ""}
        onChange={(v) => set({ interview: { ...interview, follow_up: v } })}
      />
      <Field
        label="Ответ на уточнение"
        rows={3}
        value={interview.follow_up_answer ?? ""}
        onChange={(v) =>
          set({ interview: { ...interview, follow_up_answer: v } })
        }
      />
      <Field
        label="Документация (по ссылке в строке)"
        rows={3}
        value={((x.references as string[]) ?? []).join("\n")}
        onChange={(v) =>
          set({
            references: v
              .split("\n")
              .map((s) => s.trim())
              .filter(Boolean),
          })
        }
      />
      <Field
        label="Исходные вопросы (номера через запятую)"
        value={((x.source_question_ids as number[]) ?? []).join(", ")}
        onChange={(v) =>
          set({
            source_question_ids: v
              .split(/[^\d]+/)
              .filter(Boolean)
              .map(Number),
          })
        }
      />
      <div className="c-row">
        <span className="c-text">
          <strong>В архиве</strong>
          <small>Скрыть концепт у учащихся</small>
        </span>
        <Switch
          label="Концепт в архиве"
          checked={x.archived === true}
          onChange={(v) => set({ archived: v })}
        />
      </div>
    </div>
  );
}

/** Предпросмотр как текст: HTML не интерпретируется. */
function Preview({ kind, doc }: { kind: Kind; doc: Doc }) {
  if (kind === "quiz") {
    const options = (doc.options as Option[]) ?? [];
    const code = doc.code as { code: string } | null;
    return (
      <Group title="Как увидит учащийся">
        <p className="c-preview-q">{String(doc.prompt ?? "")}</p>
        {code && <pre className="c-pre">{code.code}</pre>}
        {options.map((o) => (
          <Row
            key={o.id}
            title={o.text}
            detail={o.explanation}
            value={
              doc.correct_option_id === o.id ? (
                <Pill tone="green">верный</Pill>
              ) : undefined
            }
          />
        ))}
      </Group>
    );
  }
  if (kind === "lesson")
    return (
      <Group title={String(doc.title ?? "")}>
        <p className="c-preview-q">{String(doc.overview ?? "")}</p>
        {((doc.concepts as Concept[]) ?? []).map((x) => (
          <Row
            key={x.id}
            title={x.title}
            detail={String(x.explanation ?? "")}
          />
        ))}
      </Group>
    );
  return (
    <Group>
      <pre className="c-pre">{JSON.stringify(doc, null, 2)}</pre>
    </Group>
  );
}

function History({ path }: { path: string }) {
  const h = useData<
    { at: string; who: string; action: string; detail: string }[]
  >(path + "/history");
  return (
    <Group title="История изменений">
      {h.isPending ? (
        <Skeleton rows={2} />
      ) : !h.data?.length ? (
        <p className="c-empty">Изменений через редакцию не было</p>
      ) : (
        h.data.map((e, i) => (
          <Row
            key={i}
            title={e.action}
            detail={`${e.who}${e.detail ? " · " + e.detail : ""}`}
            value={when(e.at)}
          />
        ))
      )}
    </Group>
  );
}
