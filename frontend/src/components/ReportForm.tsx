import { useState } from "react";
import { write } from "../api/client";
import { haptic } from "../platform/telegram";

const QUESTION = [
  ["question", "Неверный вопрос"],
  ["answer", "Неверный ответ"],
  ["explanation", "Непонятное объяснение"],
  ["code", "Ошибка в коде"],
] as const;
const LESSON = [
  ["explanation", "Непонятное объяснение"],
  ["code", "Ошибка в примере кода"],
  ["technical", "Техническая проблема"],
  ["general", "Другое"],
] as const;

export default function ReportForm({
  questionId,
  lessonId,
  onClose,
}: {
  questionId?: string;
  lessonId?: string;
  onClose: () => void;
}) {
  const options = questionId ? QUESTION : LESSON;
  const [category, setCategory] = useState<string>(options[0][0]);
  const [body, setBody] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">(
    "idle",
  );
  const [message, setMessage] = useState("");
  async function send() {
    setState("sending");
    try {
      const r = await write<{ message: string }>("/feedback", "POST", {
        category,
        body: body.trim(),
        question_id: questionId ?? null,
        lesson_id: lessonId ?? null,
      });
      haptic("success");
      setMessage(r.message);
      setState("sent");
    } catch {
      haptic("error");
      setMessage("Не удалось отправить. Попробуйте позже.");
      setState("error");
    }
  }
  if (state === "sent")
    return (
      <p className="report-done" role="status">
        {message}
      </p>
    );
  return (
    <form
      className="report-form"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <label>
        <span>Что не так?</span>
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {options.map(([v, t]) => (
            <option key={v} value={v}>
              {t}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>Подробности</span>
        <textarea
          required
          minLength={3}
          maxLength={2000}
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      {state === "error" && <p className="error-text">{message}</p>}
      <div className="report-actions">
        <button type="button" className="outline" onClick={onClose}>
          Отмена
        </button>
        <button
          className="primary"
          disabled={state === "sending" || body.trim().length < 3}
        >
          Отправить
        </button>
      </div>
    </form>
  );
}
