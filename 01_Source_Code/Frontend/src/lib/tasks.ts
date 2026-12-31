import type { WorkOrderItem } from "./types.ts";

export type TaskStage = "stopped" | "waits" | "ready" | "working" | "done" | "cancelled";

/** Where a department's part of a case stands, in the words that the pages use. */
export function taskStage(order: Pick<WorkOrderItem, "status" | "task_state">): TaskStage {
  const status = order.task_state?.status ?? order.status;
  if (status === "completed") return "done";
  if (status === "cancelled") return "cancelled";
  if (order.task_state?.transfer_frozen) return "stopped";
  if (status === "blocked") return "waits";
  return status === "in_progress" ? "working" : "ready";
}

/** Steps in the order in which they can be done: a task comes after everything it waits for. */
export function inWorkOrder<T extends Pick<WorkOrderItem, "work_order_id" | "task_state" | "created_at">>(
  orders: readonly T[],
): T[] {
  const left = [...orders].sort((a, b) => a.created_at.localeCompare(b.created_at));
  const sorted: T[] = [];
  while (left.length > 0) {
    const waiting = new Set(left.map((o) => o.work_order_id));
    const next = left.findIndex((o) => !(o.task_state?.blocked_by ?? []).some((id) => waiting.has(id)));
    sorted.push(...left.splice(Math.max(next, 0), 1));
  }
  return sorted;
}
