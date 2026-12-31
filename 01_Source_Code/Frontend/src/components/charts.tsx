"use client";

import React, { useEffect, useRef, useState } from "react";

/* Charts use one blue for the figure that matters and greys for the rest.
   Every value a tooltip shows can also be read without it. */

export interface DayPoint {
  /** Start of the day or week, in local time. */
  date: Date;
  value: number;
}

const HEIGHT = 268;
const PAD = { top: 16, right: 14, bottom: 28, left: 34 };

const shortDay = (date: Date) => date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** A whole-number top for the axis, so ticks never read 0.5 complaints. */
function axisStep(max: number): number {
  const rough = Math.max(1, max / 4);
  const power = 10 ** Math.floor(Math.log10(rough));
  return ([1, 2, 5, 10].find((m) => m * power >= rough) ?? 10) * power;
}

/** One line over time. Move the pointer, or use the arrow keys, to read a day. */
export function LineChart({ points, unit, label }: { points: DayPoint[]; unit: string; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const step = axisStep(Math.max(1, ...points.map((p) => p.value)));
  const top = step * Math.max(1, Math.ceil(Math.max(1, ...points.map((p) => p.value)) / step));
  const plotWidth = Math.max(1, width - PAD.left - PAD.right);
  const plotHeight = HEIGHT - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (points.length < 2 ? plotWidth / 2 : (i / (points.length - 1)) * plotWidth);
  const y = (value: number) => PAD.top + plotHeight * (1 - value / top);
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.value).toFixed(1)}`).join("");
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plotWidth / 84))));
  const shown = active === null ? null : points[active];
  const total = points.reduce((sum, p) => sum + p.value, 0);

  const move = (change: number) =>
    setActive((now) => Math.min(points.length - 1, Math.max(0, (now ?? points.length - 1) + change)));

  return (
    <div ref={box} className="relative">
      <svg
        width="100%"
        height={HEIGHT}
        role="img"
        tabIndex={0}
        aria-label={`${label}. ${total} ${unit} in total. Use the left and right arrow keys to read each point.`}
        className="block touch-pan-y"
        onPointerMove={(e) => {
          const at = e.clientX - e.currentTarget.getBoundingClientRect().left - PAD.left;
          const i = Math.round((at / plotWidth) * (points.length - 1));
          setActive(Math.min(points.length - 1, Math.max(0, i)));
        }}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            move(e.key === "ArrowLeft" ? -1 : 1);
          }
        }}
      >
        {width > 0 && (
          <>
            {Array.from({ length: top / step + 1 }, (_, i) => i * step).map((tick) => (
              <g key={tick}>
                <line
                  x1={PAD.left}
                  x2={width - PAD.right}
                  y1={y(tick)}
                  y2={y(tick)}
                  className="stroke-brand-100"
                />
                <text x={PAD.left - 10} y={y(tick) + 4} textAnchor="end" fontSize={12} className="fill-iron tabular-nums">
                  {tick}
                </text>
              </g>
            ))}
            {points.map((p, i) =>
              (points.length - 1 - i) % every === 0 ? (
                <text
                  key={p.date.getTime()}
                  x={x(i)}
                  y={HEIGHT - 6}
                  textAnchor={i === points.length - 1 ? "end" : i === 0 ? "start" : "middle"}
                  fontSize={12}
                  className="fill-iron"
                >
                  {shortDay(p.date)}
                </text>
              ) : null,
            )}
            <path
              d={`${line}L${x(points.length - 1)} ${y(0)}L${x(0)} ${y(0)}Z`}
              className="fill-brand"
              opacity={0.07}
            />
            <path d={line} fill="none" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" className="stroke-brand" />
            {active !== null && (
              <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={y(0)} className="stroke-line" />
            )}
            <circle
              cx={x(active ?? points.length - 1)}
              cy={y(points[active ?? points.length - 1].value)}
              r={5}
              strokeWidth={2}
              className="fill-brand stroke-canvas"
            />
          </>
        )}
      </svg>
      {shown && active !== null && (
        <div
          role="status"
          className="pointer-events-none absolute top-0 rounded-control bg-ink px-3 py-2 text-[13px] whitespace-nowrap text-white"
          style={
            x(active) > width / 2 ? { right: width - x(active) + 12 } : { left: x(active) + 12 }
          }
        >
          <span className="font-semibold">
            {shown.value} {unit}
          </span>
          <span className="block text-white/75">{shortDay(shown.date)}</span>
        </div>
      )}
    </div>
  );
}

export interface BarItem {
  key: string;
  label: string;
  value: number;
  /** A short second line, for example "3 overdue". */
  note?: React.ReactNode;
}

/** Horizontal bars, longest first. The first bar is blue, the others grey. */
export function BarList({ items, label }: { items: BarItem[]; label: string }) {
  const max = Math.max(1, ...items.map((item) => item.value));
  return (
    <ul aria-label={label} className="space-y-3.5">
      {items.map((item, i) => (
        <li key={item.key} className="text-[14px] leading-5">
          <div className="flex items-baseline justify-between gap-4">
            <span className="min-w-0">
              {item.label}
              {item.note && <span className="ml-2 text-[13px] text-iron">{item.note}</span>}
            </span>
            <span className="font-semibold tabular-nums">{item.value}</span>
          </div>
          <div aria-hidden className="mt-1.5 h-2">
            <div
              className={`h-full rounded-r-[4px] ${i === 0 ? "bg-brand" : "bg-brand-300"}`}
              style={{ width: `${(item.value / max) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

const RING = 54;
const LENGTH = 2 * Math.PI * RING;

/** One share of a whole. `part` is blue, or red when it is an alarm. The rest is grey. */
export function Donut({
  part,
  whole,
  partLabel,
  restLabel,
  alarm = false,
}: {
  part: number;
  whole: number;
  partLabel: string;
  restLabel: string;
  alarm?: boolean;
}) {
  const share = whole > 0 ? part / whole : 0;
  const text = whole === 0 ? "–" : share > 0 && share < 0.01 ? "<1%" : `${Math.round(share * 100)}%`;
  // A 2px gap keeps the two arcs apart, except when one of them is the full ring.
  const gap = share > 0 && share < 1 ? 2 : 0;
  const arc = Math.max(0, share * LENGTH - gap);
  const rest = Math.max(0, (1 - share) * LENGTH - gap);
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
      <svg
        width={132}
        height={132}
        viewBox="0 0 132 132"
        role="img"
        aria-label={`${partLabel}: ${part} of ${whole}, ${text}`}
        className="shrink-0"
      >
        <g transform="rotate(-90 66 66)" fill="none" strokeWidth={13}>
          {rest > 0 && (
            <circle
              cx={66}
              cy={66}
              r={RING}
              className="stroke-brand-200"
              strokeDasharray={`${rest} ${LENGTH - rest}`}
              strokeDashoffset={-(share * LENGTH)}
            />
          )}
          {arc > 0 && (
            <circle
              cx={66}
              cy={66}
              r={RING}
              className={alarm ? "stroke-danger" : "stroke-brand"}
              strokeDasharray={`${arc} ${LENGTH - arc}`}
            />
          )}
        </g>
        <text x={66} y={75} textAnchor="middle" fontSize={26} fontWeight={600} letterSpacing="-0.02em" className="fill-ink">
          {text}
        </text>
      </svg>
      <dl className="min-w-[120px] space-y-2.5 text-[14px] leading-5">
        {(
          [
            [partLabel, part, alarm ? "bg-danger" : "bg-brand"],
            [restLabel, whole - part, "bg-brand-200"],
          ] as const
        ).map(([name, value, swatch]) => (
          <div key={name} className="flex items-baseline gap-2.5">
            <span aria-hidden className={`size-2.5 shrink-0 rounded-[3px] ${swatch}`} />
            <dt className="text-iron">{name}</dt>
            <dd className="ml-auto pl-3 font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
