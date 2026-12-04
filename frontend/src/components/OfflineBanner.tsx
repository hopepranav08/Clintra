import { useSyncExternalStore } from "react";
import { Icon } from "./pixel";

function subscribe(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

export function OfflineBanner() {
  const online = useSyncExternalStore(subscribe, () => navigator.onLine, () => true);
  if (online) return null;
  return (
    <div
      role="alert"
      className="stripes sticky top-0 z-50 flex items-center justify-center gap-2 border-b-[3px] border-line bg-sun px-3 py-2 text-sm text-[var(--on-sun)]"
    >
      <Icon name="alert" size={14} />
      <span className="font-label text-xs uppercase">You're offline</span>
      <span>— answers and searches need a connection.</span>
    </div>
  );
}
