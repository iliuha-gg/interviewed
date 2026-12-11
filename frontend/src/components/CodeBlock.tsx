import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
const syntax =
  /("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|#[^\n]*|\b(?:True|False|None|def|return|in|for|if|else|class|print|len|set|list|dict|range|int|str|import|async|await|yield|from|while|with|SELECT|FROM|WHERE)\b|\b\d+\b)/g;
export default function CodeBlock({
  code,
  language,
  output,
}: {
  code: string;
  language?: string;
  output?: string;
}) {
  const [message, set] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      set("Скопировано");
    } catch {
      set("Выделите и скопируйте код");
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => set(""), 1800);
  }
  return (
    <div className="code">
      <div>
        <small>{language || "Код"}</small>
        <button
          className="code-copy"
          onClick={copy}
          aria-label="Скопировать код"
        >
          <Icon name={message === "Скопировано" ? "check" : "copy"} size={16} />
          <span role="status">{message || "Копировать"}</span>
        </button>
      </div>
      <pre>
        <code>
          {code.split(syntax).map((t, i) =>
            i % 2 ? (
              <span className={/^['"#]/.test(t) ? "string" : "keyword"} key={i}>
                {t}
              </span>
            ) : (
              t
            ),
          )}
        </code>
      </pre>
      {output && (
        <footer>
          <small>Вывод</small>
          <pre>{output}</pre>
        </footer>
      )}
    </div>
  );
}
