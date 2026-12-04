import clsx from "clsx";
import { forwardRef, useState } from "react";
import { Badge, Icon } from "../../components/pixel";
import type { SourceRef } from "../../lib/types";

export const KIND_TONE = {
  paper: "cyan",
  trial: "lime",
  file: "lavender",
  compound: "sun",
  protein: "red",
} as const;

export const SourceCard = forwardRef<HTMLLIElement, { source: SourceRef; active?: boolean }>(
  function SourceCard({ source: s, active }, ref) {
    const [open, setOpen] = useState(false);
    const meta = [s.venue, s.year].filter(Boolean).join(" · ");
    return (
      <li ref={ref} id={`source-${s.n}`} className={clsx("px-panel flat source-card list-none p-3", active && "active")}>
        <div className="flex items-center gap-2">
          <span className="cite-chip" aria-hidden>
            {s.n}
          </span>
          <Badge tone={KIND_TONE[s.kind]}>{s.kind}</Badge>
          {s.kind === "paper" && <span className="font-mono muted ml-auto text-sm">PMID {s.id}</span>}
          {s.kind === "trial" && <span className="font-mono muted ml-auto text-sm">{s.id}</span>}
        </div>
        <h3 className="mt-2 font-[var(--font-body)] text-[15px] font-semibold leading-snug" style={{ fontFamily: "var(--font-body)" }}>
          {s.url ? (
            <a href={s.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-start gap-1">
              <span>{s.title}</span>
              <Icon name="external" size={11} className="mt-1 flex-none" />
            </a>
          ) : (
            s.title
          )}
        </h3>
        {(meta || s.authors.length > 0) && (
          <p className="muted m-0 mt-1 text-xs">
            {meta}
            {meta && s.authors.length > 0 && " · "}
            {s.authors.join(", ")}
            {s.authors.length >= 3 && " et al."}
          </p>
        )}
        {s.snippet && (
          <>
            <p className={clsx("m-0 mt-2 text-sm", !open && "line-clamp-4")}>{s.snippet}</p>
            {s.snippet.length > 220 && (
              <button type="button" className="px-btn ghost sm mt-1" onClick={() => setOpen((o) => !o)}>
                {open ? "Less" : "More"}
              </button>
            )}
          </>
        )}
      </li>
    );
  },
);
