import type { WorkspaceCase } from "./types.ts";

export type Stage = "start" | "progress" | "check" | "citizen" | "solved";

export const STAGES: ReadonlyArray<readonly [Stage, string]> = [
  ["start", "To start"],
  ["progress", "In progress"],
  ["check", "Waiting for a check"],
  ["citizen", "With the citizen"],
  ["solved", "Solved"],
];

/** Where a case is in the officer's work. */
export function stageOf(c: Pick<WorkspaceCase, "status" | "assigned_officer_id" | "review">): Stage {
  if (["resolved", "closed", "rejected"].includes(c.status)) return "solved";
  if (["resolution_proposed", "clarification_requested"].includes(c.status)) return "citizen";
  if (c.review === "pending") return "check";
  // Reopened means that the citizen said no, so the work starts again.
  if (c.status !== "under_review" || !c.assigned_officer_id) return "start";
  return "progress";
}
