import { Markdown } from "../../components/Markdown";
import { Badge, Icon } from "../../components/pixel";
import type { Hypothesis } from "../../lib/types";

const LEVEL = { low: 1, medium: 2, high: 3 } as const;
const TONE = { low: "red", medium: "sun", high: "lime" } as const;

export function HypothesisCards({ items, onCite }: { items: Hypothesis[]; onCite?: (n: number) => void }) {
  if (!items.length) return null;
  return (
    <ol className="m-0 grid list-none gap-3 p-0">
      {items.map((h, i) => (
        <li key={i} className="px-panel flat tone-lavender p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-badge solid">H{i + 1}</span>
            <Badge tone={TONE[h.confidence]}>
              {"■".repeat(LEVEL[h.confidence])}
              {"□".repeat(3 - LEVEL[h.confidence])} {h.confidence}
            </Badge>
            <span className="ml-auto flex gap-1">
              {h.citations.map((n) => (
                <button key={n} type="button" className="cite-chip" aria-label={`Source ${n}`} onClick={() => onCite?.(n)}>
                  {n}
                </button>
              ))}
            </span>
          </div>
          <p className="m-0 mt-2 font-semibold">{h.title}</p>
          <div className="mt-1 text-sm">
            <Markdown text={h.rationale} onCite={onCite} />
          </div>
          <p className="muted m-0 mt-1 text-xs">Why {h.confidence}: {h.confidence_reason}</p>
          <p className="m-0 mt-2 flex gap-2 border-t-2 border-dashed border-line pt-2 text-sm">
            <Icon name="flask" size={14} className="mt-0.5" />
            <span>
              <strong>Test it:</strong> {h.experiment}
            </span>
          </p>
        </li>
      ))}
    </ol>
  );
}
