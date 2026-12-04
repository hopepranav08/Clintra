import { queryOptions, useQuery } from "@tanstack/react-query";
import { api, qs } from "../../lib/api";
import type { ChatMessage, ChatSession, Trend, UploadedFile } from "../../lib/types";

export function useSessions() {
  return useQuery({ queryKey: ["sessions"], queryFn: () => api<ChatSession[]>("/api/chat/sessions") });
}

export function useMessages(sessionId: string | undefined) {
  return useQuery({
    queryKey: ["messages", sessionId],
    queryFn: () => api<ChatMessage[]>(`/api/chat/sessions/${sessionId}/messages`),
    enabled: !!sessionId,
    staleTime: 10_000,
  });
}

export function useFiles(sessionId: string | undefined) {
  return useQuery({
    queryKey: ["files", sessionId],
    queryFn: () => api<UploadedFile[]>(`/api/chat/sessions/${sessionId}/files`),
    enabled: !!sessionId,
  });
}

export const MODE_LABEL = { research: "Research", hypothesis: "Hypothesis", data: "Data" } as const;

export const trendsQuery = (query: string) =>
  queryOptions({
    queryKey: ["trends", query],
    queryFn: () => api<Trend>(`/api/trends${qs({ q: query })}`),
    staleTime: Infinity,
  });
