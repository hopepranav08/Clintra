import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

function mockFetch(handler: Handler) {
  const fn = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) =>
    Promise.resolve(handler(String(input), init)),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  document.cookie = "clintra_csrf=tok123; path=/";
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "clintra_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});

describe("api", () => {
  it("sends csrf header on POST", async () => {
    const fetchFn = mockFetch(() => json({ ok: true }));
    await api("/api/things", { method: "POST", json: { a: 1 } });
    const init = fetchFn.mock.calls[0][1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(headers.get("X-CSRF-Token")).toBe("tok123");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init.credentials).toBe("same-origin");
    expect(init.body).toBe('{"a":1}');
  });

  it("does not send csrf header on GET", async () => {
    const fetchFn = mockFetch(() => json([]));
    await api("/api/things");
    const headers = new Headers((fetchFn.mock.calls[0][1] as RequestInit).headers);
    expect(headers.get("X-CSRF-Token")).toBeNull();
  });

  it("refreshes once for parallel 401s", async () => {
    let refreshed = false;
    let refreshCalls = 0;
    mockFetch((url) => {
      if (url === "/api/auth/refresh") {
        refreshCalls += 1;
        refreshed = true;
        return new Response(null, { status: 204 });
      }
      if (!refreshed) return json({ error: { code: "not_authenticated" } }, 401);
      return json({ url });
    });
    const [a, b] = await Promise.all([api<{ url: string }>("/api/a"), api<{ url: string }>("/api/b")]);
    expect(a.url).toBe("/api/a");
    expect(b.url).toBe("/api/b");
    expect(refreshCalls).toBe(1);
  });

  it("throws ApiError with code", async () => {
    mockFetch(() =>
      json({ error: { code: "session_busy", message: "Busy.", request_id: "r1" } }, 409),
    );
    const err = (await api("/api/x", { method: "POST" }).catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe("session_busy");
    expect(err.message).toBe("Busy.");
    expect(err.requestId).toBe("r1");
  });

  it("gives up when refresh fails", async () => {
    mockFetch((url) =>
      url === "/api/auth/refresh"
        ? json({ error: { code: "not_authenticated" } }, 401)
        : json({ error: { code: "not_authenticated", message: "Please log in." } }, 401),
    );
    const err = (await api("/api/chat/sessions").catch((e) => e)) as ApiError;
    expect(err.code).toBe("not_authenticated");
  });

  it("returns undefined for 204", async () => {
    mockFetch(() => new Response(null, { status: 204 }));
    expect(await api("/api/x", { method: "DELETE" })).toBeUndefined();
  });
});
