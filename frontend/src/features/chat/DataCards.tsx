import { Link } from "react-router";
import { Badge, Icon } from "../../components/pixel";
import type { Cards, CompoundCard, ProteinCard } from "../../lib/types";

const fmt = (v: number | null | undefined, unit = "") => (v === null || v === undefined ? "—" : `${v}${unit}`);

export function CompoundCardView({ c }: { c: CompoundCard }) {
  const props: [string, string][] = [
    ["Formula", c.formula ?? "—"],
    ["Mol. weight", fmt(c.molecular_weight, " g/mol")],
    ["XLogP", fmt(c.xlogp)],
    ["TPSA", fmt(c.tpsa, " Å²")],
    ["H-bond donors", fmt(c.hbd)],
    ["H-bond acceptors", fmt(c.hba)],
  ];
  return (
    <article className="px-panel flat overflow-hidden">
      <header className="flex items-center gap-2 border-b-[3px] border-line bg-sun px-3 py-1.5 text-[var(--on-sun)]">
        <Icon name="molecule" size={14} />
        <span className="font-label text-xs uppercase">Compound</span>
        <span className="font-mono ml-auto">CID {c.cid}</span>
      </header>
      <div className="grid gap-3 p-3 sm:grid-cols-[132px_1fr]">
        <img src={c.image_url} alt={`2D structure of ${c.name}`} width={132} height={132}
          className="border-2 border-line bg-white" loading="lazy" />
        <div className="min-w-0 space-y-2">
          <h4 className="text-xl">{c.name}</h4>
          {c.iupac_name && <p className="muted m-0 break-words text-xs">{c.iupac_name}</p>}
          <dl className="m-0 grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
            {props.map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2 border-b border-dashed border-[var(--line-soft)]">
                <dt className="muted">{k}</dt>
                <dd className="m-0 font-mono">{v}</dd>
              </div>
            ))}
          </dl>
          {c.smiles && (
            <p className="m-0 break-all text-xs">
              <span className="eyebrow">SMILES </span>
              <code className="font-mono">{c.smiles}</code>
            </p>
          )}
          {c.synonyms.length > 0 && (
            <p className="m-0 flex flex-wrap gap-1">
              {c.synonyms.slice(0, 5).map((s) => <Badge key={s}>{s}</Badge>)}
            </p>
          )}
        </div>
      </div>
      <footer className="flex flex-wrap gap-2 border-t-[3px] border-line p-2">
        <Link to={`/molecules/pubchem/${c.cid}`} className="px-btn sun sm"><Icon name="cube" size={12} /> Open in 3D</Link>
        <a href={c.downloads.sdf_3d} className="px-btn sm" target="_blank" rel="noopener noreferrer"><Icon name="download" size={12} /> SDF 3D</a>
        <a href={c.downloads.sdf_2d} className="px-btn sm" target="_blank" rel="noopener noreferrer"><Icon name="download" size={12} /> SDF 2D</a>
        <a href={c.downloads.json} className="px-btn sm" target="_blank" rel="noopener noreferrer"><Icon name="download" size={12} /> JSON</a>
        <a href={c.pubchem_url} className="px-btn ghost sm" target="_blank" rel="noopener noreferrer"><Icon name="external" size={12} /> PubChem</a>
      </footer>
    </article>
  );
}

export function ProteinCardView({ p }: { p: ProteinCard }) {
  return (
    <article className="px-panel flat overflow-hidden">
      <header className="flex items-center gap-2 border-b-[3px] border-line bg-[var(--tint-red)] px-3 py-1.5">
        <Icon name="dna" size={14} />
        <span className="font-label text-xs uppercase">Protein</span>
        {p.uniprot && (
          <a className="font-mono ml-auto" href={`https://www.uniprot.org/uniprotkb/${p.uniprot}`} target="_blank" rel="noopener noreferrer">
            UniProt {p.uniprot}
          </a>
        )}
      </header>
      <div className="space-y-3 p-3">
        <div>
          <h4 className="text-xl">{p.protein_name ?? p.query}</h4>
          <p className="muted m-0 text-xs">
            {[p.gene && `Gene ${p.gene}`, p.organism].filter(Boolean).join(" · ") || `Search: ${p.query}`}
          </p>
        </div>
        {p.structures.length > 0 ? (
          <ul className="m-0 space-y-2 p-0">
            {p.structures.map((s) => (
              <li key={s.pdb_id} className="flex list-none flex-wrap items-center gap-2 border-b border-dashed border-[var(--line-soft)] pb-2 text-sm">
                <a href={s.url} target="_blank" rel="noopener noreferrer" className="font-mono text-base">{s.pdb_id}</a>
                <span className="min-w-0 flex-1 truncate" title={s.title}>{s.title}</span>
                <Badge tone="cyan">{s.resolution ? `${s.resolution} Å` : (s.method ?? "—")}</Badge>
                <Link to={`/molecules/pdb/${s.pdb_id}`} className="px-btn sm"><Icon name="cube" size={12} /> 3D</Link>
                <a href={s.download_pdb} className="px-btn ghost sm" aria-label={`Download ${s.pdb_id} PDB file`}><Icon name="download" size={12} /> PDB</a>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted m-0 text-sm">No experimental structures found in the PDB.</p>
        )}
        {p.alphafold && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone="lavender">AlphaFold</Badge>
            <span className="font-mono">{p.alphafold.entry_id}</span>
            {p.alphafold.plddt !== null && <span className="muted">mean pLDDT {p.alphafold.plddt.toFixed(1)}</span>}
            {p.uniprot && (
              <Link to={`/molecules/alphafold/${p.uniprot}`} className="px-btn sm ml-auto"><Icon name="cube" size={12} /> 3D model</Link>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

export function DataCards({ cards }: { cards?: Cards | null }) {
  if (!cards || (!cards.compounds.length && !cards.proteins.length)) return null;
  return (
    <div className="space-y-3">
      {cards.compounds.map((c) => <CompoundCardView key={c.cid} c={c} />)}
      {cards.proteins.map((p) => <ProteinCardView key={p.query} p={p} />)}
    </div>
  );
}
