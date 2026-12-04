import clsx from "clsx";
import { useRef, type KeyboardEvent } from "react";
import { Icon, type IconName } from "./Icon";

export type TabItem<T extends string> = { value: T; label: string; icon?: IconName };

/** Accessible tab list (arrow keys move between tabs). */
export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  className,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  className?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  const onKey = (e: KeyboardEvent, i: number) => {
    const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!dir) return;
    e.preventDefault();
    const next = (i + dir + items.length) % items.length;
    refs.current[next]?.focus();
    onChange(items[next].value);
  };

  return (
    <div role="tablist" aria-label={label} className={clsx("px-tabs", className)}>
      {items.map((item, i) => (
        <button
          key={item.value}
          ref={(el) => {
            refs.current[i] = el;
          }}
          role="tab"
          type="button"
          className="px-tab"
          aria-selected={item.value === value}
          tabIndex={item.value === value ? 0 : -1}
          onClick={() => onChange(item.value)}
          onKeyDown={(e) => onKey(e, i)}
        >
          {item.icon && <Icon name={item.icon} size={12} />}
          {item.label}
        </button>
      ))}
    </div>
  );
}
