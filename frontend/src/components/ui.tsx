import * as motion from "motion/react-m";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  animate,
  useMotionValue,
  useReducedMotion,
  useTransform,
} from "motion/react";
import { Icon, subjectStyle } from "./Icon";
import type { Profile } from "../api/contracts";
import { usePreferences } from "../platform/preferences";
export const spring = { type: "spring", stiffness: 420, damping: 36 } as const;
export const pct = (n: number | null | undefined) =>
  n == null
    ? "—"
    : new Intl.NumberFormat("ru", { maximumFractionDigits: 1 }).format(n) + "%";
export const duration = (n: number) =>
  n < 60 ? n + " с" : Math.floor(n / 60) + " мин " + Math.floor(n % 60) + " с";
export const date = (value: string) =>
  new Date(value).toLocaleDateString("ru", { day: "numeric", month: "short" });
const decimal = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });
export function Counter({
  value,
  enter = false,
}: {
  value: number;
  enter?: boolean;
}) {
  const x = useMotionValue(enter ? 0 : value);
  const text = useTransform(x, (n) =>
    enter ? decimal.format(n) : String(Math.round(n)),
  );
  const reduced = useReducedMotion();
  const pref = usePreferences();
  useEffect(() => {
    const a = animate(x, value, {
      duration: reduced || !pref.motion ? 0 : 0.25,
    });
    return () => a.stop();
  }, [x, value, reduced, pref.motion]);
  return <motion.span>{text}</motion.span>;
}
export function Ring({
  value,
  color = "var(--link)",
  size = 92,
  enter = false,
}: {
  value: number | null | undefined;
  color?: string;
  size?: number;
  enter?: boolean;
}) {
  const preference = usePreferences();
  const reduced = useReducedMotion();
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <circle
        cx="50"
        cy="50"
        r="43"
        fill="none"
        stroke="var(--track)"
        strokeWidth="8"
      />
      <motion.circle
        cx="50"
        cy="50"
        r="43"
        fill="none"
        stroke={color}
        strokeWidth="8"
        strokeLinecap="round"
        pathLength="1"
        strokeDasharray="1"
        initial={
          enter && preference.motion && !reduced
            ? { strokeDashoffset: 1 }
            : false
        }
        animate={{ strokeDashoffset: 1 - (value ?? 0) / 100 }}
        transition={{ duration: 0.3 }}
        transform="rotate(-90 50 50)"
      />
    </svg>
  );
}
export function Bar({ value }: { value: number | null | undefined }) {
  return (
    <div className="bar">
      <motion.i
        initial={false}
        animate={{ scaleX: (value ?? 0) / 100 }}
        style={{ width: "100%", transformOrigin: "left" }}
      />
    </div>
  );
}
export function Tile({
  icon,
  color = "blue",
}: {
  icon: string;
  color?: string;
}) {
  return (
    <span className={"tile " + color}>
      <Icon name={icon} />
    </span>
  );
}
export function Row({
  to,
  icon = "book",
  color = "blue",
  title,
  sub,
  tail,
}: {
  to?: string;
  icon?: string;
  color?: string;
  title: string;
  sub?: ReactNode;
  tail?: ReactNode;
}) {
  const body = (
    <>
      <Tile icon={icon} color={color} />
      <span className="rowtext">
        <strong>{title}</strong>
        {sub != null && <small>{sub}</small>}
      </span>
      {tail}
      {to && <Icon name="chev" size={16} />}
    </>
  );
  return to ? (
    <Link className="row" to={to}>
      {body}
    </Link>
  ) : (
    <div className="row">{body}</div>
  );
}
export function SubjectRow({
  id,
  ...props
}: { id: string } & Parameters<typeof Row>[0]) {
  const [icon, color] = subjectStyle(id);
  return <Row {...props} icon={icon} color={color} />;
}
export function Heading({ title, sub }: { title: string; sub?: string }) {
  return (
    <header className="pagehead">
      <h1>{title}</h1>
      {sub && <p>{sub}</p>}
    </header>
  );
}
export function Avatar({ p }: { p: Profile }) {
  return (
    <span className="avatar">
      {p.photo_url?.startsWith("https://") ? (
        <img src={p.photo_url} alt="" />
      ) : (
        [p.first_name, p.last_name].map((n) => n?.[0]).join("") || (
          <Icon name="person" />
        )
      )}
    </span>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty panel">{children}</p>;
}
export function ErrorText({ error }: { error: unknown }) {
  return error ? (
    <p role="alert" className="error-text">
      {!navigator.onLine
        ? "Нет подключения к интернету."
        : error instanceof Error && error.name !== "TypeError"
          ? error.message
          : "Не удалось подключиться к серверу."}
    </p>
  ) : null;
}
export function Wait({
  query,
}: {
  query: { error: unknown; refetch: () => unknown };
}) {
  return query.error ? (
    <div className="panel inset">
      <ErrorText error={query.error} />
      <button className="outline" onClick={() => void query.refetch()}>
        Повторить
      </button>
    </div>
  ) : (
    <div role="status" aria-label="Загрузка" className="skeleton">
      <i />
      <i />
      <i />
    </div>
  );
}
export function Fold({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const [open, set] = useState(false);
  return (
    <div className="fold">
      <button aria-expanded={open} onClick={() => set(!open)}>
        {title}
        <Icon name={open ? "close" : "chev"} size={16} />
      </button>
      <motion.div
        initial={false}
        animate={{ height: open ? "auto" : 0, opacity: open ? 1 : 0 }}
        style={{ overflow: "hidden" }}
        inert={!open}
      >
        <div className="foldbody">{children}</div>
      </motion.div>
    </div>
  );
}
export function Sheet({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <motion.section
        className="sheet-inner"
        initial={{ y: 16 }}
        animate={{ y: 0 }}
        transition={spring}
      >
        <div className="section-title">
          <h2>{title}</h2>
          <button aria-label="Закрыть" onClick={close}>
            <Icon name="close" />
          </button>
        </div>
        {children}
      </motion.section>
    </dialog>
  );
}
export function Pages({
  page,
  set,
  length,
  limit = 10,
}: {
  page: number;
  set: (p: number) => void;
  length: number;
  limit?: number;
}) {
  return (
    <div className="paging">
      <button
        className="outline"
        disabled={!page}
        onClick={() => set(page - 1)}
      >
        Назад
      </button>
      <span>{page + 1}</span>
      <button
        className="outline"
        disabled={length < limit}
        onClick={() => set(page + 1)}
      >
        Далее
      </button>
    </div>
  );
}
