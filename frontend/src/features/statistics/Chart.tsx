import * as motion from "motion/react-m";
import { useState } from "react";

import type { Point } from "../../api/contracts";
import { pct } from "../../components/ui";
export default function Chart({ points }: { points: Point[] }) {
  const plotted = points
    .map((p, i) => ({ i, v: p.accuracy_percent }))
    .filter((p): p is { i: number; v: number } => p.v !== null);
  const [selected, set] = useState<number | null>(null);
  const i = Math.max(
    0,
    Math.min(points.length - 1, selected ?? plotted.at(-1)?.i ?? 0),
  );
  const chosen = points[i];
  const x = (n: number) => 10 + (n / Math.max(1, points.length - 1)) * 280;
  const y = (n: number) => 90 - 0.8 * n;
  return (
    <div className="chartbox">
      {plotted.length ? (
        <>
          <svg
            role="img"
            aria-label="Точность ответов за период"
            viewBox="0 0 300 102"
            onPointerDown={(e) => {
              if (e.pointerType === "touch") {
                const box = e.currentTarget.getBoundingClientRect();
                set(
                  Math.round(
                    ((((e.clientX - box.left) / box.width) * 300 - 10) / 280) *
                      (points.length - 1),
                  ),
                );
              }
            }}
            onPointerMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              set(
                Math.round(
                  ((((e.clientX - r.left) / r.width) * 300 - 10) / 280) *
                    (points.length - 1),
                ),
              );
            }}
          >
            <g stroke="var(--rule)" strokeDasharray="2 4">
              {[0, 50, 100].map((n) => (
                <path key={n} d={"M10 " + y(n) + " h280"} />
              ))}
            </g>
            <motion.polyline
              points={plotted.map((p) => x(p.i) + "," + y(p.v)).join(" ")}
              fill="none"
              stroke="var(--link)"
              strokeWidth="2.4"
              strokeLinejoin="round"
              initial={{ opacity: 0.5 }}
              animate={{ opacity: 1 }}
            />
            {plotted.map((p) => (
              <circle
                key={p.i}
                cx={x(p.i)}
                cy={y(p.v)}
                r={p.i === i ? 4 : 2}
                fill="var(--link)"
              />
            ))}
          </svg>
          <label className="chart-picker">
            <span>
              {chosen?.from_date} · {pct(chosen?.accuracy_percent)}
            </span>
            <input
              type="range"
              min="0"
              max={points.length - 1}
              value={i}
              onChange={(e) => set(+e.target.value)}
              aria-label="Дата на графике"
            />
          </label>
        </>
      ) : (
        <p>За этот период оценённых ответов пока нет.</p>
      )}
    </div>
  );
}
