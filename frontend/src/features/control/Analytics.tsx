import { useState } from "react";
import { download, params, useData } from "../../api/client";
import { useControl } from "../../api/control";
import {
  Group,
  Head,
  Meter,
  Notice,
  Pill,
  Row,
  Seg,
  Skeleton,
  errorText,
} from "./kit";

type Range = "today" | "7d" | "30d" | "90d" | "all";
const RANGES = [
  ["today", "Сегодня"],
  ["7d", "7 дней"],
  ["30d", "30 дней"],
  ["90d", "90 дней"],
  ["all", "Всё время"],
] as const;
type Learning = {
  subjects: {
    id: string;
    title: string;
    learners: number;
    answered: number;
    accuracy: number | null;
    lessons_completed: number;
  }[];
  rates: Record<string, number>;
};
type QRow = {
  question_id: string;
  prompt: string | null;
  answered: number;
  correct: number;
  accuracy: number | null;
  finished: number;
  skipped: number;
  skip_rate: number | null;
  top_wrong: string | null;
  top_wrong_n: number;
  open_reports: number;
  signal: string;
};
const SIGNALS: Record<string, [string, string]> = {
  small_sample: ["Мало данных", ""],
  check_wording: ["Проверить формулировку", "orange"],
  difficult: ["Сложный", "blue"],
  ok: ["Норма", "green"],
};
const share = (a: number, b: number) =>
  b ? `${Math.round((100 * a) / b)}% (${a} из ${b})` : "нет данных";

export default function Analytics() {
  const c = useControl();
  const [range, setRange] = useState<Range>("30d");
  return (
    <>
      <Head
        title="Аналитика обучения"
        sub="Каждый процент показан с размером выборки."
      />
      <Seg label="Период" value={range} onChange={setRange} options={RANGES} />
      {c.can("analytics.learning") && <LearningBlock range={range} />}
      {c.can("analytics.questions") && <Questions range={range} />}
      {c.can("analytics.retention") && <Retention range={range} />}
      {c.can("analytics.export") && c.can("analytics.questions") && (
        <Group>
          <Row
            icon="box"
            tone="blue"
            title="Экспорт агрегатов по заданиям (CSV)"
            detail="Без персональных данных"
            onClick={() =>
              void download(
                "/control/analytics/export?range=" + range,
                "interviewed-questions.csv",
              )
            }
          />
        </Group>
      )}
    </>
  );
}

function LearningBlock({ range }: { range: Range }) {
  const q = useData<Learning>("/control/analytics/learning?range=" + range);
  if (q.isPending) return <Skeleton />;
  if (q.isError) return <Notice tone="error">{errorText(q.error)}</Notice>;
  const r = q.data.rates;
  return (
    <>
      <Group title="Завершение">
        <Row
          title="Тренировки"
          value={share(r.practice_completed, r.practice_started)}
        />
        <Row title="Экзамены" value={share(r.exam_completed, r.exam_started)} />
        <Row
          title="Уроки (открыт → завершён)"
          value={share(r.lessons_finished, r.lessons_opened)}
        />
      </Group>
      <Group
        title="Предметы"
        footer="По числу учащихся с ответами за период. Точность — доля верных подтверждённых ответов."
      >
        {q.data.subjects.map((s) => (
          <Row
            key={s.id}
            title={s.title}
            detail={`${s.learners} учащихся · ${s.answered} ответов · уроков завершено: ${s.lessons_completed}`}
            value={s.accuracy == null ? "—" : `${s.accuracy}%`}
          >
            {s.accuracy != null && (
              <Meter value={s.accuracy} label={`Точность ${s.title}`} />
            )}
          </Row>
        ))}
      </Group>
    </>
  );
}

function Questions({ range }: { range: Range }) {
  const [sort, setSort] = useState<"lowest" | "answered" | "skipped">("lowest");
  const [min, setMin] = useState(1);
  const q = useData<{ min_sample: number; items: QRow[] }>(
    "/control/analytics/questions" + params({ range, sort, min }),
  );
  return (
    <>
      <Seg
        label="Задания"
        value={sort}
        onChange={setSort}
        options={[
          ["lowest", "Трудные"],
          ["answered", "Частые"],
          ["skipped", "Пропуски"],
        ]}
      />
      <Seg
        label="Минимум ответов"
        value={String(min)}
        onChange={(v) => setMin(Number(v))}
        options={[
          ["1", "≥ 1"],
          ["5", "≥ 5"],
          ["20", "≥ 20"],
        ]}
      />
      {q.isPending ? (
        <Skeleton />
      ) : q.isError ? (
        <Notice tone="error">{errorText(q.error)}</Notice>
      ) : (
        <Group
          title="Задания"
          footer={`Выводы надёжны при n ≥ ${q.data.min_sample}. «Проверить формулировку» — точность ниже 50% и не менее 60% ошибок приходится на один вариант.`}
        >
          {q.data.items.length === 0 ? (
            <p className="c-empty">Нет ответов за период</p>
          ) : (
            q.data.items.map((i) => (
              <Row
                key={i.question_id}
                title={(i.prompt ?? i.question_id).slice(0, 110)}
                detail={
                  `${i.question_id} · n=${i.answered} · верно ${i.accuracy ?? "—"}%` +
                  (i.finished
                    ? ` · пропуск ${i.skip_rate ?? 0}% (${i.skipped}/${i.finished})`
                    : "") +
                  (i.top_wrong
                    ? ` · частый неверный: ${i.top_wrong.toUpperCase()} (${i.top_wrong_n})`
                    : "") +
                  (i.open_reports ? ` · сообщений: ${i.open_reports}` : "")
                }
                value={
                  <Pill tone={SIGNALS[i.signal]?.[1]}>
                    {SIGNALS[i.signal]?.[0]}
                  </Pill>
                }
                to={`/control/content/quiz/${encodeURIComponent(i.question_id)}`}
              />
            ))
          )}
        </Group>
      )}
    </>
  );
}

function Retention({ range }: { range: Range }) {
  const q = useData<Record<string, number>>(
    "/control/analytics/retention?range=" + range,
  );
  if (q.isPending) return <Skeleton rows={3} />;
  if (q.isError) return <Notice tone="error">{errorText(q.error)}</Notice>;
  const r = q.data;
  return (
    <Group
      title="Конверсии"
      footer="Когорта — зарегистрированные за период. «Вернулись» — активны в 2+ разных днях периода."
    >
      <Row
        title="Регистрация → первый урок"
        value={share(r.first_lesson, r.registered)}
      />
      <Row
        title="Регистрация → первый тест"
        value={share(r.first_test, r.registered)}
      />
      <Row
        title="Вернулись (из активных)"
        value={share(r.returning, r.active)}
      />
    </Group>
  );
}
