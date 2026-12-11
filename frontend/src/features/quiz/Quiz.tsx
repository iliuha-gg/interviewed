import {
  Route,
  Routes,
  Link,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { useState } from "react";
import type {
  Availability,
  Dashboard,
  Report,
  Start,
  State,
} from "../../api/contracts";
import { api, useAction, useData } from "../../api/client";
import {
  Empty,
  ErrorText,
  Heading,
  Pages,
  pct,
  Row,
  SubjectRow,
  Wait,
} from "../../components/ui";
import { Icon } from "../../components/Icon";
import { useRequestKey } from "../../api/useRequestKey";
import Attempt from "./Attempt";
import { Result, Review } from "./Result";
function Catalog() {
  const [page, set] = useState(0);
  const pools = useData<Availability[]>("/quiz/configurations");
  const dash = useData<Dashboard>("/dashboard");
  const active = useData<State[]>(
    "/quiz/attempts?limit=10&offset=" + page * 10,
  );
  const reports = useData<Report[]>("/statistics/subjects");
  if (!pools.data) return <Wait query={pools} />;
  if (!dash.data) return <Wait query={dash} />;
  const d = dash.data;
  const pool = (bank: string) =>
    pools.data.find((p) => p.bank === bank && p.subject_id === null)
      ?.available ?? 0;
  return (
    <>
      <Heading title="Тесты" sub="Тренировки и экзамены" />
      <div className="testgrid">
        <section>
          {active.data?.length || page > 0 ? (
            <>
              <h2>Незавершённые</h2>
              <div className="panel rows">
                {active.data?.map((a) => (
                  <Row
                    key={a.id}
                    icon="play"
                    to={"/tests/attempt/" + a.id}
                    title={
                      a.is_review
                        ? "Повторение ошибок"
                        : a.mode === "exam"
                          ? "Продолжить экзамен"
                          : "Продолжить тренировку"
                    }
                    sub={"Отвечено " + a.answered + " из " + a.total}
                  />
                ))}
              </div>
              {(page > 0 || active.data?.length === 10) && (
                <Pages
                  page={page}
                  set={set}
                  length={active.data?.length ?? 0}
                />
              )}
            </>
          ) : null}
          <ErrorText error={active.error} />
          <h2>По всему курсу</h2>
          <Link className="exam-hero" to="/tests/config?mode=exam">
            <Icon name="layers" size={32} />
            <strong>Общий экзамен</strong>
            <span>
              {pool("main")} вопросов <Icon name="arrow" size={18} />
            </span>
          </Link>
          <div className="panel rows">
            <Row
              to="/mistakes"
              icon="repeat"
              color="rose"
              title="Работа над ошибками"
              sub={d.mistakes.active + " активных вопросов"}
            />
            <Row
              to="/tests/config?bank=extra"
              icon="bolt"
              color="amber"
              title="Дополнительная практика"
              sub={pool("extra") + " вопросов"}
            />
          </div>
        </section>
        <section>
          <h2>По предметам</h2>
          <div className="panel rows">
            {d.subjects.map((s) => {
              const pool = pools.data.find(
                (x) => x.subject_id === s.id && x.bank === "main",
              );
              const report = reports.data?.find(
                (r) => "id" in r.theory && r.theory.id === s.id,
              );
              const scores = report?.comparable_scores;
              return (
                <SubjectRow
                  key={s.id}
                  id={s.id}
                  to={
                    pool?.available
                      ? "/tests/config?subject=" + s.id
                      : undefined
                  }
                  title={s.title}
                  sub={
                    pool?.available ? (
                      <>
                        {pool.available} вопросов · покрытие{" "}
                        {pct(report?.coverage_percent)}
                        {scores && (
                          <small>
                            Последний {pct(scores.latest)} · лучший{" "}
                            {pct(scores.best)}
                          </small>
                        )}
                      </>
                    ) : (
                      "Задания готовятся"
                    )
                  }
                />
              );
            })}
          </div>
        </section>
      </div>
    </>
  );
}
function Config() {
  const [p] = useSearchParams();
  const nav = useNavigate();
  const bank = p.get("bank") === "extra" ? "extra" : "main";
  const [subject, setSubject] = useState(p.get("subject") ?? "");
  const [mode, setMode] = useState<Start["mode"]>(
    p.get("mode") === "exam" ? "exam" : "practice",
  );
  const [count, setCount] = useState("");
  const q = useData<Availability[]>("/quiz/configurations");
  const d = useData<Dashboard>("/dashboard");
  const key = useRequestKey();
  const start = useAction(api.start, (s) =>
    nav("/tests/attempt/" + s.id, { replace: true }),
  );
  if (!q.data) return <Wait query={q} />;
  const pool = q.data.find(
    (v) => v.subject_id === (subject || null) && v.bank === bank,
  );
  const max = pool?.available ?? 0;
  const invalid =
    !max ||
    (count !== "" &&
      (!Number.isSafeInteger(+count) || +count < 1 || +count > max));
  function submit() {
    const config = {
      subject_id: subject || null,
      bank,
      mode,
      count: count === "" ? null : Number(count),
    } as const;
    start.mutate({ ...config, request_key: key(config) });
  }
  return (
    <div className="narrow">
      <Heading
        title={bank === "extra" ? "Дополнительная практика" : "Настроить тест"}
      />
      <form
        className="settings panel inset"
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid) submit();
        }}
      >
        <label className="field">
          Предмет
          <select
            value={subject}
            onChange={(e) => {
              setSubject(e.target.value);
              setCount("");
            }}
          >
            <option value="">Весь курс</option>
            {d.data?.subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>Количество вопросов</legend>
          <div className="chips">
            {[...(pool?.presets ?? []).filter((n) => n < max), null].map(
              (n) => (
                <button
                  type="button"
                  key={n ?? "all"}
                  aria-pressed={n === null ? count === "" : count === String(n)}
                  onClick={() => setCount(n === null ? "" : String(n))}
                >
                  {n ?? "Все · " + max}
                </button>
              ),
            )}
          </div>
          <label className="field">
            Своё количество
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={max}
              value={count}
              placeholder={"От 1 до " + max}
              onChange={(e) => setCount(e.target.value)}
            />
          </label>
        </fieldset>
        <fieldset>
          <legend>Режим</legend>
          {(["practice", "exam"] as const).map((m) => (
            <button
              type="button"
              key={m}
              className={"mode " + (mode === m ? "selected" : "")}
              aria-pressed={mode === m}
              onClick={() => setMode(m)}
            >
              <span className="radio" />
              <span>
                <b>{m === "practice" ? "Тренировка" : "Экзамен"}</b>
                <small>
                  {m === "practice"
                    ? "Объяснение после каждого ответа."
                    : "Результат после завершения теста."}
                </small>
              </span>
            </button>
          ))}
        </fieldset>
        {!max && <Empty>В этом разделе пока нет заданий.</Empty>}
        <button className="primary wide" disabled={invalid || start.isPending}>
          Начать тест
        </button>
        <ErrorText error={start.error} />
      </form>
    </div>
  );
}
export default function Quiz() {
  return (
    <Routes>
      <Route index element={<Catalog />} />
      <Route path="config" element={<Config />} />
      <Route path="attempt/:id" element={<Attempt />} />
      <Route path="results/:id" element={<Result />} />
      <Route path="review/:id" element={<Review />} />
      <Route path="*" element={<Empty>Тест не найден.</Empty>} />
    </Routes>
  );
}
