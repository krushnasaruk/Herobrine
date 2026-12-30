import React from "react";
import Link from "next/link";
import { CheckCircle2, ChevronDown, TriangleAlert } from "lucide-react";

export function Notice({
  tone,
  children,
  onRetry,
}: {
  tone: "error" | "success";
  children: React.ReactNode;
  onRetry?: () => void;
}) {
  const error = tone === "error";
  const Icon = error ? TriangleAlert : CheckCircle2;
  return (
    <div
      role={error ? "alert" : "status"}
      className={`flex flex-wrap items-center gap-x-4 gap-y-3 rounded-panel border bg-white px-4 py-3 text-[15px] leading-6 ${
        error ? "border-danger/40 text-danger" : "border-ok/40 text-ok"
      }`}
    >
      <Icon aria-hidden className="size-5 shrink-0" />
      <span className="min-w-0 flex-1">{children}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn btn-ghost">
          Try again
        </button>
      )}
    </div>
  );
}

/** A label, optional hint and one control. The control must carry the same id. */
export function Field({
  id,
  label,
  hint,
  children,
  className = "",
}: {
  id: string;
  label: string;
  hint?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-[14px] font-medium">
        {label}
        {hint && <span className="mt-0.5 block text-[14px] font-normal text-iron">{hint}</span>}
      </label>
      {children}
    </div>
  );
}

export interface KpiItem {
  label: string;
  value: string | number;
  /** What the figure counts, so nobody has to guess. */
  note: string;
  alarm?: boolean;
  link?: { href: string; label: string };
}

const KPI_GRID =
  "grid grid-cols-2 gap-y-8 md:grid-cols-3 xl:grid-flow-col xl:auto-cols-fr xl:grid-cols-none";

/** Large figures separated by hairlines and space, never by coloured boxes. */
export function KpiRow({ items, label }: { items: KpiItem[]; label: string }) {
  return (
    <section aria-label={label} className={KPI_GRID}>
      {items.map((item) => (
        <div
          key={item.label}
          className="flex min-w-0 flex-col items-start border-l border-brand-100 pr-4 pl-4 md:pl-5 xl:first:border-l-0 xl:first:pl-0"
        >
          <h2 className="text-[14px] leading-5 font-medium text-iron">{item.label}</h2>
          <p
            className={`mt-2 font-semibold tracking-[-0.04em] ${
              String(item.value).length > 7
                ? "text-[26px] leading-[44px] md:text-[32px] md:leading-[56px]"
                : "text-[40px] leading-[44px] md:text-[56px] md:leading-[56px]"
            } ${item.alarm ? "text-danger" : ""}`}
          >
            {item.value}
          </p>
          <p className="mt-2 max-w-[30ch] text-[13px] leading-[18px] text-iron">{item.note}</p>
          {item.link && (
            <Link href={item.link.href} className="text-link mt-1 py-1 text-[13px] font-medium">
              {item.link.label}
            </Link>
          )}
        </div>
      ))}
    </section>
  );
}

export function KpiSkeleton({ count }: { count: number }) {
  return (
    <div className={`${KPI_GRID} gap-x-5`} role="status" aria-label="Loading figures">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skeleton h-28" />
      ))}
    </div>
  );
}
export function ListSkeleton({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-4">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton h-14" />
      ))}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
      <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">{children}</h2>
      {action}
    </div>
  );
}

/** A bordered block on the canvas. Do not put one panel inside another. */
export function Panel({
  title,
  note,
  action,
  children,
  id,
  className = "",
}: {
  title: string;
  /** What the content covers: period, source or limits. */
  note?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  id?: string;
  className?: string;
}) {
  return (
    <section id={id} className={`panel ${id ? "scroll-mt-24" : ""} ${className}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 className="text-[17px] leading-6 font-semibold tracking-[-0.015em]">{title}</h2>
        {action && <div className="text-[14px]">{action}</div>}
      </div>
      {note && <p className="mt-0.5 max-w-[70ch] text-[13px] leading-[18px] text-iron">{note}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

/** One choice out of a few, shown as pills. */
export function PillGroup<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: ReadonlyArray<readonly [T, string]>;
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex max-w-full gap-1 self-start overflow-x-auto rounded-full border border-brand-100 bg-white p-1"
    >
      {options.map(([key, name]) => (
        <button
          key={key}
          type="button"
          aria-pressed={key === value}
          onClick={() => onChange(key)}
          className="pill"
        >
          {name}
        </button>
      ))}
    </div>
  );
}

export function Disclosure({
  title,
  children,
  open,
  group,
}: {
  title: string;
  children: React.ReactNode;
  open?: boolean;
  /** Disclosures sharing a group close each other. */
  group?: string;
}) {
  return (
    <details className="disclosure" open={open} name={group}>
      <summary>
        {title}
        <ChevronDown aria-hidden className="chevron size-4 text-iron" />
      </summary>
      <div className="pb-6">{children}</div>
    </details>
  );
}

export function Facts({ items }: { items: Array<[string, React.ReactNode]> }) {
  return (
    <dl className="flex flex-wrap gap-x-10 gap-y-5">
      {items.map(([term, value]) => (
        <div key={term}>
          <dt className="text-[13px] text-iron">{term}</dt>
          <dd className="mt-0.5 text-[16px] leading-6 font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
