import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { useNavigate } from "react-router";
import { Badge, Dots, Modal } from "../../components/pixel";
import { api, qs } from "../../lib/api";
import type { SearchHit } from "../../lib/types";

/** Renders «highlight» markers from Postgres ts_headline as <mark>. */
function Highlighted({ text }: { text: string }) {
  const parts = text.split(/(«[^»]*»)/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("«") ? (
          <mark key={i} className="bg-sun px-0.5 text-[var(--on-sun)]">
            {p.slice(1, -1)}
          </mark>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </>
  );
}

export function SearchDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const query = useDeferredValue(q.trim());
  const navigate = useNavigate();
  const results = useQuery({
    queryKey: ["search", query],
    queryFn: () => api<SearchHit[]>(`/api/chat/search${qs({ q: query })}`),
    enabled: open && query.length >= 2,
  });

  return (
    <Modal open={open} title="Search your chats" icon="search" onClose={onClose}>
      <div className="space-y-3">
        <input
          className="px-input"
          placeholder="e.g. AMPK, metformin, trial phase"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search text"
          autoFocus
        />
        {results.isFetching && <Dots />}
        {query.length >= 2 && results.data?.length === 0 && <p className="muted m-0">No matches.</p>}
        <ul className="m-0 max-h-[50vh] space-y-2 overflow-y-auto p-0">
          {results.data?.map((hit) => (
            <li key={hit.message_id} className="list-none">
              <button
                type="button"
                className="px-panel flat w-full p-3 text-left hover:bg-bg-2"
                onClick={() => {
                  onClose();
                  navigate(`/app/c/${hit.session_id}#m-${hit.message_id}`);
                }}
              >
                <span className="flex items-center gap-2">
                  <Badge tone={hit.role === "user" ? "sun" : "cyan"}>{hit.role === "user" ? "you" : "clintra"}</Badge>
                  <span className="truncate text-sm font-semibold">{hit.session_title}</span>
                </span>
                <span className="mt-1 block text-sm">
                  <Highlighted text={hit.snippet} />
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
