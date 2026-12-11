import { lazy, Suspense, useState } from "react";
import { useData } from "../api/client";

const Form = lazy(() => import("./ReportForm"));
/** Ненавязчивая ссылка «Сообщить об ошибке»; форма загружается по нажатию. */
export default function Report({
  questionId,
  lessonId,
}: {
  questionId?: string;
  lessonId?: string;
}) {
  const [open, setOpen] = useState(false);
  const flags = useData<Record<string, boolean>>("/features");
  if (flags.data?.report_button === false) return null;
  return open ? (
    <Suspense fallback={null}>
      <Form
        questionId={questionId}
        lessonId={lessonId}
        onClose={() => setOpen(false)}
      />
    </Suspense>
  ) : (
    <button type="button" className="report-link" onClick={() => setOpen(true)}>
      Сообщить об ошибке
    </button>
  );
}
