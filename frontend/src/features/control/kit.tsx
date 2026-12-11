import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { haptic } from "../../platform/telegram";
import { ApiError } from "../../api/client";

/** Заголовок раздела Gode Mode / Admin. */
export function Head({
  title,
  sub,
  children,
}: {
  title: string;
  sub?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="c-head">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children}
    </header>
  );
}

/** Сгруппированный список в духе «Настроек» iOS. */
export function Group({
  title,
  footer,
  children,
  action,
}: {
  title?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="c-group">
      {(title || action) && (
        <div className="c-group-title">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      <div className="c-list">{children}</div>
      {footer && <p className="c-foot">{footer}</p>}
    </section>
  );
}

export function Row({
  icon,
  tone,
  title,
  detail,
  value,
  to,
  onClick,
  children,
}: {
  icon?: string;
  tone?: string;
  title: ReactNode;
  detail?: ReactNode;
  value?: ReactNode;
  to?: string;
  onClick?: () => void;
  children?: ReactNode;
}) {
  const body = (
    <>
      {icon && (
        <span className="c-ico" data-tone={tone}>
          <Icon name={icon} size={17} />
        </span>
      )}
      <span className="c-text">
        <strong>{title}</strong>
        {detail && <small>{detail}</small>}
      </span>
      {value !== undefined && <span className="c-value">{value}</span>}
      {children}
      {(to || onClick) && (
        <span className="c-chev">
          <Icon name="chev" size={15} />
        </span>
      )}
    </>
  );
  if (to)
    return (
      <Link className="c-row" to={to}>
        {body}
      </Link>
    );
  if (onClick)
    return (
      <button type="button" className="c-row" onClick={onClick}>
        {body}
      </button>
    );
  return <div className="c-row">{body}</div>;
}

/** Переключатель iOS: семантический role="switch", клавиатура и чтение экрана. */
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      className="c-switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => {
        haptic();
        onChange(!checked);
      }}
    >
      <span />
    </button>
  );
}

export function Pill({
  tone,
  children,
}: {
  tone?: string;
  children: ReactNode;
}) {
  return (
    <span className="c-pill" data-tone={tone}>
      {children}
    </span>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="c-skeleton" role="status" aria-label="Загрузка">
      {Array.from({ length: rows }, (_, i) => (
        <i key={i} />
      ))}
    </div>
  );
}

export function Notice({
  tone = "info",
  children,
}: {
  tone?: "info" | "error" | "ok";
  children: ReactNode;
}) {
  return (
    <p
      className="c-notice"
      data-tone={tone}
      role={tone === "error" ? "alert" : "status"}
    >
      {children}
    </p>
  );
}

/** Сообщение об ошибке API с текстом сервера, если он безопасен (строка). */
export function errorText(e: unknown) {
  if (e instanceof ApiError && typeof e.detail === "string") return e.detail;
  if (e instanceof ApiError && e.status === 422)
    return "Проверьте введённые данные.";
  return e instanceof Error ? e.message : "Не удалось выполнить действие.";
}

type Ask = {
  title: string;
  body?: ReactNode;
  confirm?: string;
  danger?: boolean;
  resolve: (ok: boolean) => void;
};
/** Подтверждение чувствительных действий: модальный лист с фокусом. */
export function useConfirm() {
  const [ask, setAsk] = useState<Ask | null>(null);
  const confirm = useCallback(
    (title: string, opts: Omit<Ask, "title" | "resolve"> = {}) =>
      new Promise<boolean>((resolve) => setAsk({ title, ...opts, resolve })),
    [],
  );
  const close = (ok: boolean) => {
    ask?.resolve(ok);
    setAsk(null);
  };
  const element = ask && (
    <Sheet title={ask.title} onClose={() => close(false)}>
      {ask.body && <div className="c-sheet-body">{ask.body}</div>}
      <div className="c-actions">
        <button type="button" className="c-btn" onClick={() => close(false)}>
          Отмена
        </button>
        <button
          type="button"
          className="c-btn primary"
          data-danger={ask.danger}
          onClick={() => close(true)}
        >
          {ask.confirm ?? "Подтвердить"}
        </button>
      </div>
    </Sheet>
  );
  return { confirm, element };
}

export function Sheet({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current
      ?.querySelector<HTMLElement>("button, input, textarea, select")
      ?.focus();
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("keydown", key);
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="c-scrim" onClick={onClose}>
      <div
        className="c-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        ref={ref}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id={id}>{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function Stat({
  label,
  value,
  prev,
  hint,
}: {
  label: string;
  value: number | string | null;
  prev?: number | null;
  hint?: string;
}) {
  const n = typeof value === "number" ? value : null;
  const delta =
    n !== null && prev != null && prev > 0
      ? Math.round(((n - prev) / prev) * 100)
      : null;
  return (
    <div className="c-stat" title={hint}>
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
      {delta !== null && (
        <small data-tone={delta >= 0 ? "up" : "down"}>
          {delta >= 0 ? "+" : ""}
          {delta}% к прошлому периоду
        </small>
      )}
    </div>
  );
}

/** Лёгкий столбчатый график SVG без библиотек. */
export function Bars({
  data,
  label,
  height = 96,
}: {
  data: { x: string; y: number }[];
  label: string;
  height?: number;
}) {
  const max = Math.max(1, ...data.map((d) => d.y));
  const w = 100 / Math.max(1, data.length);
  return (
    <figure className="c-chart">
      <figcaption>{label}</figcaption>
      {data.length === 0 || data.every((d) => d.y === 0) ? (
        <p className="c-empty">Пока нет данных за период</p>
      ) : (
        <svg
          viewBox={`0 0 100 ${height}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`${label}: ${data.map((d) => `${d.x} — ${d.y}`).join(", ")}`}
        >
          {data.map((d, i) => {
            const h = (d.y / max) * (height - 4);
            return (
              <rect
                key={d.x}
                x={i * w + w * 0.18}
                y={height - h}
                width={w * 0.64}
                height={Math.max(h, d.y ? 1.5 : 0)}
                rx={Math.min(1.6, w * 0.3)}
              >
                <title>{`${d.x}: ${d.y}`}</title>
              </rect>
            );
          })}
        </svg>
      )}
      {data.length > 1 && (
        <div className="c-axis">
          <span>{data[0].x}</span>
          <span>{data[data.length - 1].x}</span>
        </div>
      )}
    </figure>
  );
}

export function Meter({ value, label }: { value: number; label: string }) {
  return (
    <span
      className="c-meter"
      role="meter"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
    >
      <i style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </span>
  );
}

export function Search({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
}) {
  return (
    <label className="c-search">
      <Icon name="search" size={16} />
      <input
        type="search"
        value={value}
        placeholder={placeholder}
        aria-label={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

export function Pager({
  page,
  more,
  onPage,
}: {
  page: number;
  more: boolean;
  onPage: (n: number) => void;
}) {
  if (page === 1 && !more) return null;
  return (
    <div className="c-pager">
      <button
        type="button"
        className="c-btn"
        disabled={page === 1}
        onClick={() => onPage(page - 1)}
      >
        Назад
      </button>
      <span>Стр. {page}</span>
      <button
        type="button"
        className="c-btn"
        disabled={!more}
        onClick={() => onPage(page + 1)}
      >
        Дальше
      </button>
    </div>
  );
}

export function Seg<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="c-seg" role="radiogroup" aria-label={label}>
      {options.map(([v, t]) => (
        <button
          type="button"
          role="radio"
          key={v}
          aria-checked={v === value}
          onClick={() => {
            if (v !== value) haptic();
            onChange(v);
          }}
        >
          {t}
        </button>
      ))}
    </div>
  );
}

export const when = (v: string | null | undefined) =>
  v
    ? new Date(v).toLocaleString("ru-RU", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
export const day = (v: string | null | undefined) =>
  v
    ? new Date(v).toLocaleDateString("ru-RU", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "—";
