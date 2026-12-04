import { memo } from "react";
import { ICONS, type IconName } from "./icons";

type Props = {
  name: IconName;
  size?: number;
  label?: string;
  className?: string;
};

function pathFor(rows: readonly string[]): string {
  // Merge horizontal runs into one rect each: far fewer SVG nodes than per-pixel rects.
  let d = "";
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      if (row[x] !== "#") {
        x += 1;
        continue;
      }
      const start = x;
      while (x < row.length && row[x] === "#") x += 1;
      d += `M${start} ${y}h${x - start}v1h-${x - start}z`;
    }
  });
  return d;
}

const PATHS = Object.fromEntries(
  Object.entries(ICONS).map(([k, rows]) => [k, pathFor(rows)]),
) as Record<IconName, string>;

export const Icon = memo(function Icon({ name, size = 16, label, className }: Props) {
  return (
    <svg
      viewBox="0 0 12 12"
      width={size}
      height={size}
      shapeRendering="crispEdges"
      className={className}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      style={{ flex: "none" }}
    >
      <path d={PATHS[name]} fill="currentColor" />
    </svg>
  );
});

export type { IconName };
