import * as motion from "motion/react-m";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { api, cache, useAction, useData } from "../../api/client";
import type {
  ChapterDetail,
  Profile,
  LessonResponse,
  LessonState,
  ReadingUpdate,
  TheoryConceptResponse,
} from "../../api/contracts";
import { Bar, ErrorText, Fold, Heading, Wait } from "../../components/ui";
import Report from "../../components/Report";
import { Icon } from "../../components/Icon";
import { haptic } from "../../platform/telegram";
const Code = lazy(() => import("../../components/CodeBlock"));
function str(v: unknown) {
  return typeof v === "string" ? v : "";
}
function cells(v: unknown) {
  return Array.isArray(v) ? v.map(String) : [];
}
function Concept({ c }: { c: TheoryConceptResponse }) {
  const ex = c.example;
  return (
    <section className="concept">
      <h2>{c.title}</h2>
      <p>{c.explanation}</p>
      {str(ex.code) && (
        <Suspense fallback={<pre>{str(ex.code)}</pre>}>
          <Code
            code={str(ex.code)}
            language={str(ex.language)}
            output={str(ex.output)}
          />
        </Suspense>
      )}
      {str(ex.walkthrough) && <p>{str(ex.walkthrough)}</p>}
      {str(ex.diagram) && (
        <figure className="lesson-figure">
          <figcaption>Схема</figcaption>
          <pre>{str(ex.diagram)}</pre>
        </figure>
      )}
      {/^https:\/\//i.test(str(ex.illustration)) && (
        <figure className="lesson-figure">
          <img
            src={str(ex.illustration)}
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            alt={"Иллюстрация к разделу «" + c.title + "»"}
          />
        </figure>
      )}
      {c.table && (
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                {cells(c.table.columns).map((s, i) => (
                  <th key={i}>{s}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Array.isArray(c.table.rows) &&
                c.table.rows.map((r, i) => (
                  <tr key={i}>
                    {cells(r).map((s, j) => (
                      <td key={j}>{s}</td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
      {c.common_mistake && (
        <aside className="callout">
          <strong>
            <Icon name="warn" size={17} /> Частая ошибка
          </strong>
          <p>{c.common_mistake}</p>
        </aside>
      )}
      {c.details && (
        <Fold title="Технические детали">
          <p>{c.details}</p>
        </Fold>
      )}
      {str(c.interview.sample_answer) && (
        <Fold title="Ответ на собеседовании">
          <p>{str(c.interview.sample_answer)}</p>
        </Fold>
      )}
      {str(c.interview.follow_up) && (
        <Fold title="Дополнительный вопрос">
          <strong>{str(c.interview.follow_up)}</strong>
          <p>{str(c.interview.follow_up_answer)}</p>
        </Fold>
      )}
      {c.references.length > 0 && (
        <Fold title="Источники">
          {c.references
            .filter((s) => /^https?:\/\//.test(s))
            .map((s) => (
              <p key={s}>
                <a href={s} target="_blank" rel="noreferrer">
                  {s}
                </a>
              </p>
            ))}
        </Fold>
      )}
    </section>
  );
}
function Book({
  lesson,
  initial,
  concept,
}: {
  lesson: LessonResponse;
  initial: LessonState;
  concept: string;
}) {
  const key = "/progress/lessons/" + lesson.id;
  const [idx, set] = useState(() =>
    Math.max(
      0,
      lesson.concepts.findIndex(
        (c) => c.id === (concept || initial.concept_id),
      ),
    ),
  );
  const uid = useData<Profile>("/users/me").data?.id;
  const state = useData<LessonState>(key).data ?? initial;
  const chapter = useData<ChapterDetail>(
    "/progress/chapters/" + state.chapter_id,
  );
  const part = lesson.concepts[idx];
  const stored = uid ? "read:" + uid + ":" + lesson.id + ":" + part?.id : null;
  const update = useAction(
    (v: ReadingUpdate) => api.lesson(lesson.id, v),
    (v) => cache.setQueryData([key], v),
  );
  const opened = useRef(false);
  useEffect(() => {
    if (!opened.current && part) {
      opened.current = true;
      update.mutate({ revision: state.revision ?? 0, concept_id: part.id });
    }
  }, [part, state.revision, update]);
  useEffect(() => {
    if (!stored) return;
    let t: ReturnType<typeof setTimeout>;
    let ready = false;
    try {
      window.scrollTo(0, Number(sessionStorage.getItem(stored)) || 0);
    } catch {
      /* Частный режим. */
    }
    const frame = requestAnimationFrame(() => {
      ready = true;
    });
    function save() {
      if (ready)
        try {
          sessionStorage.setItem(stored!, String(scrollY));
        } catch {
          /* Недоступное хранилище. */
        }
    }
    function scroll() {
      clearTimeout(t);
      t = setTimeout(save, 100);
    }
    window.addEventListener("scroll", scroll, { passive: true });
    return () => {
      clearTimeout(t);
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", scroll);
    };
  }, [stored]);
  const list = chapter.data?.lessons ?? [];
  const n = list.findIndex((l) => l.lesson_id === lesson.id);
  const next = list[n + 1];
  const prev = list[n - 1];
  function go(i: number) {
    update.mutate(
      { revision: state.revision ?? 0, concept_id: lesson.concepts[i].id },
      {
        onSuccess: () => {
          set(i);
          window.scrollTo(0, 0);
        },
      },
    );
  }
  return (
    <article className="reader narrow">
      <div className="reader-meter">
        <Bar value={((idx + 1) / Math.max(1, lesson.concepts.length)) * 100} />
      </div>
      <div className="crumb">{chapter.data?.title}</div>
      <Heading title={lesson.title} sub={lesson.overview} />
      {part && (
        <>
          <label className="section-picker">
            Раздел урока
            <select
              value={idx}
              disabled={update.isPending}
              onChange={(e) => go(Number(e.target.value))}
            >
              {lesson.concepts.map((c, i) => (
                <option key={c.id} value={i}>
                  {i + 1}. {c.title}
                </option>
              ))}
            </select>
          </label>
          <Concept c={part} />
          <div className="paging">
            <button
              disabled={!idx || update.isPending}
              className="outline"
              onClick={() => go(idx - 1)}
            >
              Назад
            </button>
            <span>
              {idx + 1} / {lesson.concepts.length}
            </span>
            <button
              disabled={idx === lesson.concepts.length - 1 || update.isPending}
              className="outline"
              onClick={() => go(idx + 1)}
            >
              Далее
            </button>
          </div>
          <Report lessonId={lesson.id} />
        </>
      )}
      {lesson.practice && (
        <Fold title="Практическое задание">
          <p>{lesson.practice}</p>
        </Fold>
      )}
      <ErrorText error={update.error} />
      <button
        className="primary wide"
        disabled={update.isPending}
        onClick={() =>
          update.mutate(
            {
              revision: state.revision ?? 0,
              completed: state.status !== "completed",
            },
            { onSuccess: () => haptic("success") },
          )
        }
      >
        {state.status === "completed" ? (
          <motion.svg
            initial={{ scale: 0.84 }}
            animate={{ scale: 1 }}
            width="18"
            height="18"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <motion.path
              d="m4 12 5 5L20 6"
              stroke="currentColor"
              strokeWidth="2.5"
              fill="none"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 1 }}
            />
          </motion.svg>
        ) : (
          <Icon name="check" size={18} />
        )}
        {state.status === "completed"
          ? "Изучено · снять отметку"
          : "Отметить как изученный"}
      </button>
      <div className="split">
        {prev && (
          <Link className="outline" to={"/theory/lesson/" + prev.lesson_id}>
            Предыдущий урок
          </Link>
        )}
        {next && (
          <Link className="outline" to={"/theory/lesson/" + next.lesson_id}>
            Следующий урок
          </Link>
        )}
      </div>
    </article>
  );
}
export default function Reader() {
  const id = encodeURIComponent(useParams().id!);
  const lesson = useData<LessonResponse>("/catalog/lessons/" + id);
  const progress = useData<LessonState>("/progress/lessons/" + id);
  const c = useLocation().hash.slice(1);
  if (!lesson.data) return <Wait query={lesson} />;
  if (!progress.data) return <Wait query={progress} />;
  return (
    <Book
      key={id + c}
      lesson={lesson.data}
      initial={progress.data}
      concept={c}
    />
  );
}
