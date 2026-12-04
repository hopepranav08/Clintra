import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Button, Dots } from "../../components/pixel";
import { ApiError } from "../../lib/api";
import { trendsQuery } from "./queries";

const W = 340;
const H = 200;
const PAD = { top: 22, right: 6, bottom: 24, left: 38 };

function niceMax(v: number): number {
  if (v <= 5) return 5;
  const mag = 10 ** Math.floor(Math.log10(v));
  return Math.ceil(v / mag) * mag;
}

export function TrendsTab({ query }: { query: string | undefined }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const q = useQuery({ ...trendsQuery(query ?? ""), enabled: !!query });

  if (!query) return <p className="muted text-sm">Trends appear for research and hypothesis answers.</p>;
  if (q.isPending)
    return (
      <div className="grid place-items-center gap-2 py-10 text-center">
        <Dots />
        <p className="muted m-0 text-xs">Counting PubMed records year by year…</p>
      </div>
    );
  if (q.isError)
    return <p className="px-panel tone-red flat p-3 text-sm">{q.error instanceof ApiError ? q.error.message : "Trends unavailable."}</p>;

  const years = q.data.years;
  const max = niceMax(Math.max(...years.map((y) => y.count)));
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const step = plotW / years.length;
  const barW = Math.max(4, step - 2); // 2px surface gap between bars
  const y = (v: number) => PAD.top + plotH - (v / max) * plotH;
  const peak = years.reduce((a, b) => (b.count > a.count ? b : a));
  const last = years[years.length - 1];
  const total = years.reduce((s, x) => s + x.count, 0);

  return (
    <div className="viz-root space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-lg">PubMed records per year</h3>
          <p className="muted m-0 text-xs">
            <code className="font-mono">{q.data.query}</code> · {total.toLocaleString()} in {years.length} years
          </p>
        </div>
        <Button size="sm" variant="ghost" onClick={() => setTable((t) => !t)}>
          {table ? "Chart" : "Table"}
        </Button>
      </div>
      {table ? (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr>
              <th className="border-b-[3px] border-line py-1 text-left">Year</th>
              <th className="border-b-[3px] border-line py-1 text-right">Records</th>
            </tr>
          </thead>
          <tbody>
            {years.map((r) => (
              <tr key={r.year}>
                <td className="border-b border-[var(--line-soft)] py-1">
                  {r.year}
                  {r.year === q.data.partial_year && " (so far)"}
                </td>
                <td className="border-b border-[var(--line-soft)] py-1 text-right font-mono">{r.count.toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative border-[3px] border-line" style={{ background: "var(--viz-surface)" }}>
          <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img"
            aria-label={`Bar chart of PubMed records per year, peaking at ${peak.count} in ${peak.year}`}>
            <defs>
              <pattern id="partial" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="4" height="4" fill="var(--series-1)" opacity="0.35" />
                <rect width="2" height="4" fill="var(--series-1)" />
              </pattern>
            </defs>
            {[0, 0.5, 1].map((f) => (
              <g key={f}>
                <line x1={PAD.left} x2={W - PAD.right} y1={y(max * f)} y2={y(max * f)} stroke="var(--viz-grid)" shapeRendering="crispEdges" />
                <text x={PAD.left - 4} y={y(max * f) + 3} textAnchor="end" fontSize={9} fill="var(--viz-text-2)">
                  {(max * f).toLocaleString()}
                </text>
              </g>
            ))}
            {years.map((r, i) => {
              const x = PAD.left + i * step + 1;
              const partial = r.year === q.data.partial_year;
              return (
                <g key={r.year} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                  <rect x={x - 1} y={PAD.top} width={step} height={plotH} fill="transparent" />
                  <rect x={x} y={y(r.count)} width={barW} height={Math.max(0, PAD.top + plotH - y(r.count))}
                    fill={partial ? "url(#partial)" : "var(--series-1)"}
                    opacity={hover !== null && hover !== i ? 0.55 : 1} shapeRendering="crispEdges" />
                  {(r === peak || r === last) && (
                    <text x={x + barW / 2} y={y(r.count) - 4} textAnchor="middle" fontSize={9} fill="var(--viz-text)" fontWeight={600}>
                      {r.count.toLocaleString()}
                    </text>
                  )}
                  {(i % 2 === 0 || i === years.length - 1) && (
                    <text x={x + barW / 2} y={H - 8} textAnchor="middle" fontSize={9} fill="var(--viz-text-2)">
                      {String(r.year).slice(2)}
                    </text>
                  )}
                </g>
              );
            })}
            <line x1={PAD.left} x2={W - PAD.right} y1={PAD.top + plotH} y2={PAD.top + plotH} stroke="var(--viz-text)" strokeWidth={2} shapeRendering="crispEdges" />
          </svg>
          {hover !== null && (
            <div className="viz-tip" style={{ left: `${((PAD.left + hover * step + step / 2) / W) * 100}%`, top: 4, transform: "translateX(-50%)" }}>
              <strong>{years[hover].year}</strong>: {years[hover].count.toLocaleString()} records
              {years[hover].year === q.data.partial_year && " (year so far)"}
            </div>
          )}
        </div>
      )}
      <p className="muted m-0 text-xs">Striped bar: the current year is still in progress. Counts from PubMed E-utilities.</p>
    </div>
  );
}
