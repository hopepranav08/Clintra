import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Badge, Button, Dots, Icon, Panel } from "../../components/pixel";
import { api, apiFetch, ApiError, qs } from "../../lib/api";
import type { Cards } from "../../lib/types";
import { CompoundCardView, ProteinCardView } from "../chat/DataCards";

type Source = "pubchem" | "pdb" | "alphafold";
type Style = "stick" | "ballstick" | "sphere" | "cartoon";

function Viewer3D({ source, id }: { source: Source; id: string }) {
  const host = useRef<HTMLDivElement>(null);
  const viewer = useRef<any>(null);
  const [style, setStyle] = useState<Style>(source === "pubchem" ? "ballstick" : "cartoon");
  const [spin, setSpin] = useState(true);
  const [retro, setRetro] = useState(false);
  const [state, setState] = useState<{ status: "loading" | "ready" | "error"; message?: string; dim?: string }>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await apiFetch(`/api/molecules/structure${qs({ source, id })}`);
        const text = await res.text();
        const format = res.headers.get("X-Structure-Format") ?? "pdb";
        const $3Dmol = await import("3dmol");
        if (cancelled || !host.current) return;
        host.current.innerHTML = "";
        const v = $3Dmol.createViewer(host.current, { backgroundColor: "white" } as any);
        v.addModel(text, format === "sdf" ? "sdf" : format === "cif" ? "cif" : "pdb");
        viewer.current = v;
        setState({ status: "ready", dim: res.headers.get("X-Structure-Dimension") ?? undefined });
      } catch (e) {
        if (!cancelled) setState({ status: "error", message: e instanceof ApiError ? e.message : "Couldn't load the structure." });
      }
    })();
    return () => {
      cancelled = true;
      viewer.current?.clear?.();
      viewer.current = null;
    };
  }, [source, id]);

  useEffect(() => {
    const v = viewer.current;
    if (!v || state.status !== "ready") return;
    const styles: Record<Style, object> = {
      stick: { stick: { radius: 0.15, colorscheme: "Jmol" } },
      ballstick: { stick: { radius: 0.12, colorscheme: "Jmol" }, sphere: { scale: 0.25, colorscheme: "Jmol" } },
      sphere: { sphere: { colorscheme: "Jmol" } },
      cartoon: { cartoon: { color: "spectrum" } },
    };
    v.setStyle({}, styles[style]);
    v.removeAllLabels?.();
    v.setHoverable({}, true,
      (atom: any, view: any) => { if (!atom.label) atom.label = view.addLabel(`${atom.resn ?? ""} ${atom.elem}${atom.resi ? ` ${atom.resi}` : ""}`.trim(), { position: atom, backgroundColor: "#111", fontColor: "#ffe14d", fontSize: 11 }); },
      (atom: any, view: any) => { if (atom.label) { view.removeLabel(atom.label); delete atom.label; } });
    v.zoomTo();
    v.spin(spin ? "y" : false);
    v.render();
  }, [style, spin, state.status]);

  const isProtein = source !== "pubchem";
  return (
    <Panel title={`${source.toUpperCase()} · ${id}`} icon="cube" bodyClassName="p-3 space-y-3">
      <div className="flex flex-wrap gap-2">
        {(["stick", "ballstick", "sphere", ...(isProtein ? ["cartoon"] : [])] as Style[]).map((s) => (
          <Button key={s} size="sm" variant={style === s ? "solid" : "default"} onClick={() => setStyle(s)}>{s === "ballstick" ? "ball & stick" : s}</Button>
        ))}
        <Button size="sm" icon="bolt" variant={spin ? "solid" : "default"} onClick={() => setSpin((x) => !x)}>Spin</Button>
        <Button size="sm" variant={retro ? "sun" : "default"} onClick={() => setRetro((x) => !x)}>Retro</Button>
        <Button size="sm" icon="download" onClick={() => {
          const url = viewer.current?.pngURI?.();
          if (url) Object.assign(document.createElement("a"), { href: url, download: `clintra-${source}-${id}.png` }).click();
        }}>PNG</Button>
      </div>
      <div className="relative border-[3px] border-line bg-white" style={{ height: 460 }}>
        <div ref={host} className={retro ? "retro-render" : undefined} style={{ position: "absolute", inset: 0 }} />
        {state.status === "loading" && <div className="absolute inset-0 grid place-items-center"><Dots /></div>}
        {state.status === "error" && <p className="absolute inset-0 grid place-items-center p-6 text-center">{state.message}</p>}
      </div>
      <p className="muted m-0 text-xs">
        Drag to rotate, scroll to zoom, hover atoms for labels.{state.dim === "2d" && " PubChem has no 3D conformer for this compound, so a flat 2D layout is shown."}
        {source === "alphafold" && " AlphaFold models are predictions (CC BY 4.0, EMBL-EBI)."}
      </p>
    </Panel>
  );
}

export default function MoleculesPage() {
  const { source, id } = useParams();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const results = useQuery({
    queryKey: ["resolve", query],
    queryFn: () => api<Cards & { failures: string[] }>(`/api/molecules/resolve${qs({ q: query })}`),
    enabled: !!query,
  });
  const valid = source === "pubchem" || source === "pdb" || source === "alphafold";

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const t = q.trim();
    if (!t) return;
    if (/^[0-9][A-Za-z0-9]{3}$/.test(t)) return navigate(`/molecules/pdb/${t.toUpperCase()}`);
    if (/^\d{1,10}$/.test(t)) return navigate(`/molecules/pubchem/${t}`);
    setQuery(t);
  }

  return (
    <div className="page-enter mx-auto w-full max-w-6xl space-y-6 p-5 pb-16">
      <div>
        <p className="eyebrow">3D viewer</p>
        <h1 className="mt-2 text-5xl">Molecules</h1>
      </div>
      <form onSubmit={onSubmit} className="flex gap-2">
        <input className="px-input" placeholder="Drug name, PubChem CID or PDB ID — e.g. caffeine, 2244, 1M17" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Molecule search" />
        <Button type="submit" variant="sun" icon="search">Find</Button>
      </form>
      {valid && id && <Viewer3D key={`${source}-${id}`} source={source as Source} id={id} />}
      {!id && !query && (
        <div className="flex flex-wrap gap-2">
          {[["pubchem", "2244", "Aspirin"], ["pubchem", "2519", "Caffeine"], ["pdb", "1M17", "EGFR + erlotinib"], ["pdb", "4HHB", "Haemoglobin"], ["alphafold", "P00533", "EGFR (AlphaFold)"]].map(([s, i, label]) => (
            <Link key={i} to={`/molecules/${s}/${i}`} className="px-btn sm"><Icon name="cube" size={12} /> {label}</Link>
          ))}
        </div>
      )}
      {query && results.isPending && <Dots />}
      {results.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          {results.data.compounds.map((c) => <CompoundCardView key={c.cid} c={c} />)}
          {results.data.proteins.map((p) => <ProteinCardView key={p.query} p={p} />)}
          {!results.data.compounds.length && !results.data.proteins.length && <p className="muted">Nothing found for “{query}”.</p>}
          {results.data.failures.map((f) => <Badge key={f} tone="red">{f} unavailable</Badge>)}
        </div>
      )}
    </div>
  );
}
