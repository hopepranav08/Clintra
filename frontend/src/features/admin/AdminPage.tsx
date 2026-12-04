import { useQuery } from "@tanstack/react-query";
import { Badge, Dots, Panel } from "../../components/pixel";
import { api } from "../../lib/api";
import type { AdminStats } from "../../lib/types";

function Tile({ label, value }: { label: string; value: number | string }) {
  return (
    <Panel bodyClassName="p-4">
      <div className="eyebrow">{label}</div>
      <div className="font-display text-4xl">{value}</div>
    </Panel>
  );
}

export default function AdminPage() {
  const q = useQuery({ queryKey: ["admin"], queryFn: () => api<AdminStats>("/api/admin/stats"), refetchInterval: 30_000 });
  if (!q.data) return <div className="grid place-items-center p-10"><Dots /></div>;
  const s = q.data;
  const docs = Object.entries(s.documents_by_source);
  const maxDocs = Math.max(1, ...docs.map(([, n]) => n));
  return (
    <div className="page-enter mx-auto w-full max-w-6xl space-y-6 p-5 pb-16">
      <div>
        <p className="eyebrow">Admin</p>
        <h1 className="mt-2 text-5xl">Control room</h1>
      </div>
      <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <Tile label="Users" value={s.users} />
        <Tile label="Chats" value={s.sessions} />
        <Tile label="Messages 24h" value={s.messages_24h} />
        <Tile label="Embedded docs" value={s.embedded} />
        <Tile label="Uploads" value={s.uploads} />
        <Tile label="AI today" value={`${s.ai_used_today}/${s.global_limit}`} />
      </div>
      <Panel title="Documents by source" icon="chart" bodyClassName="space-y-2 p-4">
        {docs.map(([src, n]) => (
          <div key={src} className="flex items-center gap-3 text-sm">
            <span className="w-20 font-label text-xs uppercase">{src}</span>
            <span className="h-4 bg-cyan" style={{ width: `${(n / maxDocs) * 70}%` }} />
            <span className="font-mono">{n}</span>
          </div>
        ))}
        <p className="muted m-0 text-xs">{s.admin_reserved} AI units a day are reserved for admins.</p>
      </Panel>
      <Panel title="Recent ingestion runs" icon="bolt" bodyClassName="overflow-x-auto p-4">
        <table className="w-full border-collapse text-sm">
          <thead><tr className="text-left">{["Topic", "Trigger", "Status", "New", "Rejected", "Started"].map((h) => <th key={h} className="border-b-[3px] border-line py-1 pr-3">{h}</th>)}</tr></thead>
          <tbody>
            {s.recent_runs.map((r) => (
              <tr key={r.id}>
                <td className="max-w-xs truncate border-b border-[var(--line-soft)] py-1 pr-3">{r.topic}</td>
                <td className="border-b border-[var(--line-soft)] pr-3">{r.trigger}</td>
                <td className="border-b border-[var(--line-soft)] pr-3"><Badge tone={r.status === "ok" ? "lime" : r.status === "partial" ? "sun" : "red"}>{r.status}</Badge></td>
                <td className="border-b border-[var(--line-soft)] pr-3 font-mono">{String(r.stats.new ?? 0)}</td>
                <td className="border-b border-[var(--line-soft)] pr-3 font-mono">{String(r.stats.rejected ?? 0)}</td>
                <td className="border-b border-[var(--line-soft)]">{new Date(r.started_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
