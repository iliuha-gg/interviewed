import * as motion from "motion/react-m";
import { useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  useMotionValue,
  useSpring,
  useReducedMotion,
  useTransform,
  type MotionValue,
} from "motion/react";
import { Icon } from "./Icon";
import { haptic } from "../platform/telegram";
import { usePreferences } from "../platform/preferences";
import { spring } from "./ui";
import { useControl } from "../api/control";
import { mayLeave } from "../platform/leave";
export const tabs = [
  ["/", "Главная", "home"],
  ["/theory", "Теория", "book"],
  ["/tests", "Тесты", "quiz"],
  ["/stats", "Статистика", "stats"],
] as const;
type Tab = readonly [string, string, string];
/** Пятая вкладка: «Gode Mode» владельцу, «Admin» администратору с правами. */
export function useTabs(): readonly Tab[] {
  const { role } = useControl();
  if (role === "owner") return [...tabs, ["/control", "Gode Mode", "crown"]];
  if (role === "admin") return [...tabs, ["/control", "Admin", "shield"]];
  return tabs;
}
export const nearest = (x: number, width: number, count = 4) =>
  Math.min(count - 1, Math.max(0, Math.round(x / width)));
export function tabIndex(path: string) {
  return path.startsWith("/control")
    ? 4
    : path.startsWith("/theory")
      ? 1
      : /^\/(tests|mistakes)/.test(path)
        ? 2
        : path.startsWith("/stats")
          ? 3
          : 0;
}
function Glyph({
  x,
  at,
  width,
  name,
}: {
  x: MotionValue<number>;
  at: number;
  width: number;
  name: string;
}) {
  const scale = useTransform(x, [at - width, at, at + width], [1, 1.12, 1]);
  return (
    <motion.span style={{ scale }}>
      <Icon name={name} size={21} />
    </motion.span>
  );
}
export default function LiquidTabs() {
  const items = useTabs();
  const count = items.length;
  const raw = tabIndex(useLocation().pathname);
  const index = raw < count ? raw : 0;
  const nav = useNavigate();
  const track = useRef<HTMLDivElement>(null);
  const gesture = useRef<{
    id: number;
    x: number;
    y: number;
    axis: "waiting" | "x" | "y";
    last: number;
  } | null>(null);
  const blockClick = useRef(false);
  const [width, setWidth] = useState(80);
  const [hover, setHover] = useState<number | null>(null);
  const target = useMotionValue(0);
  const eased = useSpring(target, spring);
  const systemReduced = useReducedMotion();
  const pref = usePreferences();
  const reduced = !!systemReduced || !pref.motion;
  const x = reduced ? target : eased;
  const stretch = useSpring(1, spring);
  useLayoutEffect(() => {
    const el = track.current!;
    const update = () => setWidth(el.clientWidth / count);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [count]);
  useLayoutEffect(() => {
    target.set(index * width);
  }, [index, width, target]);
  function select(i: number) {
    if (window.location.pathname !== items[i][0]) {
      if (!mayLeave()) return;
      haptic();
      nav(items[i][0]);
    }
  }
  function relative(e: PointerEvent) {
    return Math.max(
      0,
      Math.min(
        (count - 1) * width,
        e.clientX - track.current!.getBoundingClientRect().left - width / 2,
      ),
    );
  }
  function reset() {
    gesture.current = null;
    setHover(null);
    stretch.set(1);
    target.set(index * width);
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    const g = gesture.current;
    if (!g || g.id !== e.pointerId || g.axis === "y") return;
    const dx = e.clientX - g.x,
      dy = e.clientY - g.y;
    if (g.axis === "waiting") {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 7) return;
      g.axis = Math.abs(dx) > Math.abs(dy) * 1.2 ? "x" : "y";
      blockClick.current = true;
      if (g.axis === "y") return;
      e.currentTarget.setPointerCapture(e.pointerId);
    }
    const offset = relative(e);
    const i = nearest(offset, width, count);
    target.set(offset);
    stretch.set(1 + Math.min(0.11, Math.abs(e.clientX - g.last) / 250));
    g.last = e.clientX;
    if (i !== hover) {
      setHover(i);
      if (i !== index) haptic();
    }
  }
  return (
    <nav
      className="glass-nav"
      aria-label="Основная навигация"
      data-count={count}
      data-role={count === 5 ? items[4][1] : undefined}
    >
      <div
        className="glass-track"
        ref={track}
        data-dragging={hover !== null}
        onDragStart={(e) => e.preventDefault()}
        onPointerDown={(e) => {
          if (!e.isPrimary || e.button !== 0) return;
          blockClick.current = false;
          gesture.current = {
            id: e.pointerId,
            x: e.clientX,
            y: e.clientY,
            axis: "waiting",
            last: e.clientX,
          };
        }}
        onPointerMove={move}
        onPointerCancel={() => {
          blockClick.current = true;
          reset();
        }}
        onLostPointerCapture={() => {
          if (gesture.current?.axis === "x") reset();
        }}
        onPointerUp={(e) => {
          if (gesture.current?.id !== e.pointerId) return;
          const dragging = gesture.current.axis === "x";
          const next = nearest(relative(e), width, count);
          reset();
          if (dragging) {
            select(next);
            target.set(next * width);
          }
        }}
        onClickCapture={(e) => {
          if (blockClick.current && e.detail !== 0) {
            e.preventDefault();
            e.stopPropagation();
            blockClick.current = false;
          }
        }}
        onKeyDown={(e) => {
          const i = Number(
            (e.target as HTMLElement).closest("a")?.dataset.i ?? index,
          );
          const next = (
            {
              ArrowRight: (i + 1) % count,
              ArrowLeft: (i + count - 1) % count,
              Home: 0,
              End: count - 1,
            } as Record<string, number>
          )[e.key];
          if (next !== undefined) {
            e.preventDefault();
            track.current?.querySelectorAll("a")[next].focus();
            select(next);
          }
        }}
      >
        <motion.div
          aria-hidden="true"
          className="glass-lens"
          style={{ width, x, scaleX: reduced ? 1 : stretch }}
        />
        {items.map(([path, title, icon], i) => (
          <Link
            key={path}
            to={path}
            data-i={i}
            draggable={false}
            className={(hover ?? index) === i ? "lit" : ""}
            aria-current={index === i ? "page" : undefined}
            onClick={(e) => {
              if (!e.metaKey && !e.ctrlKey) {
                e.preventDefault();
                select(i);
              }
            }}
          >
            <Glyph x={x} at={i * width} width={width} name={icon} />
            {title}
          </Link>
        ))}
      </div>
    </nav>
  );
}
