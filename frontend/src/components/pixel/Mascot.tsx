import clsx from "clsx";
import { memo } from "react";

/**
 * "Fizz", Clintra's flask mascot. 16×16 pixel sprite, one frame per mood.
 * k ink outline · w glass · s shine · g liquid · G deep liquid · b bubble · c cheek
 */
const BASE_TOP = [
  "......kkkk......",
  "......kwsk......",
  "......kwwk......",
  ".....kkwwkk.....",
  "....kwwwwwwk....",
  "...kwwwwwwwwk...",
];
const LIQUID = [
  ".kgggggggggggggk",
  "kgggbggggggggggk",
  "kgggggggggbggggk",
  "kGgggggggggggGgk",
  ".kGggggggggggGk.",
  "..kkGGGGGGGGkk..",
  "....kkkkkkkk....",
];

const FACES = {
  idle: ["..kwwkwwwwkwwk..", "..kwwkwwwwkwwk..", ".kwcwwwkkwwwcwk."],
  thinking: ["..kwwkwwwwkwwk..", "..kwwwwwwwwwwk..", ".kwcwwwwkkwwcwk."],
  found: ["..kwwwwwwwwwwk..", "..kwkwkwwkwkwk..", ".kwcwwkkkkwwcwk."],
  error: ["..kwkwkwwkwkwk..", "..kwwkwwwwkwwk..", ".kwcwwkkkkwwcwk."],
} as const;

export type Mood = keyof typeof FACES;

export const MASCOT_FRAMES: Record<Mood, string[]> = Object.fromEntries(
  Object.entries(FACES).map(([mood, face]) => [mood, [...BASE_TOP, ...face, ...LIQUID]]),
) as Record<Mood, string[]>;

// Sprites keep a fixed palette in both themes, like real pixel art.
const COLORS: Record<string, string> = {
  k: "#111111",
  w: "#fdfcf6",
  s: "#ffffff",
  g: "#3fa34d",
  G: "#2a7a36",
  b: "#fdfcf6",
  c: "#f28ab8",
};

function rects(rows: string[], mood: Mood) {
  const out: { x: number; y: number; w: number; fill: string }[] = [];
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      const ch = row[x];
      if (ch === ".") {
        x += 1;
        continue;
      }
      const start = x;
      while (x < row.length && row[x] === ch) x += 1;
      let fill = COLORS[ch];
      if (mood === "error" && (ch === "g" || ch === "G")) {
        fill = ch === "g" ? "#e0483f" : "#a8302a";
      }
      out.push({ x: start, y, w: x - start, fill });
    }
  });
  return out;
}

const RECTS = Object.fromEntries(
  (Object.keys(MASCOT_FRAMES) as Mood[]).map((m) => [m, rects(MASCOT_FRAMES[m], m)]),
) as Record<Mood, ReturnType<typeof rects>>;

export const Mascot = memo(function Mascot({
  mood = "idle",
  size = 64,
  className,
  label = "Fizz the flask",
}: {
  mood?: Mood;
  size?: number;
  className?: string;
  label?: string;
}) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      shapeRendering="crispEdges"
      role="img"
      aria-label={label}
      className={clsx("mascot", `mood-${mood}`, mood !== "error" && "float", className)}
    >
      {RECTS[mood].map((r, i) => (
        <rect key={i} x={r.x} y={r.y} width={r.w} height={1} fill={r.fill} />
      ))}
      {mood === "found" && (
        <g fill="#ffd21f" className="mascot-sparkle">
          <rect x={13} y={1} width={1} height={3} />
          <rect x={12} y={2} width={3} height={1} />
          <rect x={1} y={4} width={1} height={1} />
        </g>
      )}
      {mood === "thinking" && (
        <g className="mascot-bubbles" fill="#fdfcf6" stroke="#111111" strokeWidth={0.25}>
          <rect x={11} y={2} width={1} height={1} />
          <rect x={13} y={0} width={2} height={2} />
        </g>
      )}
    </svg>
  );
});
