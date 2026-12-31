import type { AuthSession, AuthTokenResponse } from "./types.ts";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1"
).replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(status: number, message: string, code = `http_${status}`, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export function parseApiErrorPayload(
  status: number,
  payload: unknown,
): { message: string; code: string; requestId: string | null } {
  const defaultCode = `http_${status}`;
  const defaultMessage = `Backend request failed (${status})`;
  if (!payload || typeof payload !== "object") {
    return { message: defaultMessage, code: defaultCode, requestId: null };
  }

  const record = payload as Record<string, unknown>;
  const code = typeof record.code === "string" && record.code.trim() ? record.code : defaultCode;
  const requestId =
    typeof record.request_id === "string" && record.request_id.trim() ? record.request_id : null;

  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const parts = record.detail
      .map((item) => {
        if (!item || typeof item !== "object") return String(item);
        const entry = item as Record<string, unknown>;
        const loc = Array.isArray(entry.loc)
          ? entry.loc.filter((seg) => seg !== "body").join(".")
          : "";
        const msg = typeof entry.msg === "string" ? entry.msg : JSON.stringify(entry);
        return loc ? `${loc}: ${msg}` : msg;
      })
      .filter(Boolean);
    if (parts.length > 0) {
      return { message: parts.join("; "), code, requestId };
    }
  }

  if (typeof record.detail === "string" && record.detail.trim()) {
    return { message: record.detail, code, requestId };
  }

  if (typeof record.message === "string" && record.message.trim()) {
    return { message: record.message, code, requestId };
  }

  return { message: defaultMessage, code, requestId };
}

export function tokenResponseToSession(res: AuthTokenResponse): AuthSession {
  return {
    accessToken: res.access_token,
    actorId: res.actor_id,
    role: res.role,
    departmentCode: res.department_code ?? null,
    scopes: res.scopes ?? [],
    expiresAtMs: Date.now() + res.expires_in * 1000,
  };
}

// The last answer per account and address, in memory only. A page shows it at once while the
// real request runs, so going back to a page never starts from an empty screen.
const lastAnswers = new Map<string, unknown>();
const MAX_ANSWERS = 60;

export function forgetAnswers(): void {
  lastAnswers.clear();
}

export interface ApiFetchOptions<T = unknown> {
  method?: string;
  token?: string | null;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  responseType?: "blob";
  onUnauthorized?: () => void;
  /** Called at once with the previous answer to the same request, when there is one. */
  onCached?: (previous: T) => void;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: ApiFetchOptions<T> = {},
): Promise<T> {
  const answerKey = options.onCached && options.token ? `${options.token} ${path}` : null;
  if (answerKey && lastAnswers.has(answerKey)) options.onCached?.(lastAnswers.get(answerKey) as T);

  const url = path.startsWith("http")
    ? path
    : `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;

  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options.headers ?? {}),
  };

  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  let body: BodyInit | undefined;
  if (options.body !== undefined) {
    if (options.body instanceof FormData || options.body instanceof Blob) {
      body = options.body;
    } else {
      headers["Content-Type"] = headers["Content-Type"] ?? "application/json";
      body = typeof options.body === "string" ? options.body : JSON.stringify(options.body);
    }
  }

  const response = await fetch(url, {
    method: options.method ?? "GET",
    headers,
    body,
    signal: options.signal,
    cache: "no-store",
  });

  if (response.status === 401 && options.onUnauthorized) {
    options.onUnauthorized();
  }

  if (response.ok && options.responseType === "blob") {
    return (await response.blob()) as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  let parsed: unknown = null;
  if (contentType.includes("application/json")) {
    parsed = await response.json().catch(() => null);
  } else {
    const text = await response.text().catch(() => "");
    parsed = text ? { message: text } : null;
  }

  if (!response.ok) {
    const err = parseApiErrorPayload(response.status, parsed);
    throw new ApiError(response.status, err.message, err.code, err.requestId);
  }

  if (answerKey) {
    lastAnswers.delete(answerKey);
    lastAnswers.set(answerKey, parsed);
    if (lastAnswers.size > MAX_ANSWERS) lastAnswers.delete(lastAnswers.keys().next().value as string);
  }

  return parsed as T;
}

