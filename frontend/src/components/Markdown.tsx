import { memo } from "react";
import ReactMarkdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

/** `[3]` / `[1, 4]` (not Markdown links) become `[n](#cite-n)` so they render as chips. */
export function linkCitations(text: string): string {
  return text.replace(/\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g, (_, nums: string) =>
    nums
      .split(/\s*,\s*/)
      .map((n) => `[${n}](#cite-${n})`)
      .join(""),
  );
}

function safeUrl(url: string): string {
  if (url.startsWith("#cite-")) return url;
  const cleaned = defaultUrlTransform(url);
  return /^https?:\/\//i.test(cleaned) ? cleaned : "";
}

export const Markdown = memo(function Markdown({
  text,
  onCite,
  activeCite,
}: {
  text: string;
  onCite?: (n: number) => void;
  activeCite?: number | null;
}) {
  const components: Components = {
    a({ href, children }) {
      if (href?.startsWith("#cite-")) {
        const n = Number(href.slice(6));
        return (
          <button
            type="button"
            className="cite-chip"
            aria-pressed={activeCite === n}
            aria-label={`Source ${n}`}
            onClick={() => onCite?.(n)}
          >
            {n}
          </button>
        );
      }
      if (!href) return <span>{children}</span>;
      return (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {children}
        </a>
      );
    },
  };
  return (
    <div className="prose-pixel">
      <ReactMarkdown remarkPlugins={[remarkGfm]} urlTransform={safeUrl} components={components} skipHtml>
        {linkCitations(text)}
      </ReactMarkdown>
    </div>
  );
});
