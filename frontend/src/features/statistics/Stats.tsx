import { lazy, Suspense, useState } from "react";
import { Link } from "react-router-dom";
import { params, useData } from "../../api/client";
import type {
  Point,
  Report,
  Recommendations,
  StatisticsOverview,
  Streak,
  HistoryItem,
} from "../../api/contracts";
import {
  Bar,
  date,
  Empty,
  ErrorText,
  Heading,
  Pages,
  pct,
  Ring,
  SubjectRow,
  Wait,
} from "../../components/ui";
import Segment from "../../components/Segment";
const Chart = lazy(() => import("./Chart"));
const periods = [
  ["7d", "7 дней"],
  ["30d", "30 дней"],
  ["90d", "90 дней"],
  ["all", "Всё время"],
] as const;
const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
function History() {
  const [page, set] = useState(0);
  const q = useData<HistoryItem[]>(
    "/statistics/attempts" + params({ limit: 10, offset: page * 10 }),
  );
  return (
    <section>
      <h2>История тестов</h2>
      {q.data ? (
        <>
          <div className="panel rows">
            {q.data.map((a) => {
              const url =
                a.status === "completed"
                  ? "/tests/results/"
                  : a.status === "active"
                    ? "/tests/attempt/"
                    : null;
              const inner = (
                <>
                  <span className="rowtext">
                    <strong>
                      {a.attempt_type === "mistake_review"
                        ? "Повторение ошибок"
                        : a.subject_label}
                    </strong>
                    <small>
                      {date(a.started_at)} ·{" "}
                      {a.mode === "exam" ? "Экзамен" : "Тренировка"} · {a.total}{" "}
                      вопр.
                    </small>
                  </span>
                  <b>
                    {a.status === "completed"
                      ? pct(a.final_score)
                      : a.status === "active"
                        ? "В процессе"
                        : "Прекращён"}
                  </b>
                </>
              );
              return url ? (
                <Link className="row" key={a.id} to={url + a.id}>
                  {inner}
                </Link>
              ) : (
                <div className="row" key={a.id}>
                  {inner}
                </div>
              );
            })}
          </div>
          {!q.data.length && <Empty>Здесь появятся ваши попытки.</Empty>}
          {(page > 0 || q.data.length === 10) && (
            <Pages page={page} set={set} length={q.data.length} />
          )}
        </>
      ) : (
        <Wait query={q} />
      )}
    </section>
  );
}
export default function Stats() {
  const [period, set] = useState<(typeof periods)[number][0]>("7d");
  const q = useData<StatisticsOverview>("/statistics/overview");
  const streak = useData<Streak>("/statistics/streaks" + params({ tz }));
  const reports = useData<Report[]>("/statistics/subjects");
  const topics = useData<Recommendations>("/statistics/topics");
  const timeline = useData<Point[]>(
    "/statistics/trends" +
      params({ period, tz, bucket: period === "all" ? "month" : "day" }),
  );
  if (!q.data) return <Wait query={q} />;
  const d = q.data;
  const rings = [
    ["Изучено теории", d.theory.reading_percent, "var(--link)"],
    ["Покрытие банка", d.coverage_percent, "var(--violet)"],
    ["Точность", d.accuracy_percent, "var(--positive)"],
  ] as const;
  return (
    <>
      <Heading title="Статистика" />
      <div className="statsgrid">
        <div>
          <section className="panel inset">
            <h2>Показатели обучения</h2>
            <div className="triple">
              <div className="rings">
                {rings.map(([l, v, c], i) => (
                  <Ring value={v} key={l} color={c} size={104 - i * 25} />
                ))}
              </div>
              <dl>
                {rings.map(([l, v, c]) => (
                  <div key={l}>
                    <dt>
                      <i style={{ background: c }} />
                      {l}
                    </dt>
                    <dd>{pct(v)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </section>
          <section className="panel inset">
            <h2>Динамика точности</h2>
            <Segment
              value={period}
              options={periods}
              change={set}
              label="Период графика"
            />
            {timeline.data ? (
              <>
                <Suspense fallback={<p>Загрузка графика…</p>}>
                  <Chart key={period} points={timeline.data} />
                </Suspense>
                <h3>
                  {period === "all"
                    ? "Активность по месяцам"
                    : "Календарь активности"}
                </h3>
                <div className="cells">
                  {timeline.data.map((p) => (
                    <span
                      key={p.start}
                      data-level={
                        p.answered + p.lesson_completions > 5
                          ? 2
                          : p.answered + p.lesson_completions > 0
                            ? 1
                            : 0
                      }
                      title={
                        p.from_date +
                        " · ответов " +
                        p.answered +
                        ", уроков " +
                        p.lesson_completions
                      }
                    />
                  ))}
                </div>
                <small>Ответы и завершённые уроки</small>
              </>
            ) : (
              <Wait query={timeline} />
            )}
          </section>
          <section className="panel inset">
            <h2>Серия занятий</h2>
            {streak.data ? (
              <div className="result-grid">
                <div>
                  <small>Текущая</small>
                  <strong>{streak.data.current} дн.</strong>
                </div>
                <div>
                  <small>Рекорд</small>
                  <strong>{streak.data.longest} дн.</strong>
                </div>
                <div>
                  <small>Активных дней</small>
                  <strong>{streak.data.active_days}</strong>
                </div>
              </div>
            ) : (
              <Wait query={streak} />
            )}
          </section>
        </div>
        <div>
          <section>
            <h2>По предметам</h2>
            <div className="panel rows">
              {reports.data
                ?.filter((r) => r.graded_answers || r.theory.completed_lessons)
                .map(
                  (r) =>
                    "id" in r.theory && (
                      <SubjectRow
                        key={r.theory.id}
                        id={r.theory.id}
                        title={r.theory.title}
                        sub={
                          <>
                            Точность {pct(r.accuracy_percent)} ·{" "}
                            {r.graded_answers} ответов
                            <Bar value={r.accuracy_percent} />
                          </>
                        }
                      />
                    ),
                )}
            </div>
            {reports.data?.every(
              (r) => !r.graded_answers && !r.theory.completed_lessons,
            ) && <Empty>Появятся после первого занятия.</Empty>}
            <ErrorText error={reports.error} />
          </section>
          <section>
            <h2>Сильные и слабые темы</h2>
            {topics.data ? (
              <div className="panel inset">
                {(["strong", "weak"] as const).map((k) => (
                  <div key={k}>
                    <h3>
                      {k === "strong" ? "Сильные темы" : "Стоит повторить"}
                    </h3>
                    {topics.data[k].length ? (
                      topics.data[k].slice(0, 3).map((t) => (
                        <p key={t.scope + t.title}>
                          {t.title} · {pct(t.accuracy_percent)}
                        </p>
                      ))
                    ) : (
                      <p>Пока недостаточно данных</p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <Wait query={topics} />
            )}
          </section>
          <History />
        </div>
      </div>
    </>
  );
}
