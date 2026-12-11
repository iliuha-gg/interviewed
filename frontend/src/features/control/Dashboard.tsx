import { useState } from "react";
import { useData } from "../../api/client";
import {
  Bars,
  Group,
  Head,
  Meter,
  Notice,
  Row,
  Seg,
  Skeleton,
  Stat,
  errorText,
} from "./kit";

type Range = "today" | "7d" | "30d" | "90d" | "all";
type Totals = Record<string, number | null>;
type Data = {
  range: Range;
  unit: string;
  totals: Totals;
  series: Record<string, number | string>[];
  subjects: { x: string; y: number }[];
  retention: { day: number; base: number; kept: number }[];
};
const RANGES = [
  ["today", "Сегодня"],
  ["7d", "7 дней"],
  ["30d", "30 дней"],
  ["90d", "90 дней"],
  ["all", "Всё время"],
] as const;
const pct = (v: number | null | undefined) => (v == null ? "—" : `${v}%`);

export default function Dashboard() {
  const [range, setRange] = useState<Range>("7d");
  const q = useData<Data>("/control/dashboard?range=" + range);
  const series = (key: string) =>
    (q.data?.series ?? []).map((r) => ({ x: String(r.x), y: Number(r[key]) }));
  const t = q.data?.totals;
  return (
    <>
      <Head title="Обзор" sub="Живые данные платформы. Определения — внизу." />
      <Seg label="Период" value={range} onChange={setRange} options={RANGES} />
      {q.isPending ? (
        <Skeleton rows={6} />
      ) : q.isError ? (
        <Notice tone="error">{errorText(q.error)}</Notice>
      ) : (
        <>
          <div className="c-stats">
            <Stat label="Пользователей" value={t!.users} />
            <Stat
              label="Новые за период"
              value={t!.new_period}
              prev={t!.new_prev}
            />
            <Stat
              label="Активные за период"
              value={t!.active_period}
              prev={t!.active_prev}
            />
            <Stat
              label="Активны за 15 мин"
              value={t!.recent}
              hint="Действие или вход за 15 минут. Это не «онлайн»."
            />
          </div>
          <Group title="Пользователи">
            <Row
              title="Новые сегодня · 7 дн · 30 дн"
              value={`${t!.new_today} · ${t!.new_7d} · ${t!.new_30d}`}
            />
            <Row
              title="DAU · WAU · MAU"
              value={`${t!.dau} · ${t!.wau} · ${t!.mau}`}
            />
            <Row title="С одобренным доступом" value={t!.approved} />
            <Row title="Заявки на доступ" value={t!.pending} />
            <Row title="Заблокированы" value={t!.blocked} />
            <Row title="Действующие администраторы" value={t!.admins} />
          </Group>
          <Group title="Обучение">
            <Row
              title="Тренировки завершены"
              detail={`Всего ${t!.practice_total}`}
              value={<Delta now={t!.practice_period} prev={t!.practice_prev} />}
            />
            <Row
              title="Экзамены завершены"
              detail={`Всего ${t!.exam_total}`}
              value={<Delta now={t!.exam_period} prev={t!.exam_prev} />}
            />
            <Row
              title="Средний балл тренировок"
              value={pct(t!.practice_score)}
            />
            <Row title="Средний балл экзаменов" value={pct(t!.exam_score)} />
            <Row
              title="Уроки завершены"
              detail={`Всего пар «учащийся — урок»: ${t!.lessons_total}`}
              value={<Delta now={t!.lessons_period} prev={t!.lessons_prev} />}
            />
          </Group>
          <Group title="Контент">
            <Row title="Опубликованные задания" value={t!.questions} />
            <Row title="Концепты теории" value={t!.concepts} />
            <Row title="Предметы" value={t!.subjects} />
          </Group>
          <div className="c-charts">
            <Bars label="Рост пользователей" data={series("growth")} />
            <Bars label="Регистрации" data={series("registrations")} />
            <Bars label="Активные пользователи" data={series("active")} />
            <Bars label="Завершённые уроки" data={series("lessons")} />
            <Bars label="Тренировки" data={series("practice")} />
            <Bars label="Экзамены" data={series("exams")} />
          </div>
          <Group
            title="Популярность предметов"
            footer="Уникальные учащиеся с ответами по предмету за период."
          >
            {q.data!.subjects.length === 0 ? (
              <p className="c-empty">Ответов за период пока нет</p>
            ) : (
              q.data!.subjects.map((s) => (
                <Row key={s.x} title={s.x} value={s.y}>
                  <Meter
                    value={
                      (s.y / Math.max(...q.data!.subjects.map((x) => x.y))) *
                      100
                    }
                    label={s.x}
                  />
                </Row>
              ))
            )}
          </Group>
          <Group
            title="Удержание"
            footer="Доля зарегистрированных за период, у кого была активность через N дней после регистрации. В скобках — размер выборки."
          >
            {q.data!.retention.map((r) => (
              <Row
                key={r.day}
                title={`День ${r.day}`}
                value={
                  r.base === 0
                    ? "мало данных"
                    : `${Math.round((100 * r.kept) / r.base)}% (${r.kept}/${r.base})`
                }
              />
            ))}
          </Group>
          <details className="c-defs">
            <summary>Определения метрик</summary>
            <ul>
              <li>
                Активность — подтверждённый ответ, начатая попытка, завершённый
                урок или последнее открытие урока.
              </li>
              <li>
                DAU/WAU/MAU — уникальные активные за 1/7/30 дней. Время — UTC.
              </li>
              <li>
                Средний балл — среднее доли верных ответов по завершённым
                попыткам за период.
              </li>
              <li>
                Сравнение — с предыдущим периодом той же длины. Для «Всё время»
                не показывается.
              </li>
              <li>Локальные dev-аккаунты не учитываются.</li>
            </ul>
          </details>
        </>
      )}
    </>
  );
}

function Delta({ now, prev }: { now: number | null; prev?: number | null }) {
  if (now == null) return <>—</>;
  if (prev == null) return <>{now}</>;
  const d = now - prev;
  return (
    <>
      {now}{" "}
      <small className={d >= 0 ? "c-up" : "c-down"}>
        {d >= 0 ? "+" : ""}
        {d}
      </small>
    </>
  );
}
