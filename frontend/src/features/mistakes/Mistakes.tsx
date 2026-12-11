import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, params, useAction, useData } from "../../api/client";
import type {
  Dashboard,
  Mistake,
  MistakeOverview,
  ReviewStart,
} from "../../api/contracts";
import {
  Empty,
  ErrorText,
  Heading,
  Pages,
  pct,
  Wait,
} from "../../components/ui";
import Segment from "../../components/Segment";
import { useRequestKey } from "../../api/useRequestKey";
export default function Mistakes() {
  const nav = useNavigate();
  const key = useRequestKey();
  const [bank, setBank] = useState<"main" | "extra">("main");
  const [filter, setFilter] = useState<"active" | "resolved" | "frequent">(
    "active",
  );
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [count, setCount] = useState("");
  const [page, setPage] = useState(0);
  const sum = useData<MistakeOverview>("/mistakes/overview" + params({ bank }));
  const dash = useData<Dashboard>("/dashboard");
  const catalog =
    useData<import("../../api/contracts").SubjectSummary[]>(
      "/catalog/subjects",
    );
  const list = useData<Mistake[]>(
    "/mistakes" +
      params({
        bank,
        status: filter === "resolved" ? "resolved" : "active",
        frequent: filter === "frequent",
        subject_id: subject,
        chapter_id: chapter,
        offset: page * 10,
        limit: 10,
      }),
  );
  const start = useAction(api.review, (a) => nav("/tests/attempt/" + a.id));
  function create() {
    const cfg: Omit<ReviewStart, "request_key"> = {
      bank,
      subject_id: subject || null,
      chapter_id: chapter || null,
      frequent: filter === "frequent",
      count: count ? +count : null,
    };
    start.mutate({ ...cfg, request_key: key(cfg) });
  }
  return (
    <div className="narrow">
      <Heading title="Работа над ошибками" />
      <section className="panel inset">
        <Segment
          value={bank}
          options={[
            ["main", "Основной банк"],
            ["extra", "Доп. практика"],
          ]}
          label="Банк вопросов"
          change={(v) => {
            setBank(v);
            setPage(0);
          }}
        />
        {sum.data ? (
          <div className="result-grid">
            <div>
              <small>Активные</small>
              <strong>{sum.data.active}</strong>
            </div>
            <div>
              <small>Исправлены</small>
              <strong>{sum.data.resolved}</strong>
            </div>
            <div>
              <small>Исправлено</small>
              <strong>{pct(sum.data.resolution_percent)}</strong>
            </div>
          </div>
        ) : (
          <Wait query={sum} />
        )}
      </section>
      <div className="panel inset">
        <label className="field">
          Предмет
          <select
            value={subject}
            onChange={(e) => {
              setSubject(e.target.value);
              setChapter("");
              setPage(0);
            }}
          >
            <option value="">Все предметы</option>
            {dash.data?.subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
        </label>
        {subject && (
          <label className="field">
            Глава
            <select
              value={chapter}
              onChange={(e) => {
                setChapter(e.target.value);
                setPage(0);
              }}
            >
              <option value="">Все главы</option>
              {catalog.data
                ?.find((s) => s.id === subject)
                ?.chapters.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
            </select>
          </label>
        )}
        <Segment
          value={filter}
          options={[
            ["active", "Активные"],
            ["resolved", "Исправлены"],
            ["frequent", "Частые"],
          ]}
          label="Состояние ошибок"
          change={(v) => {
            setFilter(v);
            setPage(0);
          }}
        />
        {filter !== "resolved" && (
          <>
            <label className="field">
              Количество вопросов
              <input
                type="number"
                min={1}
                value={count}
                placeholder="Все доступные"
                onChange={(e) => setCount(e.target.value)}
              />
            </label>
            <button
              className="primary wide"
              disabled={
                start.isPending ||
                !list.data?.length ||
                (!!count && (!Number.isInteger(+count) || +count < 1))
              }
              onClick={create}
            >
              Начать повторение
            </button>
            <ErrorText error={start.error} />
          </>
        )}
      </div>
      {list.data ? (
        <>
          <div className="panel rows">
            {list.data.map((m) => (
              <div className="row" key={m.question_id}>
                <span className="rowtext">
                  <strong>{m.prompt}</strong>
                  <small>
                    {m.incorrect} ошибок · {m.correct} верно
                  </small>
                  {m.available ? (
                    <Link
                      className="textbtn"
                      to={"/theory/lesson/" + m.lesson_id + "#" + m.concept_id}
                    >
                      К теории
                    </Link>
                  ) : (
                    <small>Задание в архиве</small>
                  )}
                </span>
              </div>
            ))}
          </div>
          {!list.data.length && (
            <Empty>В этой выборке пока нет вопросов.</Empty>
          )}
          {(page > 0 || list.data.length === 10) && (
            <Pages page={page} set={setPage} length={list.data.length} />
          )}
        </>
      ) : (
        <Wait query={list} />
      )}
    </div>
  );
}
