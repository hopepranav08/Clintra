import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Badge, Button, Dots, Icon, Panel, Tabs } from "../../components/pixel";
import { api, ApiError, qs } from "../../lib/api";
import type { LibraryHit } from "../../lib/types";

type Src = "all" | "pubmed" | "ctgov" | "files";
const TONE = { paper: "cyan", trial: "lime", file: "lavender" } as const;

export default function LibraryPage() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [source, setSource] = useState<Src>("all");
  const res = useQuery({
    queryKey: ["library", query, source],
    queryFn: () => api<LibraryHit[]>(`/api/library/search${qs({ q: query, source })}`),
    enabled: !!query,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setQuery(q.trim());
  };
  return (
    <div className="page-enter mx-auto w-full max-w-4xl space-y-6 p-5 pb-16">
      <div>
        <p className="eyebrow">Semantic search</p>
        <h1 className="mt-2 text-5xl">Library</h1>
        <p className="muted m-0 mt-2">Search by meaning across every paper and trial Clintra has retrieved, plus your own uploads.</p>
      </div>
      <form onSubmit={submit} className="flex gap-2">
        <input className="px-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. drugs that activate AMPK" aria-label="Library search" maxLength={300} />
        <Button type="submit" variant="sun" icon="search">Search</Button>
      </form>
      <Tabs<Src> label="Source" value={source} onChange={setSource} items={[
        { value: "all", label: "All" }, { value: "pubmed", label: "Papers", icon: "book" },
        { value: "ctgov", label: "Trials", icon: "flask" }, { value: "files", label: "My files", icon: "file" },
      ]} />
      {res.isFetching && <Dots />}
      {res.isError && <p className="px-panel tone-red flat p-3">{res.error instanceof ApiError ? res.error.message : "Search failed."}</p>}
      {res.data?.length === 0 && <p className="muted">No matches yet. Ask questions in chat to grow the library.</p>}
      <ol className="m-0 space-y-3 p-0">
        {res.data?.map((h) => (
          <li key={`${h.kind}-${h.id}`} className="list-none">
            <Panel bodyClassName="space-y-2 p-4">
              <div className="flex items-center gap-2">
                <Badge tone={TONE[h.kind]}>{h.kind}</Badge>
                <span className="muted text-xs">{[h.venue, h.year].filter(Boolean).join(" · ")}</span>
                <span className="ml-auto flex items-center gap-2 text-xs" title="Similarity">
                  <span className="inline-block h-2 w-16 border-2 border-line"><span className="block h-full bg-lime" style={{ width: `${Math.round(h.score * 100)}%` }} /></span>
                  <span className="font-mono">{h.score.toFixed(2)}</span>
                </span>
              </div>
              <h3 className="text-base font-semibold" style={{ fontFamily: "var(--font-body)" }}>
                {h.url ? <a href={h.url} target="_blank" rel="noopener noreferrer">{h.title} <Icon name="external" size={10} /></a>
                  : h.session_id ? <Link to={`/app/c/${h.session_id}`}>{h.title}</Link> : h.title}
              </h3>
              <p className="m-0 text-sm">{h.snippet}</p>
            </Panel>
          </li>
        ))}
      </ol>
    </div>
  );
}
