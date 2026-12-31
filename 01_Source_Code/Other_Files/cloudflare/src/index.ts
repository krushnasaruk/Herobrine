import { DurableObject } from "cloudflare:workers";

type Role = "api" | "worker";

interface Env {
  BACKEND: DurableObjectNamespace<BackendContainer>;
  VERSION: WorkerVersionMetadata;
}

const PORT = 8000;
const SIX_HOURS = 6 * 60 * 60 * 1000; // The longest inactivity timeout Cloudflare allows.

const COMMANDS: Record<Role, string[]> = {
  // The limit stops open live-update streams from delaying a restart.
  api: [
    "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", String(PORT),
    "--timeout-graceful-shutdown", "10",
  ],
  worker: ["python", "-m", "app.worker"],
};

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** One container. The instance named "api" serves requests; "worker" runs the background jobs. */
export class BackendContainer extends DurableObject<Env> {
  private pending?: Promise<void>;
  private ready = false;

  /** Start the container if it is stopped or runs an older deployment. Parallel calls share one start. */
  ensure(role: Role): Promise<void> {
    if (this.ready && this.ctx.container!.running) return Promise.resolve();
    this.pending ??= this.start(role).finally(() => {
      this.pending = undefined;
    });
    return this.pending;
  }

  async fetch(request: Request): Promise<Response> {
    await this.ensure("api");
    const url = new URL(request.url);
    url.protocol = "http:"; // Inside Cloudflare. The public address stays HTTPS.
    return this.ctx.container!.getTcpPort(PORT).fetch(new Request(url, request));
  }

  private async start(role: Role): Promise<void> {
    const container = this.ctx.container!;
    const version = this.env.VERSION.id;
    this.ready = false;

    if (container.running && (await this.ctx.storage.get("version")) !== version) {
      container.signal(15); // SIGTERM
      for (let i = 0; i < 80 && container.running; i++) await sleep(250);
      if (container.running) await container.destroy();
    }
    if (!container.running) {
      await this.ctx.storage.put("version", version);
      container.start({
        image: container.images.backend,
        instance: "basic",
        enableInternet: true, // Supabase, the AI provider, Twilio
        entrypoint: COMMANDS[role],
        env: Object.fromEntries(
          Object.entries(this.env).filter((entry): entry is [string, string] => typeof entry[1] === "string"),
        ),
      });
    }
    await container.setInactivityTimeout(SIX_HOURS);
    if (role === "api") await this.waitUntilHealthy();
    this.ready = true;
  }

  private async waitUntilHealthy(): Promise<void> {
    const port = this.ctx.container!.getTcpPort(PORT);
    // At least 90 seconds. Startup takes about 40 seconds on a quarter of a vCPU.
    for (let attempt = 0; attempt < 360; attempt++) {
      try {
        const response = await port.fetch("http://backend/api/v1/health", { signal: AbortSignal.timeout(1000) });
        if (response.ok) return;
      } catch {
        // Not listening yet.
      }
      await sleep(250);
    }
    throw new Error("The API container did not become healthy. Check the container logs.");
  }
}

// The hint asks for a location in Asia, near a Supabase project in Mumbai or Singapore.
const instance = (env: Env, role: Role) => env.BACKEND.getByName(role, { locationHint: "apac" });

export default {
  async fetch(request, env): Promise<Response> {
    // The API limits requests per address, so callers must not be able to choose their own.
    const headers = new Headers(request.headers);
    headers.set("X-Forwarded-For", request.headers.get("CF-Connecting-IP") ?? "unknown");
    headers.set("X-Forwarded-Proto", "https");
    try {
      return await instance(env, "api").fetch(new Request(request, { headers }));
    } catch (error) {
      console.error("API container unavailable", error);
      return Response.json(
        { error: { code: "service_unavailable", message: "The service is starting. Try again in a minute." } },
        { status: 503, headers: { "Retry-After": "30" } },
      );
    }
  },

  async scheduled(_controller, env): Promise<void> {
    const results = await Promise.allSettled(
      (["api", "worker"] as const).map((role) => instance(env, role).ensure(role)),
    );
    const failed = results.find((result) => result.status === "rejected");
    if (failed) throw failed.reason;
  },
} satisfies ExportedHandler<Env>;
