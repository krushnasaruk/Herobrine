import assert from "node:assert/strict";
import test from "node:test";
import {
  isLegacyRole,
  LEGACY_TO_CANONICAL_ROLE,
  normalizeRole,
  type CanonicalRole,
} from "../src/lib/types.ts";

test("all six canonical roles normalize idempotently", () => {
  const canonicalRoles: CanonicalRole[] = [
    "citizen",
    "local_officer",
    "local_supervisor",
    "authority_head",
    "collector",
    "system_admin",
  ];
  for (const role of canonicalRoles) {
    assert.equal(normalizeRole(role), role);
    assert.equal(normalizeRole(`  ${role.toUpperCase()}  `), role);
  }
});

test("legacy roles normalize to canonical roles and pass isLegacyRole", () => {
  assert.equal(LEGACY_TO_CANONICAL_ROLE.student, "citizen");
  assert.equal(LEGACY_TO_CANONICAL_ROLE.officer, "local_officer");
  assert.equal(LEGACY_TO_CANONICAL_ROLE.supervisor, "local_supervisor");
  assert.equal(LEGACY_TO_CANONICAL_ROLE.admin, "system_admin");

  assert.equal(normalizeRole("student"), "citizen");
  assert.equal(normalizeRole("officer"), "local_officer");
  assert.equal(normalizeRole("supervisor"), "local_supervisor");
  assert.equal(normalizeRole("admin"), "system_admin");
  assert.equal(normalizeRole("  STUDENT "), "citizen");

  assert.equal(isLegacyRole("student"), true);
  assert.equal(isLegacyRole("officer"), true);
  assert.equal(isLegacyRole("supervisor"), true);
  assert.equal(isLegacyRole("admin"), true);
  assert.equal(isLegacyRole("authority_head"), false);
  assert.equal(isLegacyRole("collector"), false);
});

test("unknown or invalid role values return null", () => {
  for (const invalid of [
    "",
    "   ",
    "unknown",
    "superadmin",
    "ai_system",
    "warden",
    "constructor",
    "toString",
    "__proto__",
  ]) {
    assert.equal(normalizeRole(invalid), null);
    assert.equal(isLegacyRole(invalid), false);
  }
});
