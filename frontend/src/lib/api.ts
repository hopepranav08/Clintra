/**
 * Fetch wrapper for the Clintra API.
 *
 * - Same-origin cookies carry the session; nothing auth-related lives in JS.
 * - Unsafe methods send the CSRF token from the readable `clintra_csrf` cookie.
 * - A 401 triggers exactly one shared refresh, then the request is replayed.
 */

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = details.request_id as string | undefined;
    this.details = details;
  }
}

export type ApiInit = RequestInit & { json?: unknown; noRefresh?: boolean };

const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);
const NO_REFRESH = new Set(["/api/auth/refresh", "/api/auth/login", "/api/auth/register", "/api/auth/logout"]);

export function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

let csrfInFlight: Promise<string> | null = null;

async function csrfToken(): Promise<string> {
  const existing = readCookie("clintra_csrf");
  if (existing) return existing;
  csrfInFlight ??= fetch("/api/auth/csrf", { credentials: "same-origin" })
    .then((r) => r.json())
    .then((d: { csrf: string }) => d.csrf)
    .finally(() => {
      csrfInFlight = null;
    });
  return csrfInFlight;
}

let refreshInFlight: Promise<boolean> | null = null;

/** One refresh for any number of concurrent 401s. */
export function refreshSession(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const res = await fetch("/api/auth/refresh", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": await csrfToken() },
      });
      return res.ok;
    } catch {
      return false;
    }
  })().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

async function toError(res: Response): Promise<ApiError> {
  let body: any = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON error */
  }
  const err = body?.error ?? {};
  const fallback = res.status >= 500 ? "Something went wrong on our side." : "Request failed.";
  return new ApiError(res.status, err.code ?? `http_${res.status}`, err.message ?? fallback, err);
}

export async function apiFetch(path: string, init: ApiInit = {}): Promise<Response> {
  const { json, noRefresh, ...rest } = init;
  const method = (rest.method ?? "GET").toUpperCase();
  const headers = new Headers(rest.headers);
  let body = rest.body;
  if (json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(json);
  }

  const send = async () => {
    if (!SAFE.has(method)) headers.set("X-CSRF-Token", await csrfToken());
    return fetch(path, { ...rest, method, headers, body, credentials: "same-origin" });
  };

  let res = await send();
  if (res.status === 401 && !noRefresh && !NO_REFRESH.has(path)) {
    if (await refreshSession()) res = await send();
  }
  if (!res.ok) throw await toError(res);
  return res;
}

export async function api<T = unknown>(path: string, init: ApiInit = {}): Promise<T> {
  const res = await apiFetch(path, init);
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("Content-Type") ?? "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
