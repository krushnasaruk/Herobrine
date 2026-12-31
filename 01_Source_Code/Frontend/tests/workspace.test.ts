import assert from "node:assert/strict";
import test from "node:test";
import { stageOf } from "../src/lib/workspace.ts";

type Case = Parameters<typeof stageOf>[0];
const stage = (status: Case["status"], assigned_officer_id: string | null = "O-1", review: Case["review"] = null) =>
  stageOf({ status, assigned_officer_id, review });

test("each case is in one step of the officer's work", () => {
  assert.equal(stage("awaiting_review", null), "start");
  assert.equal(stage("under_review", null), "start"); // moved here from another department
  assert.equal(stage("reopened", "O-1", "approved"), "start"); // the citizen said no
  assert.equal(stage("under_review"), "progress");
  assert.equal(stage("under_review", "O-1", "changes_requested"), "progress");
  assert.equal(stage("under_review", "O-1", "pending"), "check");
  assert.equal(stage("clarification_requested"), "citizen");
  assert.equal(stage("resolution_proposed", "O-1", "approved"), "citizen");
  assert.equal(stage("resolved"), "solved");
});
