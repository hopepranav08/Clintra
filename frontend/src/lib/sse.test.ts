import { describe, expect, it } from "vitest";
import { createSSEParser, type SSEEvent } from "./sse";

function collect() {
  const events: SSEEvent[] = [];
  const parser = createSSEParser((e) => events.push(e));
  return { events, parser };
}

describe("createSSEParser", () => {
  it("parses events split across chunks", () => {
    const { events, parser } = collect();
    parser.push('event: token\ndata: {"te');
    parser.push('xt": "Hel"}\n\nevent: tok');
    parser.push('en\ndata: {"text": "lo"}\n\n');
    expect(events).toEqual([
      { event: "token", data: { text: "Hel" } },
      { event: "token", data: { text: "lo" } },
    ]);
  });

  it("ignores comments/heartbeats", () => {
    const { events, parser } = collect();
    parser.push(": keep-alive\n\n");
    parser.push('event: done\ndata: {"message_id": "m1"}\n\n');
    expect(events).toEqual([{ event: "done", data: { message_id: "m1" } }]);
  });

  it("handles CRLF line endings and multi-line data", () => {
    const { events, parser } = collect();
    parser.push('event: plan\r\ndata: {"a":\r\ndata: 1}\r\n\r\n');
    expect(events).toEqual([{ event: "plan", data: { a: 1 } }]);
  });

  it("flushes a final event without a trailing blank line", () => {
    const { events, parser } = collect();
    parser.push('event: done\ndata: {"ok": true}');
    expect(events).toEqual([]);
    parser.flush();
    expect(events).toEqual([{ event: "done", data: { ok: true } }]);
  });
});
