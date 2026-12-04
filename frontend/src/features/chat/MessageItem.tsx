import clsx from "clsx";
import type { ReactNode } from "react";
import { Markdown } from "../../components/Markdown";
import { Badge, Button, Icon, Mascot, ProgressBar, useToast } from "../../components/pixel";
import type { ChatMessage, Mode, Plan } from "../../lib/types";
import { DataCards } from "./DataCards";
import { HypothesisCards } from "./HypothesisCards";
import { MODE_LABEL } from "./queries";
import type { StreamState } from "./streamStore";

export type CiteHandler = (messageId: string, n: number) => void;

export function UserBubble({ content, id }: { content: string; id?: string }) {
  return (
    <div id={id ? `m-${id}` : undefined} className="flex justify-end">
      <div className="px-panel tone-sun max-w-[85%] whitespace-pre-wrap break-words px-4 py-3 shadow-[var(--shadow-sm)]">
        {content}
      </div>
    </div>
  );
}

function AssistantFrame({
  id,
  mode,
  mood,
  children,
  footer,
}: {
  id?: string;
  mode: Mode;
  mood: "idle" | "thinking" | "found" | "error";
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <article id={id ? `m-${id}` : undefined} className="flex gap-3">
      <div className="hidden flex-none pt-1 sm:block">
        <Mascot mood={mood} size={36} label="Clintra" />
      </div>
      <div className="px-panel min-w-0 flex-1">
        <header className="flex items-center gap-2 border-b-[3px] border-line bg-bg-2 px-3 py-1.5">
          <span className="font-label text-xs uppercase">Clintra</span>
          <Badge tone={mode === "hypothesis" ? "lavender" : mode === "data" ? "lime" : "cyan"}>{MODE_LABEL[mode]}</Badge>
        </header>
        <div className="space-y-3 p-4">{children}</div>
        {footer && <footer className="flex flex-wrap items-center gap-2 border-t-[3px] border-line px-3 py-2">{footer}</footer>}
      </div>
    </article>
  );
}

function PlanLine({ plan, failures, mode }: { plan?: Partial<Plan>; failures?: string[]; mode: Mode }) {
  const query = mode === "data" ? null : plan?.pubmed_query;
  if (!query && !failures?.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      {query && (
        <span className="muted inline-flex items-center gap-1">
          <Icon name="search" size={11} /> Searched PubMed for <code className="font-mono text-sm">{query}</code>
        </span>
      )}
      {failures?.map((f) => (
        <Badge key={f} tone="red" icon="alert">
          {f} unavailable
        </Badge>
      ))}
    </div>
  );
}

export function AssistantMessage({
  message,
  onCite,
  activeCite,
  onShowSources,
  extraActions,
  children,
}: {
  message: ChatMessage;
  onCite: CiteHandler;
  activeCite?: number | null;
  onShowSources: (messageId: string) => void;
  extraActions?: ReactNode;
  children?: ReactNode;
}) {
  const { toast } = useToast();
  const hypotheses = message.meta.hypotheses;
  const cite = (n: number) => onCite(message.id, n);
  return (
    <AssistantFrame
      id={message.id}
      mode={message.mode}
      mood="idle"
      footer={
        <>
          {message.sources.length > 0 && (
            <Button size="sm" variant="ghost" icon="book" onClick={() => onShowSources(message.id)}>
              {message.sources.length} sources
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            icon="copy"
            onClick={async () => {
              await navigator.clipboard?.writeText(message.content);
              toast("Answer copied", "success");
            }}
          >
            Copy
          </Button>
          {extraActions}
        </>
      }
    >
      <PlanLine plan={message.meta.plan} failures={message.meta.failures} mode={message.mode} />
      <DataCards cards={message.meta.cards} />
      {hypotheses?.length ? (
        <HypothesisCards items={hypotheses} onCite={cite} />
      ) : (
        <Markdown text={message.content} onCite={cite} activeCite={activeCite} />
      )}
      {children}
    </AssistantFrame>
  );
}

const ERROR_TITLE: Record<string, string> = {
  quota: "OUT OF COINS",
  capacity: "AI AT CAPACITY",
  sources_unavailable: "SOURCES OFFLINE",
  session_busy: "STILL THINKING",
};

export function StreamingMessage({
  state,
  onCite,
  onRetry,
  onDismiss,
  onStop,
  children,
}: {
  state: StreamState;
  onCite: (n: number) => void;
  onRetry: () => void;
  onDismiss: () => void;
  onStop: () => void;
  children?: ReactNode;
}) {
  const err = state.error;
  const mood = err ? "error" : state.stage === "writing" ? "found" : "thinking";
  return (
    <>
      <UserBubble content={state.question} />
      <AssistantFrame mode={state.mode} mood={mood}>
        {err ? (
          <div className="space-y-3" role="alert">
            <p className="font-display m-0 text-2xl">{ERROR_TITLE[err.code] ?? "SOMETHING BROKE"}</p>
            <p className="m-0">{err.message}</p>
            {err.resets_at && (
              <p className="muted m-0 text-sm">
                Coins refill at {new Date(err.resets_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.
              </p>
            )}
            <div className="flex gap-2">
              {err.code !== "quota" && (
                <Button size="sm" variant="sun" icon="bolt" onClick={onRetry}>
                  Try again
                </Button>
              )}
              <Button size="sm" onClick={onDismiss}>
                Dismiss
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-3" aria-live="polite">
              <ProgressBar stage={state.stage} label="Answer progress" />
              <span className="font-label text-xs uppercase">{state.statusText}</span>
              <Button size="sm" variant="ghost" className="ml-auto" onClick={onStop}>
                Stop
              </Button>
            </div>
            <PlanLine plan={state.plan} failures={state.failures} mode={state.mode} />
            <DataCards cards={state.cards} />
            {state.hypotheses ? (
              <HypothesisCards items={state.hypotheses} onCite={onCite} />
            ) : state.partial ? (
              <div className={clsx(state.active && "px-cursor-last")}>
                <Markdown text={state.partial} onCite={onCite} />
              </div>
            ) : (
              <div className="space-y-2" aria-hidden>
                <div className="skeleton h-4 w-11/12" />
                <div className="skeleton h-4 w-9/12" />
                <div className="skeleton h-4 w-10/12" />
              </div>
            )}
            {children}
          </>
        )}
      </AssistantFrame>
    </>
  );
}
