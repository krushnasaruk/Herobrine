import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { CITIZEN_TEXT } from "../src/lib/citizenText.ts";
import { CITIZEN_STEPS, citizenProgress } from "../src/lib/format.ts";

const src = join(import.meta.dirname, "..", "src");

function pages(folder: string): string[] {
  return readdirSync(join(src, folder), { recursive: true, encoding: "utf8" })
    .filter((name) => name.endsWith(".tsx"))
    .map((name) => join(src, folder, name));
}

test("every text of the citizen pages exists in Marathi and Hindi", () => {
  const missing = new Set<string>();
  for (const file of [...pages("app/track"), ...pages("components"), join(src, "app/login/page.tsx")]) {
    const code = readFileSync(file, "utf8");
    if (!code.includes("useCitizenLanguage")) continue;
    for (const [, text] of code.matchAll(/\bt\(\s*"((?:[^"\\]|\\.)*)"/g)) {
      if (!CITIZEN_TEXT[JSON.parse(`"${text}"`)]) missing.add(text);
    }
  }
  assert.deepEqual([...missing], []);
});

test("every status a citizen can see is translated", () => {
  const statuses = [
    "submitted", "awaiting_review", "under_review", "clarification_requested", "resolution_proposed",
    "fix_confirmed", "resolved", "closed", "reopened",
  ];
  const texts = statuses.flatMap((status) => [citizenProgress(status).label, citizenProgress(status).next]);
  for (const text of [...CITIZEN_STEPS, ...texts]) assert.ok(CITIZEN_TEXT[text], text);
});

test("a translation keeps the place of its value", () => {
  for (const [english, text] of Object.entries(CITIZEN_TEXT)) {
    const slots = english.split("{}").length;
    assert.equal(text?.mr.split("{}").length, slots, english);
    assert.equal(text?.hi.split("{}").length, slots, english);
  }
});
