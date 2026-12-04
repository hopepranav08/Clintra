import clsx from "clsx";

export type Stage = "idle" | "planning" | "searching" | "ranking" | "writing" | "saving" | "done";

const FILLED: Record<Stage, number> = {
  idle: 0,
  planning: 2,
  searching: 4,
  ranking: 5,
  writing: 7,
  saving: 8,
  done: 8,
};

export function ProgressBar({ stage, label }: { stage: Stage; label?: string }) {
  const filled = FILLED[stage] ?? 0;
  const busy = stage !== "done" && stage !== "idle";
  return (
    <div
      className={clsx("px-progress", busy && "busy")}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={8}
      aria-valuenow={filled}
      aria-label={label ?? "Progress"}
    >
      {Array.from({ length: 8 }, (_, i) => (
        <i key={i} className={i < filled ? "on" : undefined} />
      ))}
    </div>
  );
}
