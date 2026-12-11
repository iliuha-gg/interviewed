import { useData } from "../../api/client";
import type { Dashboard } from "../../api/contracts";
import { Avatar, Heading, pct, Wait } from "../../components/ui";
import { configure, usePreferences } from "../../platform/preferences";
import Segment from "../../components/Segment";
export default function Profile() {
  const p = usePreferences();
  const q = useData<Dashboard>("/dashboard");
  if (!q.data) return <Wait query={q} />;
  const d = q.data;
  return (
    <div className="narrow">
      <Heading title="Профиль" />
      <section className="panel inset identity">
        <Avatar p={d.profile} />
        <div>
          <h2>
            {[d.profile.first_name, d.profile.last_name]
              .filter(Boolean)
              .join(" ") || "Пользователь"}
          </h2>
          <small>
            {d.profile.username
              ? "@" + d.profile.username
              : "Telegram ID " + d.profile.telegram_id}
          </small>
        </div>
      </section>
      <h2>Оформление</h2>
      <div className="panel inset">
        <h3>Тема</h3>
        <Segment
          label="Цветовая тема"
          value={p.theme}
          options={[
            ["auto", "Системная"],
            ["light", "Светлая"],
            ["dark", "Тёмная"],
          ]}
          change={(theme) => configure({ theme })}
        />
        {(
          [
            ["motion", "Анимации"],
            ["haptics", "Тактильный отклик"],
          ] as const
        ).map(([k, l]) => (
          <label key={k} className="switch-row">
            {l}
            <input
              type="checkbox"
              role="switch"
              checked={p[k]}
              onChange={(e) => configure({ [k]: e.target.checked })}
            />
          </label>
        ))}
      </div>
      <h2>Обучение</h2>
      <div className="panel inset result-grid">
        <div>
          <small>Уроков</small>
          <strong>{d.progress.completed_lessons ?? 0}</strong>
        </div>
        <div>
          <small>Тестов сдано</small>
          <strong>{d.completed_test_count}</strong>
        </div>
        <div>
          <small>Точность</small>
          <strong>{pct(d.accuracy_percent)}</strong>
        </div>
      </div>
    </div>
  );
}
