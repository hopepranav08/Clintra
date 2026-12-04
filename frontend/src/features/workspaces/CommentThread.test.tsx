import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CommentThread } from "./WorkspacesPage";

const comments = [
  { id: 1, content: "Mine", author: "me", author_id: 1, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" },
  { id: 2, content: "Theirs", author: "bob", author_id: 2, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" },
];
const item = { id: 9, snapshot: { question: "q", answer: "a", sources: [], mode: "research" as const }, note: null, shared_by: "me", shared_by_id: 1, comment_count: 2, created_at: "2026-01-01T00:00:00Z" };

afterEach(() => vi.unstubAllGlobals());

describe("CommentThread", () => {
  it("shows edit/delete only for own comments", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(comments), { headers: { "Content-Type": "application/json" } }))));
    render(<QueryClientProvider client={new QueryClient()}><CommentThread wid={1} item={item} myId={1} isOwner={false} /></QueryClientProvider>);
    await screen.findByText("Theirs");
    expect(screen.getAllByRole("button", { name: "Edit comment" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Delete comment" })).toHaveLength(1);
  });
});
