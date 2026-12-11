import { useDeferredValue, useState } from "react";
import { useParams } from "react-router-dom";
import type { Scope, ChapterDetail, SubjectDetail } from "../../api/contracts";
import { useData } from "../../api/client";
import {
  Bar,
  Empty,
  Heading,
  pct,
  Row,
  SubjectRow,
  Wait,
} from "../../components/ui";
import { Icon } from "../../components/Icon";
function Catalog() {
  const q = useData<Scope[]>("/progress/subjects");
  const [search, set] = useState("");
  const term = useDeferredValue(search.trim().toLocaleLowerCase("ru"));
  if (!q.data) return <Wait query={q} />;
  const results = q.data.filter((s) =>
    s.title.toLocaleLowerCase("ru").includes(term),
  );
  return (
    <>
      <Heading title="Теория" sub={q.data.length + " предметов в программе"} />
      <label className="search">
        <Icon name="search" />
        <input
          aria-label="Поиск по предметам"
          placeholder="Поиск по предметам"
          value={search}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      <div className="subjectgrid">
        {results.map((s) => (
          <div className="panel" key={s.id}>
            <SubjectRow
              id={s.id}
              title={s.title}
              to={"/theory/subject/" + s.id}
              sub={
                s.available_lessons ? (
                  <>
                    {s.completed_lessons} из {s.available_lessons} уроков
                    <Bar value={s.reading_percent} />
                  </>
                ) : (
                  "Уроки готовятся"
                )
              }
              tail={<span className="subtail">{pct(s.reading_percent)}</span>}
            />
          </div>
        ))}
      </div>
      {!results.length && <Empty>Предметы по этому запросу не найдены.</Empty>}
    </>
  );
}
function Subject({ id }: { id: string }) {
  const q = useData<SubjectDetail>("/progress/subjects/" + id);
  if (!q.data) return <Wait query={q} />;
  const s = q.data;
  return (
    <>
      <Heading
        title={s.title}
        sub={s.total_source_questions + " исходных вопросов"}
      />
      <h2>Главы</h2>
      <div className="panel rows">
        {s.chapters.map((c) => (
          <Row
            key={c.id}
            title={c.title}
            icon={c.available_lessons ? "book" : "lock"}
            color={c.available_lessons ? "blue" : "slate"}
            to={c.available_lessons ? "/theory/chapter/" + c.id : undefined}
            sub={
              c.available_lessons
                ? c.completed_lessons + " из " + c.available_lessons + " уроков"
                : "Пока недоступно"
            }
          />
        ))}
      </div>
      {!s.chapters.length && <Empty>Уроки этого предмета готовятся.</Empty>}
    </>
  );
}
function Chapter({ id }: { id: string }) {
  const q = useData<ChapterDetail>("/progress/chapters/" + id);
  if (!q.data) return <Wait query={q} />;
  return (
    <>
      <Heading
        title={q.data.title}
        sub={"Пройдено " + pct(q.data.reading_percent)}
      />
      <div className="panel rows">
        {q.data.lessons.map((l) => (
          <Row
            key={l.lesson_id}
            title={l.title}
            to={"/theory/lesson/" + l.lesson_id}
            icon={l.status === "completed" ? "check" : "book"}
            color={l.status === "completed" ? "green" : "blue"}
            sub={
              l.status === "completed"
                ? "Изучено"
                : l.status === "in_progress"
                  ? "В процессе"
                  : "Можно начать"
            }
          />
        ))}
      </div>
    </>
  );
}
export default function Learning() {
  const { subject, chapter } = useParams();
  return subject ? (
    <Subject id={subject} />
  ) : chapter ? (
    <Chapter id={chapter} />
  ) : (
    <Catalog />
  );
}
