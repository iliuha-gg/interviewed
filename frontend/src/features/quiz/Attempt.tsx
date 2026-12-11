import * as motion from "motion/react-m";
import { lazy, Suspense, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";

import { api, attemptPath, cache, useAction, useData } from "../../api/client";
import type { Feedback, Question, State } from "../../api/contracts";
import { Bar, Empty, ErrorText, Sheet, Wait } from "../../components/ui";
import Report from "../../components/Report";
import { Icon } from "../../components/Icon";
import { haptic } from "../../platform/telegram";
const Code = lazy(() => import("../../components/CodeBlock"));
export function visibleFeedback(
  state: Pick<State, "mode" | "status">,
  q: Question,
): Feedback | null {
  return state.status === "completed" || state.mode === "practice"
    ? (q.feedback ?? null)
    : null;
}
export function Options({
  q,
  feedback,
  choice,
  choose,
  locked,
}: {
  q: Question;
  feedback: Feedback | null;
  choice: string | null;
  choose?: (id: string) => void;
  locked: boolean;
}) {
  return (
    <div className="options" aria-label="Варианты ответа">
      {q.options.map((o, i) => {
        const right = feedback?.correct_option_id === o.id;
        const wrong = !!feedback && !right && choice === o.id;
        return (
          <motion.button
            type="button"
            key={o.id}
            className={
              "option " +
              (right
                ? "correct"
                : wrong
                  ? "incorrect"
                  : choice === o.id
                    ? "selected"
                    : "")
            }
            aria-pressed={choice === o.id}
            disabled={locked}
            onClick={() => choose?.(o.id)}
            whileTap={locked ? undefined : { scale: 0.985 }}
            animate={{ x: wrong ? [0, -3, 3, 0] : 0 }}
            transition={{ duration: 0.19 }}
          >
            <span className="letter">
              {right ? (
                <svg width="18" height="18" viewBox="0 0 24 24">
                  <motion.path
                    d="m3 12 6 6L21 5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="3"
                    initial={{ pathLength: 0 }}
                    animate={{ pathLength: 1 }}
                  />
                </svg>
              ) : wrong ? (
                <Icon name="close" size={16} />
              ) : (
                String.fromCharCode(1040 + i)
              )}
            </span>
            <span>
              {o.text}
              {right && <small>Правильный ответ</small>}
              {wrong && <small>Ваш ответ · неверно</small>}
            </span>
          </motion.button>
        );
      })}
    </div>
  );
}
export function Explanation({ q, fb }: { q: Question; fb: Feedback }) {
  const ids = [...new Set([q.selected_option_id, fb.correct_option_id])].filter(
    (s): s is string => !!s,
  );
  return (
    <motion.aside
      className="explanation"
      initial={{ opacity: 0, y: 5 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <h3>Разбор ответа</h3>
      {ids.map((k) => (
        <p key={k}>{fb.explanations[k]}</p>
      ))}
      <Link to={"/theory/lesson/" + fb.lesson_id + "#" + fb.concept_id}>
        Открыть теорию <Icon name="arrow" size={15} />
      </Link>
      <Report questionId={q.question_id} />
    </motion.aside>
  );
}
export function Snippet({ q }: { q: Question }) {
  const s = q.code;
  const code =
    typeof s === "string"
      ? s
      : s && typeof s === "object" && "code" in s && typeof s.code === "string"
        ? s.code
        : null;
  return code ? (
    <Suspense fallback={<pre>{code}</pre>}>
      <Code code={code} />
    </Suspense>
  ) : null;
}
function Play({ s, q }: { s: State; q: Question }) {
  const nav = useNavigate();
  const path = attemptPath(s.id);
  const route = path + "/questions/" + s.position;
  const [choice, set] = useState(q.selected_option_id ?? null);
  const [sheet, open] = useState<"move" | "finish" | null>(null);
  const [position, setPosition] = useState(String(s.position));
  const fb = visibleFeedback(s, q);
  const confirmed = q.selected_option_id != null;
  const revision = s.revision;
  const answer = useAction(
    (id: string) =>
      api.answer(s.id, s.position, {
        revision,
        option_id: id,
        question_id: q.question_id,
      }),
    (v) => {
      cache.setQueryData([path], v.attempt);
      cache.setQueryData([route], v.question);
      const grade = visibleFeedback(v.attempt, v.question);
      haptic(grade ? (grade.is_correct ? "success" : "error") : "selection");
    },
  );
  const move = useAction(
    (n: number) => api.position(s.id, { revision, position: n }),
    (a) => {
      cache.setQueryData([path], a);
      open(null);
      window.scrollTo(0, 0);
    },
  );
  const end = useAction(
    (abandon: boolean) =>
      abandon
        ? api.abandon(s.id, { revision })
        : api.finish(s.id, { revision, early: s.unanswered > 0 }),
    (a) => {
      cache.setQueryData([path], a);
      nav(a.status === "completed" ? "/tests/results/" + a.id : "/tests", {
        replace: true,
      });
    },
  );
  const busy = answer.isPending || move.isPending || end.isPending;
  return (
    <section className="quiz narrow">
      <div className="section-title">
        <span className="crumb">
          {s.is_review
            ? "Повторение ошибок"
            : s.mode === "exam"
              ? "Экзамен"
              : "Тренировка"}
        </span>
        <button className="textbtn" onClick={() => open("finish")}>
          Завершить
        </button>
      </div>
      <div className="question-step">
        <button onClick={() => open("move")}>
          Вопрос {s.position} из {s.total} <Icon name="list" size={16} />
        </button>
      </div>
      <Bar value={s.completion_percent} />
      <motion.div
        initial={{ opacity: 0.7, y: 4 }}
        animate={{ opacity: 1, y: 0 }}
      >
        <h1>{q.prompt}</h1>
        <Snippet q={q} />
        <Options
          q={q}
          feedback={fb}
          choice={q.selected_option_id ?? choice}
          choose={set}
          locked={confirmed || busy}
        />
      </motion.div>
      {fb && <Explanation q={q} fb={fb} />}
      <div className="quiz-actions">
        {confirmed ? (
          <>
            <p className="quietnote">Ответ сохранён</p>
            <button
              className="primary wide"
              disabled={busy}
              onClick={() =>
                s.position < s.total
                  ? move.mutate(s.position + 1)
                  : open("finish")
              }
            >
              {s.position < s.total ? "Следующий вопрос" : "Завершить тест"}
            </button>
          </>
        ) : (
          <button
            className="primary wide"
            disabled={busy || !choice}
            onClick={() => choice && answer.mutate(choice)}
          >
            Подтвердить ответ
          </button>
        )}
        <div className="paging">
          <button
            className="textbtn"
            disabled={busy || s.position === 1}
            onClick={() => move.mutate(s.position - 1)}
          >
            Предыдущий
          </button>
          {!confirmed && (
            <button
              className="textbtn"
              disabled={busy}
              onClick={() =>
                s.position < s.total
                  ? move.mutate(s.position + 1)
                  : open("move")
              }
            >
              Пропустить
            </button>
          )}
        </div>
      </div>
      <ErrorText error={answer.error || move.error || end.error} />
      {sheet === "move" && (
        <Sheet title="Перейти к вопросу" close={() => open(null)}>
          <label className="field">
            Номер от 1 до {s.total}
            <input
              type="number"
              min={1}
              max={s.total}
              value={position}
              onChange={(e) => setPosition(e.target.value)}
            />
          </label>
          <button
            className="primary wide"
            disabled={
              busy ||
              !Number.isInteger(+position) ||
              +position < 1 ||
              +position > s.total
            }
            onClick={() => move.mutate(+position)}
          >
            Перейти
          </button>
        </Sheet>
      )}
      {sheet === "finish" && (
        <Sheet title="Завершить попытку?" close={() => open(null)}>
          <p>
            Отвечено {s.answered} из {s.total}. Пропущено {s.unanswered}.
          </p>
          <button
            className="primary wide"
            disabled={busy}
            onClick={() => end.mutate(false)}
          >
            Сдать тест
          </button>
          <button
            className="outline wide"
            disabled={busy}
            onClick={() => end.mutate(true)}
          >
            Прекратить без результата
          </button>
          <ErrorText error={end.error} />
        </Sheet>
      )}
    </section>
  );
}
export default function Attempt() {
  const id = useParams().id!;
  const path = attemptPath(id);
  const s = useData<State>(path);
  const q = useData<Question>(
    path + "/questions/" + (s.data?.position ?? 1),
    s.data?.status === "active",
  );
  if (!s.data) return <Wait query={s} />;
  if (s.data.status === "completed")
    return <Navigate replace to={"/tests/results/" + id} />;
  if (s.data.status === "abandoned")
    return (
      <Empty>
        Попытка прекращена. <Link to="/tests">К тестам</Link>
      </Empty>
    );
  if (!q.data) return <Wait query={q} />;
  return <Play key={q.data.position} s={s.data} q={q.data} />;
}
