import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { EXAMPLE_AUDIT, AUDIT_ACTION } from "../src/lib/audit-example.ts";
import { criticalCases, mattersOf, percent, shade, splitAreas, TALUKA_GRID } from "../src/lib/collector.ts";

const src = join(import.meta.dirname, "..", "src");
const item = (complaint_id: string, change = {}) => ({
  complaint_id,
  owner_id: "OFFICER-1" as string | null,
  level: 0,
  due_at: null as string | null,
  late: false,
  sensitive: false,
  dispute_count: 0,
  ...change,
});

test("a case is listed once, the most serious first, and routine cases are left out", () => {
  const help = item("A", { level: 3, owner_id: null, late: true });
  const sensitive = item("B", { sensitive: true });
  const lateSoon = item("C", { late: true, due_at: "2026-12-01T00:00:00Z" });
  const lateNew = item("D", { late: true, due_at: "2026-12-20T00:00:00Z" });
  // Waits for a supervisor's check only. The server does not let a collector open it.
  const routine = item("E");
  const found = criticalCases([lateNew, routine, lateSoon], [help, lateSoon], [sensitive]);
  assert.deepEqual(found.map((c) => c.complaint_id), ["A", "B", "C", "D"]);
});

test("a case taken from the help queue counts as moved up, not as waiting for help", () => {
  assert.deepEqual(mattersOf(item("A", { level: 3 })), ["raised"]);
  assert.deepEqual(mattersOf(item("A", { level: 3, owner_id: null })), ["help"]);
  assert.deepEqual(mattersOf(item("A", { dispute_count: 1 })), []);
});

test("all 16 talukas are shown and no area of the server is lost", () => {
  const counts = { total: 4, open: 3, late: 1, escalated: 0 };
  const areas = ["Loha Taluka", "Sample Town", "Area not named"].map((name) => ({ name, ...counts }));
  const { talukas, others } = splitAreas(areas);
  assert.equal(talukas.length, 16);
  assert.equal(talukas.find((t) => t.name === "Loha")?.open, 3);
  assert.equal(talukas.find((t) => t.name === "Mahur")?.total, 0);
  assert.deepEqual(others.map((t) => t.name), ["Sample Town", "Area not named"]);
});

test("the map has the same talukas as the hierarchy, each in its own cell", () => {
  const seed = readFileSync(join(src, "..", "..", "Other_Files", "scripts", "seed_nanded_hierarchy.py"), "utf8");
  const names = [...(seed.match(/NANDED_TALUKAS[^(]*\(([\s\S]*?)\n\)/)?.[1] ?? "").matchAll(/"(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(TALUKA_GRID.map((t) => t.name).sort(), names.sort());
  assert.equal(new Set(TALUKA_GRID.map((t) => `${t.row}-${t.column}`)).size, 16);
});

test("shares and shades handle zero", () => {
  assert.equal(percent(0, 0), null);
  assert.equal(percent(1, 3), 33);
  assert.deepEqual([shade(0, 0), shade(0, 9), shade(1, 9), shade(5, 9), shade(9, 9)], [0, 0, 1, 2, 3]);
});

test("the example audit is labelled, uses no real case number and only known actions", () => {
  assert.ok(EXAMPLE_AUDIT.every((row) => !row.complaint_id || row.complaint_id.startsWith("EXAMPLE-")));
  assert.ok(EXAMPLE_AUDIT.every((row) => row.action in AUDIT_ACTION));
  assert.match(readFileSync(join(src, "app", "dashboard", "audit", "page.tsx"), "utf8"), /not connected yet/);
});

test("the new pages are for the collector only", () => {
  for (const page of ["critical", "talukas", "audit"]) {
    assert.match(
      readFileSync(join(src, "app", "dashboard", page, "page.tsx"), "utf8"),
      /allowedRoles=\{\["collector"\]\}/,
    );
  }
});
