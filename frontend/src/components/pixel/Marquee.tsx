/** Sun-yellow ticker band. Items are duplicated so the loop is seamless. */
export function Marquee({ items, label = "Data sources" }: { items: string[]; label?: string }) {
  return (
    <div className="px-marquee" aria-label={label}>
      <div className="px-marquee-track">
        {[...items, ...items].map((item, i) => (
          <span key={i} aria-hidden={i >= items.length || undefined}>
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}
