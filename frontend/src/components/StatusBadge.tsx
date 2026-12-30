import React from "react";
import {
  CheckCircle2,
  CircleDashed,
  CircleHelp,
  Clock3,
  type LucideIcon,
  RotateCcw,
  TriangleAlert,
  Wrench,
} from "lucide-react";
import { STAFF_STATUS, humanize } from "@/lib/format";

const STATUS_ICON: Record<string, LucideIcon> = {
  awaiting_review: CircleDashed,
  under_review: Clock3,
  clarification_requested: CircleHelp,
  resolution_proposed: Wrench,
  resolved: CheckCircle2,
  closed: CheckCircle2,
  reopened: RotateCcw,
};

/** Green is finished, amber waits for someone, red went wrong, blue is moving. */
const STATUS_TONE: Record<string, string> = {
  awaiting_review: "text-warn",
  clarification_requested: "text-warn",
  awaiting_citizen_clarification: "text-warn",
  resolved: "text-ok",
  closed: "text-ok",
  reopened: "text-danger",
  escalated: "text-danger",
};

export function StatusBadge({ value }: { value: string }) {
  const Icon = STATUS_ICON[value] ?? CircleDashed;
  return (
    <span className="inline-flex items-center gap-1.5 font-medium whitespace-nowrap">
      <Icon aria-hidden className={`size-4 shrink-0 ${STATUS_TONE[value] ?? "text-brand"}`} />
      {STAFF_STATUS[value] ?? humanize(value)}
    </span>
  );
}

export function RiskBadge({ value }: { value: string | null | undefined }) {
  if (!value || value === "insufficient_evidence" || value === "unknown") {
    return <span className="text-iron">Not enough data</span>;
  }
  const serious = value === "high" || value === "critical";
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap ${serious ? "font-semibold text-danger" : ""}`}
    >
      {serious && <TriangleAlert aria-hidden className="size-4 shrink-0" />}
      {humanize(value)}
    </span>
  );
}
