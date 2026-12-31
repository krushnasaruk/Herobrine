import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { CITIZEN_TEXT } from "../src/lib/citizenText.ts";
import { homeFor, isSenior, STAFF_ROLES } from "../src/lib/roles.ts";
import { placesFor, worksForChoices, type AreaChoice, type StaffAccounts } from "../src/lib/staffAccounts.ts";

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

test("each level above the officer has a team page with only its own controls", () => {
  const appShell = readFileSync(join(src, "components", "AppShell.tsx"), "utf8");
  for (const nav of ["SUPERVISOR_NAV", "SENIOR_NAV"]) {
    assert.match(appShell.match(new RegExp(`const ${nav} = \\[([\\s\\S]*?)\\];`))?.[1] ?? "", /\/dashboard\/team/);
  }
  const desk = readFileSync(join(src, "components", "CaseDesk.tsx"), "utf8");
  assert.match(desk, /role !== "collector" && !solved && !inQueue && \(\s*<Disclosure title="Give to an officer"/);
  assert.match(desk, /inQueue && role === "authority_head"/);
  assert.match(desk, /role === "collector" && item\.sensitive/);
});

test("a case that may only be read shows no controls", () => {
  const page = readFileSync(join(src, "app/dashboard/complaints/[complaintId]/page.tsx"), "utf8");
  assert.match(page, /const readOnly = detail\?\.can_manage === false && session\?\.role !== "admin";/);
  assert.match(page, /\{readOnly \? \([\s\S]{0,220}its area is not confirmed/);
  assert.match(page, /canUpload=\{!finished && !readOnly\}/);
  assert.match(page, /\{canAct && <Disclosure title="Create a task yourself"><form/);
  assert.match(page, /<SharedWork [^>]*readOnly=\{!canAct\}/);
  assert.match(page, /\{canAct && session\?\.role === "supervisor" && !finished && !confirmed && \(\s*<SplitWork/);
  assert.match(page, /\{canAct && \(<section>\s*<SectionTitle>Other actions/);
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

test("staff accounts are open to every level that has one below it", () => {
  const appShell = readFileSync(join(src, "components", "AppShell.tsx"), "utf8");
  const nav = (name: string) => appShell.match(new RegExp(`const ${name} = \\[([\\s\\S]*?)\\];`))?.[1] ?? "";
  for (const name of ["ADMIN_NAV", "SENIOR_NAV", "SUPERVISOR_NAV"]) assert.match(nav(name), /ACCOUNTS/, name);
  assert.doesNotMatch(nav("OFFICER_NAV"), /ACCOUNTS/);
});

test("the prototype list offers the five levels and no department", () => {
  assert.deepEqual([...STAFF_ROLES], ["officer", "supervisor", "authority_head", "collector", "admin"]);
  for (const file of ["AppShell.tsx", "StaffSignIn.tsx"]) {
    const code = readFileSync(join(src, "components", file), "utf8");
    assert.match(code, /STAFF_ROLES\.map/, file);
    assert.doesNotMatch(code, /Dept|department_code: value/, file);
  }
});

test("an officer's place depends on who they work for and on the chosen taluka or town", () => {
  const area = (unit_id: string, unit_type: string, parent_id: string): AreaChoice => ({
    unit_id,
    name: unit_id,
    unit_type,
    parent_id,
    roles: unit_type === "taluka" ? ["local_supervisor"] : ["local_officer"],
  });
  const areas = [
    area("loha", "taluka", "district"),
    area("gp", "gram_panchayat", "loha"),
    area("village", "village", "gp"),
    area("other", "village", "umri"),
    area("town", "urban_local_body", "district"),
    area("zone", "municipal_zone", "town"),
    area("ward", "ward", "zone"),
  ];
  const ids = (list: AreaChoice[]) => list.map((item) => item.unit_id);
  assert.deepEqual(ids(placesFor(areas, "local_officer", "gram_panchayat", "loha")), ["gp", "village"]);
  assert.deepEqual(ids(placesFor(areas, "local_officer", "municipal", "town")), ["zone", "ward"]);
  assert.deepEqual(ids(placesFor(areas, "local_supervisor")), ["loha"]);

  const data = (list: AreaChoice[]): StaffAccounts => ({ roles: ["local_officer"], areas: list, parents: [], accounts: [] });
  assert.deepEqual(worksForChoices(data(areas)), ["gram_panchayat", "municipal"]);
  assert.deepEqual(worksForChoices(data(areas.slice(5))), ["municipal"]);
  assert.deepEqual(
    worksForChoices({
      ...data([]),
      parents: [{ unit_id: "loha", name: "Loha", unit_type: "taluka", adds: "gram_panchayat" }],
    }),
    ["gram_panchayat"],
  );
});
