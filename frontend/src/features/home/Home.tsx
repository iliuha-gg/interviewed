import { Link } from "react-router-dom";
import { useData } from "../../api/client";
import type { Dashboard } from "../../api/contracts";
import {
  Bar,
  Counter,
  Empty,
  pct,
  Ring,
  Row,
  SubjectRow,
  Wait,
} from "../../components/ui";
import { SubjectArt } from "../../components/SubjectArt";
import { Icon } from "../../components/Icon";
import cover from "../../assets/python.svg";
export default function Home() {
  const q = useData<Dashboard>("/dashboard");
  if (!q.data) return <Wait query={q} />;
  const d = q.data;
  const lesson = d.continue_at;
  const sub = d.subjects.find((s) => s.id === lesson?.subject_id);
  const test = d.resumable_quiz;
  return (
    <>
      <header className="pagehead homehead">
        <p className="dateline">
          {new Intl.DateTimeFormat("ru", {
            weekday: "long",
            day: "numeric",
            month: "long",
          }).format(new Date())}
        </p>
        <h1>
          {d.profile.first_name
            ? "Привет, " + d.profile.first_name
            : "Добро пожаловать"}
        </h1>
      </header>
      <div className="dashboard-grid">
        <Link
          to={lesson ? "/theory/lesson/" + lesson.lesson_id : "/theory"}
          className="learn-hero"
        >
          <div className="hero-copy">
            <span className="hero-kind">
              <Icon name="book" size={15} />
              {sub?.title ?? "Теория"}
            </span>
            <h2>{lesson?.title ?? "Выбрать первый урок"}</h2>
            <span className="hero-cta">
              {lesson ? "Продолжить урок" : "Открыть каталог"}{" "}
              <Icon name="arrow" size={16} />
            </span>
          </div>
          {!lesson || lesson.subject_id === "python" ? (
            <img src={cover} alt="" />
          ) : (
            <SubjectArt id={lesson.subject_id} />
          )}
        </Link>
        <section className="panel summary">
          <div className="section-title">
            <h2>Мой прогресс</h2>
            <Link aria-label="Открыть статистику" to="/stats">
              <Icon name="trend" />
            </Link>
          </div>
          <div className="metric-line">
            <div className="dial">
              <Ring value={d.progress.reading_percent} />
              <b>{pct(d.progress.reading_percent)}</b>
            </div>
            <div>
              <strong className="large-number">
                <Counter value={d.progress.completed_lessons ?? 0} />
                <small> / {d.progress.available_lessons ?? 0}</small>
              </strong>
              <p>Уроков изучено</p>
            </div>
          </div>
          <div className="two-metrics">
            <span>
              <Icon name="flame" />
              Серия <b>{d.current_streak} дн.</b>
            </span>
            <span>
              <Icon name="target" />
              Точность <b>{pct(d.accuracy_percent)}</b>
            </span>
          </div>
        </section>
        <section>
          <h2>Практика</h2>
          <div className="panel rows">
            {test && (
              <Row
                to={"/tests/attempt/" + test.id}
                icon="play"
                title="Продолжить тест"
                sub={"Отвечено " + test.answered + " из " + test.total}
              />
            )}
            <Row
              to="/tests/config"
              icon="quiz"
              color="violet"
              title="Быстрый тест"
              sub="Выбрать режим и вопросы"
            />
            <Row
              to="/mistakes"
              icon="repeat"
              color="rose"
              title="Работа над ошибками"
              sub={"Активных вопросов · " + d.mistakes.active}
            />
          </div>
        </section>
        <section>
          <h2>Темы для повторения</h2>
          {d.weak_subjects.length ? (
            <div className="panel rows">
              {d.weak_subjects.slice(0, 3).map((t) => (
                <SubjectRow
                  key={t.scope}
                  id={t.scope.replace(/^subject:/, "")}
                  to={"/theory/subject/" + t.scope.replace(/^subject:/, "")}
                  title={t.title}
                  sub={
                    <>
                      {"Точность " + pct(t.accuracy_percent)}
                      <Bar value={t.accuracy_percent} />
                    </>
                  }
                />
              ))}
            </div>
          ) : (
            <Empty>
              После нескольких тренировок здесь появятся рекомендации.
            </Empty>
          )}
        </section>
      </div>
    </>
  );
}
