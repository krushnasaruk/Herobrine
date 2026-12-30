import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { CITIZEN_TEXT } from "../src/lib/citizenText.ts";
import { homeFor, isSenior } from "../src/lib/roles.ts";

const src = join(import.meta.dirname, "..", "src");

test("system admin navigation and home path stay separated from grievance workflows", () => {
  assert.equal(homeFor("admin"), "/dashboard/admin");
  assert.equal(isSenior("admin"), false);
  const appShell = readFileSync(join(src, "components", "AppShell.tsx"), "utf8");
  const adminNavMatch = appShell.match(/const ADMIN_NAV = \[([\s\S]*?)\];/);
  assert.ok(adminNavMatch, "ADMIN_NAV definition must exist");
  assert.doesNotMatch(adminNavMatch[1], /\/dashboard\/workspace/);
  assert.doesNotMatch(adminNavMatch[1], /\/dashboard\/district/);
  assert.doesNotMatch(adminNavMatch[1], /\/dashboard\/complaints/);
  assert.match(adminNavMatch[1], /\/dashboard\/admin/);
});

test("completion photo and citizen confirmation labels have EN/MR/HI translations", () => {
  for (const label of [
    "Completion photo",
    "Repair reported · awaiting citizen confirmation",
    "Reopened after citizen dispute",
  ]) {
    const entry = CITIZEN_TEXT[label];
    assert.ok(entry?.mr, `${label} missing Marathi`);
    assert.ok(entry?.hi, `${label} missing Hindi`);
  }
});
