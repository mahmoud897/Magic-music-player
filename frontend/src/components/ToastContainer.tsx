import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { useAppStore } from "../store/useAppStore";

export function ToastContainer() {
  const toasts = useAppStore((s) => s.toasts);
  const removeToast = useAppStore((s) => s.removeToast);

  if (toasts.length === 0) return null;

  return (
    <div className="pointer-events-none fixed bottom-24 right-5 z-50 flex flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          className="pointer-events-auto flex items-center gap-2.5 rounded-lg bg-[var(--bg-rail)] px-3.5 py-2.5 text-xs font-medium text-[var(--text-primary)] shadow-2xl border border-[var(--border-subtle)] max-w-sm"
        >
          {t.level === "success" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--success)]" />
          ) : t.level === "error" ? (
            <AlertCircle className="h-4 w-4 shrink-0 text-[var(--danger)]" />
          ) : (
            <Info className="h-4 w-4 shrink-0 text-[var(--accent)]" />
          )}
          <span className="flex-1 break-words">{t.message}</span>
          <button
            type="button"
            onClick={() => removeToast(t.id)}
            className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
