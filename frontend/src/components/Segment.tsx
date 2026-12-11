import { useRef, useState } from "react";
import * as motion from "motion/react-m";
import { spring } from "./ui";
export default function Segment<T extends string>({
  value,
  options,
  change,
  label,
}: {
  value: T;
  options: ReadonlyArray<readonly [T, string]>;
  change: (v: T) => void;
  label: string;
}) {
  const gesture = useRef<{
    id: number;
    x: number;
    y: number;
    axis: "x" | "y" | null;
  } | null>(null);
  const block = useRef(false);
  const [fraction, set] = useState<number | null>(null);
  const index = options.findIndex(([v]) => v === value);
  function reset() {
    gesture.current = null;
    set(null);
  }
  return (
    <div
      className="segmented"
      role="group"
      aria-label={label}
      onPointerDown={(e) => {
        if (!e.isPrimary || e.button !== 0) return;
        block.current = false;
        gesture.current = {
          id: e.pointerId,
          x: e.clientX,
          y: e.clientY,
          axis: null,
        };
      }}
      onPointerMove={(e) => {
        const g = gesture.current;
        if (!g || g.id !== e.pointerId) return;
        const dx = e.clientX - g.x,
          dy = e.clientY - g.y;
        if (g.axis === null) {
          if (Math.max(Math.abs(dx), Math.abs(dy)) < 7) return;
          block.current = true;
          g.axis = Math.abs(dx) > Math.abs(dy) * 1.2 ? "x" : "y";
          if (g.axis === "x") e.currentTarget.setPointerCapture(e.pointerId);
        }
        if (g.axis === "x") {
          const box = e.currentTarget.getBoundingClientRect();
          set(
            Math.max(
              0,
              Math.min(
                options.length - 1,
                ((e.clientX - box.left - 3) / (box.width - 6)) *
                  options.length -
                  0.5,
              ),
            ),
          );
        }
      }}
      onPointerUp={() => {
        if (gesture.current?.axis === "x" && fraction !== null)
          change(options[Math.round(fraction)][0]);
        reset();
      }}
      onPointerCancel={() => {
        block.current = true;
        reset();
      }}
      onLostPointerCapture={reset}
      onClickCapture={(e) => {
        if (block.current && e.detail) {
          e.preventDefault();
          e.stopPropagation();
          block.current = false;
        }
      }}
    >
      <div className="seg-rail" aria-hidden="true">
        <motion.span
          className="seg-lens"
          style={{ width: 100 / options.length + "%" }}
          animate={{ x: (fraction ?? index) * 100 + "%" }}
          initial={false}
          transition={fraction === null ? spring : { duration: 0 }}
        />
      </div>
      {options.map(([v, l]) => (
        <button key={v} aria-pressed={v === value} onClick={() => change(v)}>
          {l}
        </button>
      ))}
    </div>
  );
}
