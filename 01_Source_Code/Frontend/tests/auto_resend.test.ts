import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "../src/lib/api.ts";
import { isConnectionError } from "../src/lib/autoResend.ts";

test("only an unanswered request is sent again by itself", () => {
  assert.equal(isConnectionError(new TypeError("Failed to fetch")), true);
  assert.equal(isConnectionError(new ApiError(503, "Unavailable")), true);
  assert.equal(isConnectionError(new ApiError(422, "Invalid place")), false);
  assert.equal(isConnectionError(new ApiError(401, "Signed out")), false);
});
