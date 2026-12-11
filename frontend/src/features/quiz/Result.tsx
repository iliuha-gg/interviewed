import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { attemptPath, api, useData, useAction } from "../../api/client";
import type { Question, Results } from "../../api/contracts";
import {
  Counter,
  duration,
  ErrorText,
  Heading,
  Pages,
  pct,
  Ring,
  Wait,
} from "../../components/ui";
import { Explanation, Options, Snippet } from "./Attempt";
import { useRequestKey } from "../../api/useRequestKey";
export function Result() {
  const id = useParams().id!;
  const r = useData<Results>(attemptPath(id) + "/results");
  const nav = useNavigate();
  const key = useRequestKey();
  const start = useAction(
    (review: boolean) =>
      review
        ? api.review({
            from_attempt: id,
            bank: r.data!.attempt.bank,
            request_key: key(["wrong", id]),
          })
        : api.retake(id, { request_key: key(["again", id]) }),
    (a) => nav("/tests/attempt/" + a.id),
  );
  if (!r.data) return <Wait query={r} />;
  const d = r.data;
  return (
    <section className="narrow">
      <Heading title="Результаты теста" />
      <div
        className={
          "panel inset result " +
          (d.final_score_percent >= 90 ? "achievement" : "")
        }
      >
        <div className="dial">
          <Ring enter value={d.final_score_percent} size={134} />
          <b>
            <Counter enter value={d.final_score_percent} />%
          </b>
        </div>
        <h2>Итоговый балл</h2>
        <div className="result-grid">
          {[
            ["Верно", d.correct],
            ["С ошибкой", d.incorrect],
            ["Пропущено", d.attempt.unanswered],
            ["Точность", pct(d.accuracy_percent)],
            ["Время", duration(d.attempt.elapsed_seconds)],
          ].map(([l, v]) => (
            <div key={l}>
              <small>{l}</small>
              <strong>{v}</strong>
            </div>
          ))}
        </div>
      </div>
      <Link className="primary wide" to={"/tests/review/" + id}>
        Посмотреть ответы
      </Link>
      {d.incorrect > 0 && (
        <button
          className="outline wide"
          disabled={start.isPending}
          onClick={() => start.mutate(true)}
        >
          Повторить ошибки
        </button>
      )}
      <button
        className="outline wide"
        disabled={start.isPending}
        onClick={() => start.mutate(false)}
      >
        Пройти ещё раз
      </button>
      <ErrorText error={start.error} />
    </section>
  );
}
export function Review() {
  const id = useParams().id!;
  const [page, set] = useState(0);
  const q = useData<Question[]>(
    attemptPath(id) + "/review?limit=1&offset=" + page,
  );
  const r = useData<Results>(attemptPath(id) + "/results");
  if (!q.data) return <Wait query={q} />;
  const question = q.data[0];
  return (
    <section className="narrow quiz">
      <Heading
        title="Разбор теста"
        sub={"Вопрос " + (page + 1) + " из " + (r.data?.attempt.total ?? "…")}
      />
      {question && (
        <>
          <h2>{question.prompt}</h2>
          <Snippet q={question} />
          <Options
            q={question}
            feedback={question.feedback ?? null}
            choice={question.selected_option_id ?? null}
            locked
          />
          {question.feedback && (
            <Explanation q={question} fb={question.feedback} />
          )}
        </>
      )}
      <Pages
        page={page}
        set={set}
        length={page + 1 === (r.data?.attempt.total ?? 0) ? 0 : q.data.length}
        limit={1}
      />
    </section>
  );
}
