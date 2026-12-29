// Run with `npm test`. Checks starting, restarting and proxying against a fake container.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { test } from "node:test";

registerHooks({
  resolve: (name, context, next) =>
    name === "cloudflare:workers"
      ? {
          url: "data:text/javascript,export class DurableObject { constructor(ctx, env) { this.ctx = ctx; this.env = env; } }",
          shortCircuit: true,
        }
      : next(name, context),
});
const { default: worker, BackendContainer } = await import("../src/index.ts");

function setup({ running = false, storedVersion } = {}) {
  const log = [];
  const storage = new Map(storedVersion ? [["version", storedVersion]] : []);
  const container = {
    running,
    images: { backend: "image" },
    start(options) {
      log.push(["start", options]);
      this.running = true;
    },
    signal(number) {
      log.push(["signal", number]);
      this.running = false;
    },
    async destroy() {
      this.running = false;
    },
    async setInactivityTimeout() {},
    getTcpPort: () => ({
      fetch: async (input) => {
        const request = new Request(input);
        log.push(["request", request.url, request.headers.get("x-forwarded-for")]);
        return new Response("ok");
      },
    }),
  };
  // Real stops happen after signal() returns.
  const signal = container.signal;
  container.signal = function (number) {
    setTimeout(() => signal.call(this, number), 5);
  };
  const env = { VERSION: { id: "v2" }, DATABASE_URL: "secret", BACKEND: {} };
  const ctx = {
    container,
    storage: { get: async (key) => storage.get(key), put: async (key, value) => void storage.set(key, value) },
  };
  return { log, container, env, object: new BackendContainer(ctx, env) };
}
const names = (log) => log.map(([name]) => name);

test("parallel calls start the container once and pass only text settings", async () => {
  const { log, object } = setup();
  await Promise.all([object.ensure("api"), object.ensure("api")]);
  const starts = log.filter(([name]) => name === "start");
  assert.equal(starts.length, 1);
  assert.deepEqual(starts[0][1].env, { DATABASE_URL: "secret" });
  assert.equal(starts[0][1].entrypoint[0], "uvicorn");
});

test("the worker role runs the background worker", async () => {
  const { log, object } = setup();
  await object.ensure("worker");
  assert.deepEqual(log[0][1].entrypoint, ["python", "-m", "app.worker"]);
});

test("a running container is kept for the same version and replaced for a new one", async () => {
  const same = setup({ running: true, storedVersion: "v2" });
  await same.object.ensure("worker");
  assert.deepEqual(names(same.log), []);

  const old = setup({ running: true, storedVersion: "v1" });
  await old.object.ensure("worker");
  assert.deepEqual(names(old.log), ["signal", "start"]);
});

test("a stopped container is started again", async () => {
  const { log, container, object } = setup();
  await object.ensure("worker");
  container.running = false;
  await object.ensure("worker");
  assert.deepEqual(names(log), ["start", "start"]);
});

test("a caller cannot choose its own address", async () => {
  const { log, object, env } = setup();
  env.BACKEND.getByName = () => object;
  const request = new Request("https://api.example/api/v1/meta", {
    headers: { "X-Forwarded-For": "1.1.1.1", "CF-Connecting-IP": "203.0.113.9" },
  });
  assert.equal((await worker.fetch(request, env)).status, 200);
  assert.deepEqual(log.at(-1), ["request", "http://api.example/api/v1/meta", "203.0.113.9"]);
});

test("a failed start gives 503", async () => {
  const { env } = setup();
  env.BACKEND.getByName = () => ({ fetch: async () => Promise.reject(new Error("down")) });
  assert.equal((await worker.fetch(new Request("https://api.example/"), env)).status, 503);
});
