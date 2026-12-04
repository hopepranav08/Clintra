import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatMessage } from "../../lib/types";
import { getStream, sendMessage } from "./streamStore";

function sseResponse(events: [string, unknown][]) {
  const text = events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
  const body = new ReadableStream({
    start(controller) {
      const bytes = new TextEncoder().encode(text);
      // Split mid-event to exercise the parser.
      controller.enqueue(bytes.slice(0, 37));
      controller.enqueue(bytes.slice(37));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

let qc: QueryClient;
beforeEach(() => {
  document.cookie = "clintra_csrf=tok; path=/";
  qc = new QueryClient();
  qc.setQueryData(["messages", "s1"], [] as ChatMessage[]);
});
afterEach(() => vi.unstubAllGlobals());

describe("sendMessage", () => {
  it("accumulates tokens and finalizes on done", async () => {
    const source = { n: 1, kind: "paper", id: "1", title: "T", url: null, year: 2020, venue: null, snippet: "", authors: [] };
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          sseResponse([
            ["status", { stage: "planning", text: "Planning…" }],
            ["plan", { intent: "research", corrected_query: "q", pubmed_query: "q", trials_query: "q" }],
            ["sources", { sources: [source], failures: ["ClinicalTrials.gov"] }],
            ["token", { text: "Hello " }],
            ["token", { text: "world [1]" }],
            ["done", { message_id: "a1", user_message_id: "u1", content: "Hello world [1]", title: "Greeting" }],
          ]),
        ),
      ),
    );
    const seen: string[] = [];
    const p = sendMessage(qc, "s1", "q", "research", () => seen.push(getStream("s1")?.partial ?? ""));
    await p;
    expect(seen).toContain("Hello world [1]");
    expect(getStream("s1")).toBeUndefined();
    const msgs = qc.getQueryData<ChatMessage[]>(["messages", "s1"])!;
    expect(msgs.map((m) => m.id)).toEqual(["u1", "a1"]);
    expect(msgs[1].sources).toHaveLength(1);
    expect(msgs[1].meta.failures).toEqual(["ClinicalTrials.gov"]);
    expect(msgs[1].meta.plan?.pubmed_query).toBe("q");
  });

  it("surfaces error event", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          sseResponse([["error", { code: "quota", message: "You've used today's AI requests.", resets_at: "2026-01-02T00:00:00Z" }]]),
        ),
      ),
    );
    await sendMessage(qc, "s1", "q", "research");
    const state = getStream("s1")!;
    expect(state.active).toBe(false);
    expect(state.error?.code).toBe("quota");
    expect(state.error?.resets_at).toBe("2026-01-02T00:00:00Z");
  });

  it("turns HTTP errors into stream errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "session_busy", message: "Busy." } }), {
            status: 409,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    await sendMessage(qc, "s1", "q", "research");
    expect(getStream("s1")?.error?.code).toBe("session_busy");
  });
});
