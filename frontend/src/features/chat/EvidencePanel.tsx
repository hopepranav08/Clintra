import { useEffect, useRef, useState, type ReactNode } from "react";
import { Mascot, Tabs } from "../../components/pixel";
import type { SourceRef } from "../../lib/types";
import { SourceCard } from "./SourceCard";

export type EvidenceTab = "sources" | "trends" | "graph";

export function EvidencePanel({
  sources,
  activeN,
  trends,
  graph,
  emptyHint,
}: {
  sources: SourceRef[];
  activeN?: number | null;
  trends?: ReactNode;
  graph?: ReactNode;
  emptyHint?: string;
}) {
  const [tab, setTab] = useState<EvidenceTab>("sources");
  const refs = useRef(new Map<number, HTMLLIElement>());

  useEffect(() => {
    if (activeN) refs.current.get(activeN)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [activeN, sources]);

  const shownTab = activeN ? "sources" : tab;
  const items: { value: EvidenceTab; label: string; icon: "book" | "chart" | "graph" }[] = [
    { value: "sources", label: `Sources${sources.length ? ` ${sources.length}` : ""}`, icon: "book" },
  ];
  if (trends) items.push({ value: "trends", label: "Trends", icon: "chart" });
  if (graph) items.push({ value: "graph", label: "Graph", icon: "graph" });

  return (
    <aside className="flex h-full min-h-0 flex-col border-l-[3px] border-line bg-bg-2" aria-label="Evidence">
      <div className="border-b-[3px] border-line p-3">
        <Tabs label="Evidence" value={shownTab} onChange={setTab} items={items} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {shownTab === "sources" &&
          (sources.length ? (
            <ol className="m-0 space-y-3 p-0">
              {sources.map((s) => (
                <SourceCard
                  key={`${s.kind}-${s.id}-${s.n}`}
                  ref={(el) => {
                    if (el) refs.current.set(s.n, el);
                    else refs.current.delete(s.n);
                  }}
                  source={s}
                  active={s.n === activeN}
                />
              ))}
            </ol>
          ) : (
            <div className="grid place-items-center gap-3 py-10 text-center">
              <Mascot mood="idle" size={64} />
              <p className="muted m-0 max-w-60 text-sm">
                {emptyHint ?? "Sources for an answer show up here. Click a numbered chip to jump to one."}
              </p>
            </div>
          ))}
        {shownTab === "trends" && trends}
        {shownTab === "graph" && graph}
      </div>
    </aside>
  );
}
