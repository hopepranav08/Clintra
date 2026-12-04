import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { Button } from "./Button";
import { Icon, type IconName } from "./Icon";

type Tone = "info" | "success" | "error";
type ToastItem = { id: number; message: string; tone: Tone };
type Ctx = { toast: (message: string, tone?: Tone) => void };

const ToastContext = createContext<Ctx>({ toast: () => {} });

const ICON: Record<Tone, IconName> = { info: "spark", success: "check", error: "alert" };
const TONE: Record<Tone, string> = { info: "", success: "tone-lime", error: "tone-red" };

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((t) => t.id !== id)), []);
  const toast = useCallback(
    (message: string, tone: Tone = "info") => {
      const id = Date.now() + Math.random();
      setItems((xs) => [...xs.slice(-3), { id, message, tone }]);
      window.setTimeout(() => dismiss(id), tone === "error" ? 7000 : 4000);
    },
    [dismiss],
  );
  const value = useMemo(() => ({ toast }), [toast]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="px-toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`px-panel px-toast flex items-start gap-3 p-3 ${TONE[t.tone]}`}>
            <Icon name={ICON[t.tone]} size={18} />
            <p className="m-0 flex-1 text-sm">{t.message}</p>
            <Button size="sm" variant="ghost" icon="close" aria-label="Dismiss" onClick={() => dismiss(t.id)} />
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
