import { useEffect, useRef, useState } from "react";
import { Button, Icon } from "../../components/pixel";

const CHAT = [
  ["md", "Markdown"],
  ["pdf", "PDF"],
  ["json", "JSON (re-importable)"],
] as const;
const CITES = [
  ["bibtex", "BibTeX"],
  ["ris", "RIS (Zotero, EndNote)"],
  ["csv", "CSV"],
] as const;

export function ExportMenu({ sessionId }: { sessionId: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const base = `/api/chat/sessions/${sessionId}`;
  return (
    <div className="relative" ref={ref}>
      <Button size="sm" icon="download" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        Export
      </Button>
      {open && (
        <div role="menu" className="px-panel absolute right-0 top-10 z-30 w-60 p-2">
          <p className="eyebrow m-0 px-2 pb-1">This chat</p>
          {CHAT.map(([fmt, label]) => (
            <a key={fmt} role="menuitem" href={`${base}/export?format=${fmt}`} download className="px-btn ghost sm w-full justify-start normal-case" onClick={() => setOpen(false)}>
              <Icon name="file" size={12} /> {label}
            </a>
          ))}
          <p className="eyebrow m-0 px-2 pb-1 pt-2">Citations</p>
          {CITES.map(([fmt, label]) => (
            <a key={fmt} role="menuitem" href={`${base}/citations?format=${fmt}`} download className="px-btn ghost sm w-full justify-start" onClick={() => setOpen(false)}>
              <Icon name="book" size={12} /> {label}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
