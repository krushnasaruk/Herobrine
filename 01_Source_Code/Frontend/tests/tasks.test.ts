import assert from "node:assert/strict";
import test from "node:test";
import { inWorkOrder, taskStage } from "../src/lib/tasks.ts";
import type { WorkOrderItem } from "../src/lib/types.ts";

function order(id: string, created: string, blockedBy: string[] = [], state: Record<string, unknown> = {}) {
  return {
    work_order_id: id,
    created_at: created,
    status: "dispatched",
    task_state: { status: blockedBy.length ? "blocked" : "pending", blocked_by: blockedBy, ...state },
  } as unknown as WorkOrderItem;
}

test("a task is listed after everything it waits for", () => {
  const road = order("road", "2026-01-01", ["pipe"]);
  const pipe = order("pipe", "2026-01-02", ["gone"]);
  assert.deepEqual(inWorkOrder([road, pipe]).map((o) => o.work_order_id), ["pipe", "road"]);
  // A broken circle must not hang the page.
  assert.equal(inWorkOrder([order("a", "1", ["b"]), order("b", "2", ["a"])]).length, 2);
});

test("a stopped task is shown as stopped until it is finished", () => {
  assert.equal(taskStage(order("a", "1", ["b"])), "waits");
  assert.equal(taskStage(order("a", "1", [], { transfer_frozen: true })), "stopped");
  assert.equal(taskStage(order("a", "1", [], { transfer_frozen: true, status: "completed" })), "done");
  assert.equal(taskStage(order("a", "1")), "ready");
});
