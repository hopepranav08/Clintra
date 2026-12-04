import { Icon } from "./pixel";

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="grid h-9 w-9 place-items-center border-[3px] border-line bg-sun text-[var(--on-sun)] shadow-[3px_3px_0_0_var(--shadow)]">
        <Icon name="flask" size={18} />
      </span>
      {!compact && (
        <span className="font-display text-2xl font-bold leading-none tracking-wide">CLINTRA</span>
      )}
    </span>
  );
}
