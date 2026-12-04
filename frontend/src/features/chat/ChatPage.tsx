import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { ShareDialog } from "../workspaces/WorkspacesPage";
import { Button, Mascot, useToast } from "../../components/pixel";
import { api, ApiError } from "../../lib/api";
import type { ChatMessage, ChatSession, Mode } from "../../lib/types";
import { Composer } from "./Composer";
import { EvidencePanel } from "./EvidencePanel";
import { ExportMenu } from "./ExportMenu";
import { GraphTab } from "./GraphTab";
import { AssistantMessage, StreamingMessage, UserBubble } from "./MessageItem";
import { useMessages, useSessions } from "./queries";
import { SearchDialog } from "./SearchDialog";
import { Sidebar } from "./Sidebar";
import { clearStream, sendMessage, stopStream, useStream } from "./streamStore";
import { TrendsTab } from "./TrendsTab";

const EXAMPLES: Record<Mode, string[]> = {
  research: [
    "Does metformin lower colorectal cancer risk?",
    "What do trials say about semaglutide and heart failure?",
    "How does CRISPR base editing compare with prime editing for sickle cell disease?",
  ],
  hypothesis: [
    "Why might GLP-1 agonists reduce alcohol use?",
    "Could gut microbiome changes explain metformin's side effects?",
    "What links sleep loss to amyloid-beta accumulation?",
  ],
  data: ["imatinib and ABL1", "aspirin", "EGFR kinase structures", "insulin receptor"],
};

type Selection = { messageId?: string; n?: number | null };

function ChatView({ sessionId, initialMode, title }: { sessionId?: string; initialMode: Mode; title?: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { toast } = useToast();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [draft, setDraft] = useState("");
  const [selection, setSelection] = useState<Selection>({});
  const [uploading, setUploading] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [drawer, setDrawer] = useState<"none" | "chats" | "evidence">("none");
  const [sharing, setSharing] = useState<string | null>(null);

  const messages = useMessages(sessionId);
  const stream = useStream(sessionId);
  const list = useMemo(() => messages.data ?? [], [messages.data]);
  const busy = !!stream?.active;

  // Ctrl/Cmd+K opens search.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Jump to a message linked from search (#m-<id>).
  useEffect(() => {
    if (!location.hash || !list.length) return;
    const el = document.getElementById(location.hash.slice(1));
    el?.scrollIntoView({ block: "center" });
  }, [location.hash, list.length]);

  const lastAssistant = useMemo(() => [...list].reverse().find((m) => m.role === "assistant"), [list]);
  const selectedMessage: ChatMessage | undefined = selection.messageId
    ? list.find((m) => m.id === selection.messageId)
    : lastAssistant;
  const evidenceSources = stream && !selection.messageId ? stream.sources : (selectedMessage?.sources ?? []);
  const evidenceMode = stream && !selection.messageId ? stream.mode : selectedMessage?.mode;
  const trendQuery =
    evidenceMode === "data" ? undefined : stream && !selection.messageId ? stream.plan?.pubmed_query : selectedMessage?.meta.plan?.pubmed_query;
  const paperIds = evidenceSources.filter((s) => s.kind === "paper").map((s) => s.id);

  const onCite = useCallback((messageId: string, n: number) => {
    setSelection({ messageId, n });
    setDrawer((d) => (window.innerWidth < 1280 ? "evidence" : d));
  }, []);

  const ensureSession = useCallback(async (): Promise<string> => {
    if (sessionId) return sessionId;
    const s = await api<ChatSession>("/api/chat/sessions", { method: "POST", json: { mode } });
    qc.setQueryData(["messages", s.id], []);
    void qc.invalidateQueries({ queryKey: ["sessions"] });
    navigate(`/app/c/${s.id}`);
    return s.id;
  }, [sessionId, mode, qc, navigate]);

  const send = useCallback(
    async (text: string, asMode: Mode = mode) => {
      try {
        const id = await ensureSession();
        setSelection({});
        void sendMessage(qc, id, text, asMode);
      } catch (err) {
        toast(err instanceof ApiError ? err.message : "Couldn't start a chat.", "error");
      }
    },
    [ensureSession, mode, qc, toast],
  );

  const upload = useCallback(
    async (file: File) => {
      setUploading(true);
      try {
        const id = await ensureSession();
        const form = new FormData();
        form.append("file", file);
        await api(`/api/chat/sessions/${id}/files`, { method: "POST", body: form });
        toast(`${file.name} added to this chat`, "success");
        void qc.invalidateQueries({ queryKey: ["messages", id] });
        void qc.invalidateQueries({ queryKey: ["files", id] });
        void qc.invalidateQueries({ queryKey: ["usage"] });
        void qc.invalidateQueries({ queryKey: ["sessions"] });
      } catch (err) {
        toast(err instanceof ApiError ? err.message : "Upload failed.", "error");
      } finally {
        setUploading(false);
      }
    },
    [ensureSession, qc, toast],
  );

  // Keep the conversation pinned to the bottom while new text arrives, unless the user
  // has scrolled up to read.
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickRef = useRef(true);
  const onScroll = useCallback(() => {
    const el = scrollRef.current;
    if (el) stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  }, []);
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, [list.length, stream?.partial, stream?.stage, stream?.error]);
  const empty = !sessionId || (messages.isSuccess && list.length === 0 && !stream);

  return (
    <div className="grid h-[calc(100dvh-67px)] min-h-0 grid-cols-1 md:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[260px_minmax(0,1fr)_380px]">
      {/* Chats column (drawer on small screens) */}
      <div className={clsx("min-h-0", drawer === "chats" ? "fixed inset-x-0 bottom-0 top-[67px] z-20 md:static" : "hidden md:block")}>
        <Sidebar activeId={sessionId} onSearch={() => setSearchOpen(true)} />
      </div>

      <section className="flex min-h-0 flex-col" aria-label="Conversation">
        <div className="flex items-center gap-2 border-b-[3px] border-line px-3 py-2">
          <Button size="sm" icon="menu" className="md:hidden" onClick={() => setDrawer((d) => (d === "chats" ? "none" : "chats"))}>
            Chats
          </Button>
          <h2 className="min-w-0 flex-1 truncate text-lg" title={title}>
            {title ?? "New chat"}
          </h2>
          {sessionId && list.length > 0 && <ExportMenu sessionId={sessionId} />}
          <Button size="sm" icon="book" className="xl:hidden" onClick={() => setDrawer((d) => (d === "evidence" ? "none" : "evidence"))}>
            Evidence
          </Button>
        </div>
        <div ref={scrollRef} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl space-y-5 px-3 py-6 sm:px-6">
            {empty ? (
              <div className="page-enter grid place-items-center gap-4 py-8 text-center">
                <Mascot mood="idle" size={96} />
                <h1 className="text-4xl sm:text-5xl">What are we researching?</h1>
                <p className="muted m-0 max-w-lg">
                  Pick a mode, ask a question, or upload a paper. Every answer cites the papers and
                  trials it used.
                </p>
                <div className="flex max-w-2xl flex-wrap justify-center gap-2">
                  {EXAMPLES[mode].map((ex) => (
                    <button key={ex} type="button" className="px-btn sm normal-case" style={{ textTransform: "none", fontFamily: "var(--font-body)", fontSize: 13, letterSpacing: 0 }} onClick={() => setDraft(ex)}>
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {messages.isPending && <div className="skeleton h-24" />}
                {list.map((m) =>
                  m.role === "user" ? (
                    <UserBubble key={m.id} id={m.id} content={m.content} />
                  ) : (
                    <AssistantMessage
                      key={m.id}
                      message={m}
                      onCite={onCite}
                      activeCite={selection.messageId === m.id ? selection.n : null}
                      onShowSources={(id) => onCite(id, 0)}
                      extraActions={<Button size="sm" variant="ghost" icon="share" onClick={() => setSharing(m.id)}>Share</Button>}
                    />
                  ),
                )}
                {stream && (
                  <StreamingMessage
                    state={stream}
                    onCite={(n) => {
                      setSelection({ n });
                      setDrawer((d) => (window.innerWidth < 1280 ? "evidence" : d));
                    }}
                    onRetry={() => sessionId && (clearStream(sessionId), void send(stream.question, stream.mode))}
                    onDismiss={() => sessionId && clearStream(sessionId)}
                    onStop={() => sessionId && stopStream(sessionId)}
                  />
                )}
              </>
            )}
          </div>
        </div>
        <div className="mx-auto w-full max-w-3xl px-3 pb-4 sm:px-6">
          <Composer
            mode={mode}
            onModeChange={setMode}
            onSend={(t) => void send(t)}
            onUpload={(f) => void upload(f)}
            disabled={busy}
            uploading={uploading}
            draft={draft}
            onDraftChange={setDraft}
          />
          <p className="muted m-0 mt-2 text-center text-xs">
            Clintra can be wrong. Check the cited sources. Not medical advice.
          </p>
        </div>
      </section>

      {/* Evidence column (drawer below xl) */}
      <div className={clsx("min-h-0", drawer === "evidence" ? "fixed inset-x-0 bottom-0 top-[67px] z-20 xl:static" : "hidden xl:block")}>
        <div className="relative h-full">
          <Button size="sm" icon="close" aria-label="Close evidence" className="absolute right-3 top-3 z-10 xl:hidden" onClick={() => setDrawer("none")} />
          <EvidencePanel
            key={selection.messageId ?? "latest"}
            sources={evidenceSources}
            activeN={selection.n || null}
            emptyHint={empty ? undefined : "This answer has no sources."}
            trends={trendQuery ? <TrendsTab query={trendQuery} /> : undefined}
            graph={paperIds.length ? <GraphTab pmids={paperIds} /> : undefined}
          />
        </div>
      </div>

      <SearchDialog open={searchOpen} onClose={() => setSearchOpen(false)} />
      {sharing && <ShareDialog messageId={sharing} open onClose={() => setSharing(null)} />}
    </div>
  );
}

export default function ChatPage() {
  const { sessionId } = useParams();
  const sessions = useSessions();
  const session = sessions.data?.find((s) => s.id === sessionId);
  // Remount per chat so draft, selection and mode reset cleanly.
  return (
    <ChatView key={sessionId ?? "new"} sessionId={sessionId} initialMode={session?.mode ?? "research"} title={session?.title} />
  );
}
