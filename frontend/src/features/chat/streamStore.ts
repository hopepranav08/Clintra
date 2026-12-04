/**
 * Live answer streams, keyed by chat id, outside React state so a stream survives route
 * changes (a new chat gets its URL mid-stream) and switching between chats.
 */
import type { QueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { ApiError } from "../../lib/api";
import { streamSSE } from "../../lib/sse";
import { trendsQuery } from "./queries";
import type {
  Cards,
  ChatMessage,
  Hypothesis,
  Mode,
  Plan,
  SourceRef,
  StreamStage,
} from "../../lib/types";

export type StreamError = { code: string; message: string; resets_at?: string };

export type StreamState = {
  active: boolean;
  question: string;
  mode: Mode;
  stage: StreamStage;
  statusText: string;
  plan?: Plan;
  sources: SourceRef[];
  failures: string[];
  cards?: Cards;
  hypotheses?: Hypothesis[];
  partial: string;
  error?: StreamError;
};

const streams = new Map<string, StreamState>();
const controllers = new Map<string, AbortController>();
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

function patch(id: string, update: Partial<StreamState>) {
  const prev = streams.get(id);
  if (!prev) return;
  streams.set(id, { ...prev, ...update });
  emit();
}

export function getStream(id: string): StreamState | undefined {
  return streams.get(id);
}

export function clearStream(id: string) {
  if (streams.get(id)?.active) return;
  streams.delete(id);
  emit();
}

export function useStream(id: string | undefined): StreamState | undefined {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => (id ? streams.get(id) : undefined),
  );
}

export function stopStream(id: string) {
  controllers.get(id)?.abort();
}

export async function sendMessage(
  qc: QueryClient,
  sessionId: string,
  content: string,
  mode: Mode,
  onUpdate?: () => void,
): Promise<void> {
  const controller = new AbortController();
  controllers.set(sessionId, controller);
  streams.set(sessionId, {
    active: true,
    question: content,
    mode,
    stage: "planning",
    statusText: "Starting…",
    sources: [],
    failures: [],
    partial: "",
  });
  emit();

  const update = (u: Partial<StreamState>) => {
    patch(sessionId, u);
    onUpdate?.();
  };

  let finished = false;
  try {
    await streamSSE(
      `/api/chat/sessions/${sessionId}/messages`,
      { content, mode },
      ({ event, data }) => {
        const s = streams.get(sessionId);
        if (!s) return;
        switch (event) {
          case "status":
            update({ stage: data.stage, statusText: data.text });
            break;
          case "plan":
            update({ plan: data });
            break;
          case "sources":
            update({ sources: data.sources, failures: data.failures ?? [] });
            break;
          case "cards":
            update({ cards: data });
            break;
          case "hypotheses":
            update({ hypotheses: data.items });
            break;
          case "token":
            update({ partial: s.partial + data.text });
            break;
          case "error":
            finished = true;
            update({ active: false, error: data });
            break;
          case "done": {
            finished = true;
            const now = new Date().toISOString();
            const userMsg: ChatMessage = {
              id: data.user_message_id, role: "user", content, mode, sources: [], meta: {},
              created_at: now,
            };
            const assistant: ChatMessage = {
              id: data.message_id, role: "assistant", content: data.content, mode,
              sources: s.sources,
              meta: { plan: s.plan, failures: s.failures, hypotheses: s.hypotheses, cards: s.cards },
              created_at: now,
            };
            qc.setQueryData<ChatMessage[]>(["messages", sessionId], (old) => [
              ...(old ?? []).filter((m) => m.id !== userMsg.id && m.id !== assistant.id),
              userMsg,
              assistant,
            ]);
            onUpdate?.();
            // Warm the Trends tab in the background; PubMed counts take a few seconds.
            if (mode !== "data" && s.plan?.pubmed_query && s.sources.length) {
              void qc.prefetchQuery(trendsQuery(s.plan.pubmed_query));
            }
            streams.delete(sessionId);
            emit();
            break;
          }
        }
      },
      controller.signal,
    );
    if (!finished && streams.has(sessionId)) {
      update({ active: false, error: { code: "interrupted", message: "The connection dropped before the answer finished." } });
    }
  } catch (err) {
    if (controller.signal.aborted) {
      // The server keeps going and saves the answer; refetch shortly.
      streams.delete(sessionId);
      emit();
    } else if (err instanceof ApiError) {
      update({ active: false, error: { code: err.code, message: err.message } });
    } else {
      update({ active: false, error: { code: "network", message: "Couldn't reach Clintra. Check your connection." } });
    }
  } finally {
    controllers.delete(sessionId);
    void qc.invalidateQueries({ queryKey: ["messages", sessionId] });
    void qc.invalidateQueries({ queryKey: ["sessions"] });
    void qc.invalidateQueries({ queryKey: ["usage"] });
  }
}
