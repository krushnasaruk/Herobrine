import assert from "node:assert/strict";
import test from "node:test";
import { afterSignIn, homeFor } from "../src/lib/roles.ts";

test("every role starts on a page it may open", () => {
  assert.equal(homeFor("student"), "/track");
  assert.equal(homeFor("officer"), "/dashboard");
  assert.equal(homeFor("supervisor"), "/dashboard");
  assert.equal(homeFor("admin"), "/dashboard/admin");
  assert.equal(homeFor("collector"), "/dashboard/district");
  assert.equal(homeFor("authority_head"), "/dashboard/district");
});

test("sign-in returns to the asked page only inside this website", () => {
  const next = (path: string) => `?next=${encodeURIComponent(path)}`;
  assert.equal(afterSignIn("student", next("/track/HF-2026-1A2B3C4D")), "/track/HF-2026-1A2B3C4D");
  assert.equal(afterSignIn("officer", next("/dashboard/complaints")), "/dashboard/complaints");
  for (const bad of ["https://evil.example", "//evil.example", "/track/../login", "/\\evil.example", "javascript:x", "/api"]) {
    assert.equal(afterSignIn("student", next(bad)), "/track", bad);
  }
  assert.equal(afterSignIn("student", next("/dashboard/admin")), "/track");
  assert.equal(afterSignIn("admin", next("/track/new")), "/dashboard/admin");
  assert.equal(afterSignIn("admin", ""), "/dashboard/admin");
});
