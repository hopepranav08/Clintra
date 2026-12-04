import { useQuery } from "@tanstack/react-query";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, type SimulationNodeDatum } from "d3-force";
import { useMemo, useState } from "react";
import { Button, Dots } from "../../components/pixel";
import { api, ApiError, qs } from "../../lib/api";
import type { GraphData, GraphNode } from "../../lib/types";

const W = 360;
const H = 340;
const MAX_NODES = 24;
// Fixed categorical order (never cycled); colors come from the validated --series-* tokens.
const TYPES: GraphNode["type"][] = ["Gene", "Chemical", "Disease", "Variant", "Species"];
const COLOR = Object.fromEntries(TYPES.map((t, i) => [t, `var(--series-${i + 1})`])) as Record<string, string>;
const LABELLED = 8;

type SimNode = GraphNode & SimulationNodeDatum & { size: number };

function layout(full: GraphData) {
  // Keep the most-mentioned entities so the picture stays readable in a side panel;
  // the table view lists everything.
  const top = [...full.nodes].sort((a, b) => b.count - a.count).slice(0, MAX_NODES);
  const keep = new Set(top.map((n) => n.id));
  const data = { nodes: top, edges: full.edges.filter((e) => keep.has(e.source) && keep.has(e.target)) };
  const max = Math.max(1, ...data.nodes.map((n) => n.count));
  const nodes: SimNode[] = data.nodes.map((n) => ({ ...n, size: 8 + Math.round((n.count / max) * 10) }));
  const links = data.edges.map((e) => ({ ...e }));
  const sim = forceSimulation(nodes)
    .force("link", forceLink<SimNode, (typeof links)[number]>(links).id((d) => d.id).distance(70).strength(0.25))
    .force("charge", forceManyBody().strength(-260))
    .force("center", forceCenter(W / 2, H / 2))
    .force("collide", forceCollide<SimNode>((d) => d.size + 12))
    .stop();
  for (let i = 0; i < 300; i++) sim.tick();
  for (const n of nodes) {
    n.x = Math.max(n.size, Math.min(W - n.size, n.x ?? W / 2));
    n.y = Math.max(n.size, Math.min(H - n.size, n.y ?? H / 2));
  }
  const byId = new Map(nodes.map((n) => [n.id, n]));
  return { nodes, links: data.edges.map((e) => ({ ...e, s: byId.get(e.source)!, t: byId.get(e.target)! })) };
}

export function GraphTab({ pmids, onPick }: { pmids: string[]; onPick?: (pmids: string[]) => void }) {
  const ids = useMemo(() => [...new Set(pmids)].sort((a, b) => +a - +b).slice(0, 20), [pmids]);
  const [hover, setHover] = useState<SimNode | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const q = useQuery({
    queryKey: ["graph", ids.join(",")],
    queryFn: () => api<GraphData>(`/api/graph${qs({ pmids: ids.join(",") })}`),
    enabled: ids.length > 0,
    staleTime: Infinity,
  });
  const geo = useMemo(() => (q.data ? layout(q.data) : null), [q.data]);

  if (!ids.length) return <p className="muted text-sm">No papers in this answer to map.</p>;
  if (q.isPending) return <div className="grid place-items-center py-10"><Dots /></div>;
  if (q.isError)
    return <p className="px-panel tone-red flat p-3 text-sm">{q.error instanceof ApiError ? q.error.message : "Graph unavailable."}</p>;
  if (!geo || !geo.nodes.length) return <p className="muted text-sm">PubTator found no genes, chemicals or diseases in these abstracts.</p>;

  const present = TYPES.filter((t) => geo.nodes.some((n) => n.type === t));
  const labelled = new Set([...geo.nodes].sort((a, b) => b.count - a.count).slice(0, LABELLED).map((n) => n.id));
  const focus = hover?.id ?? picked;
  const neighbours = new Set(
    focus ? geo.links.filter((l) => l.source === focus || l.target === focus).flatMap((l) => [l.source, l.target]) : [],
  );
  const pickedNode = geo.nodes.find((n) => n.id === picked);

  return (
    <div className="viz-root space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-lg">Top entities across {ids.length} papers</h3>
        <Button size="sm" variant="ghost" onClick={() => setTable((t) => !t)}>
          {table ? "Graph" : "Table"}
        </Button>
      </div>
      <ul aria-label="Legend" className="m-0 flex flex-wrap gap-3 p-0 text-xs">
        {present.map((t) => (
          <li key={t} className="flex list-none items-center gap-1.5">
            <span className="inline-block h-3 w-3 border-2 border-line" style={{ background: COLOR[t] }} />
            {t}
          </li>
        ))}
      </ul>
      {table ? (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left">
              <th className="border-b-[3px] border-line py-1">Entity</th>
              <th className="border-b-[3px] border-line py-1">Type</th>
              <th className="border-b-[3px] border-line py-1 text-right">Papers</th>
            </tr>
          </thead>
          <tbody>
            {(q.data?.nodes ?? []).map((n) => (
              <tr key={n.id}>
                <td className="border-b border-[var(--line-soft)] py-1">{n.label}</td>
                <td className="border-b border-[var(--line-soft)] py-1">{n.type}</td>
                <td className="border-b border-[var(--line-soft)] py-1 text-right font-mono">{n.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative border-[3px] border-line" style={{ background: "var(--viz-surface)" }}>
          <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Entity co-occurrence graph">
            {geo.links.map((l, i) => {
              const on = focus && (l.source === focus || l.target === focus);
              return (
                <line key={i} x1={l.s.x} y1={l.s.y} x2={l.t.x} y2={l.t.y}
                  stroke={on ? "var(--viz-text)" : "var(--viz-edge)"}
                  strokeWidth={Math.min(4, 1 + l.weight)} shapeRendering="crispEdges"
                  opacity={focus && !on ? 0.25 : 1} />
              );
            })}
            {geo.nodes.map((n) => {
              const dim = focus && n.id !== focus && !neighbours.has(n.id);
              return (
                <g key={n.id} opacity={dim ? 0.3 : 1} style={{ cursor: "pointer" }}
                  onMouseEnter={() => setHover(n)} onMouseLeave={() => setHover(null)}
                  onClick={() => {
                    setPicked((p) => (p === n.id ? null : n.id));
                    onPick?.(n.pmids);
                  }}>
                  {/* Hit target larger than the mark */}
                  <rect x={n.x! - n.size - 4} y={n.y! - n.size - 4} width={(n.size + 4) * 2} height={(n.size + 4) * 2} fill="transparent" />
                  <rect x={n.x! - n.size / 2} y={n.y! - n.size / 2} width={n.size} height={n.size}
                    fill={COLOR[n.type]} stroke="var(--viz-text)" strokeWidth={2} shapeRendering="crispEdges" />
                  {(labelled.has(n.id) || n.id === focus) && (
                    <text x={n.x!} y={n.y! - n.size / 2 - 4} textAnchor="middle" fontSize={10}
                      fill="var(--viz-text)" stroke="var(--viz-surface)" strokeWidth={3} paintOrder="stroke"
                      style={{ fontFamily: "var(--font-body)", fontWeight: 600 }}>
                      {n.label.length > 22 ? `${n.label.slice(0, 21)}…` : n.label}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          {hover && (
            <div className="viz-tip" style={{ left: `${(hover.x! / W) * 100}%`, top: `${(hover.y! / H) * 100}%`, transform: "translate(-50%, 14px)" }}>
              <strong>{hover.label}</strong> · {hover.type} · {hover.count} paper{hover.count === 1 ? "" : "s"}
            </div>
          )}
        </div>
      )}
      {pickedNode && (
        <p className="m-0 text-sm">
          <strong>{pickedNode.label}</strong> appears in {pickedNode.count} paper{pickedNode.count === 1 ? "" : "s"}:{" "}
          <span className="font-mono">{pickedNode.pmids.map((p) => `PMID ${p}`).join(", ")}</span>
        </p>
      )}
      <p className="muted m-0 text-xs">Annotations from NCBI PubTator3 (titles and abstracts). Click a node to see its papers.</p>
    </div>
  );
}
