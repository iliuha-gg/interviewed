import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { nearest, tabIndex } from "../src/components/LiquidTabs";
import { pct, duration, Row } from "../src/components/ui";
import { params } from "../src/api/client";
import { visibleFeedback, Options } from "../src/features/quiz/Attempt";
import type { Question } from "../src/api/contracts";
const question: Question = {
  position: 1,
  question_id: "q",
  prompt: "Вопрос",
  options: [
    { id: "z", text: "Первый" },
    { id: "a", text: "Второй" },
  ],
  selected_option_id: "a",
  feedback: {
    correct_option_id: "z",
    lesson_id: "l",
    concept_id: "c",
    is_correct: false,
    explanations: {},
    subject_id: "s",
    theory_url: "l",
  },
};
describe("Навигация и представление", () => {
  it("ограничивает и округляет индекс", () => {
    expect([-400, 40, 50, 149, 150, 900].map((x) => nearest(x, 100))).toEqual([
      0, 0, 1, 1, 2, 3,
    ]);
  });
  it("сопоставляет дочерние маршруты", () =>
    expect(
      ["/", "/theory/chapter/x", "/tests/attempt/a", "/mistakes", "/stats"].map(
        tabIndex,
      ),
    ).toEqual([0, 1, 2, 2, 3]));
  it("различает ноль и отсутствие оценки", () => {
    expect(pct(null)).toBe("—");
    expect(pct(0)).toBe("0%");
    expect(duration(65)).toBe("1 мин 5 с");
  });
  it("кодирует фильтры и сохраняет нулевое смещение", () =>
    expect(params({ subject: "a/b", page: 0, empty: null })).toBe(
      "?subject=a%2Fb&page=0",
    ));
  it("убирает ссылку на недоступный урок", () =>
    expect(
      renderToStaticMarkup(
        <MemoryRouter>
          <Row title="Глава" sub="Пока недоступно" />
        </MemoryRouter>,
      ),
    ).not.toContain("href="));
});
describe("Ответы", () => {
  it.each(["active", "abandoned"] as const)(
    "скрывает присланную оценку экзамена %s",
    (status) =>
      expect(visibleFeedback({ mode: "exam", status }, question)).toBeNull(),
  );
  it("разрешает серверный разбор завершённого экзамена", () =>
    expect(
      visibleFeedback({ mode: "exam", status: "completed" }, question),
    ).toEqual(question.feedback));
  it("сохраняет порядок и скрывает обратную связь без подтверждения", () => {
    const html = renderToStaticMarkup(
      <Options q={question} feedback={null} choice="a" locked />,
    );
    expect(html.indexOf("Первый")).toBeLessThan(html.indexOf("Второй"));
    expect(html).not.toMatch(/Правильный ответ|Ваш ответ · неверно/);
  });
});
