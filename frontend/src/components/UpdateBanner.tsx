import { Download, ExternalLink, Sparkles, X } from "lucide-react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";

export function UpdateBanner() {
  const updateInfo = useAppStore((s) => s.updateInfo);
  const updateBannerHidden = useAppStore((s) => s.updateBannerHidden);
  const settings = useAppStore((s) => s.settings);
  const dismissUpdate = useAppStore((s) => s.dismissUpdate);
  const addToast = useAppStore((s) => s.addToast);

  if (!updateInfo || !updateInfo.update_available || updateBannerHidden) {
    return null;
  }

  if (
    settings?.dismissed_update_version &&
    settings.dismissed_update_version === updateInfo.latest_version
  ) {
    return null;
  }

  const firstNoteLine = (updateInfo.release_notes || "")
    .split(/\r?\n/)
    .map((l) => l.replace(/^#+\s*/, "").replace(/^[-*]\s*/, "").trim())
    .find((l) => l.length > 0);

  const openUrl = async (url: string) => {
    try {
      await api.openExternalUrl(url);
    } catch {
      window.open(url, "_blank", "noopener,noreferrer");
      addToast("Opened update link in browser", "info");
    }
  };

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--accent)]/35 bg-gradient-to-r from-[var(--accent)]/20 via-[#0ea5e9]/15 to-[var(--bg-sidebar)] px-4 py-2 text-xs select-none">
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white shadow-sm">
          <Sparkles className="h-3 w-3" /> Update
        </span>
        <div className="min-w-0 truncate text-[var(--text-primary)]">
          <span className="font-bold">Voltra v{updateInfo.latest_version}</span>
          <span className="text-[var(--text-secondary)]">
            {firstNoteLine ? ` — ${firstNoteLine}` : " is ready to download from GitHub Releases."}
          </span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          onClick={() => openUrl(updateInfo.download_url || updateInfo.release_url)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] transition-colors cursor-pointer"
        >
          <Download className="h-3 w-3" /> Download
        </button>
        <button
          type="button"
          onClick={() => openUrl(updateInfo.release_url)}
          className="inline-flex items-center gap-1 rounded-lg bg-[var(--bg-rail)]/80 px-2.5 py-1 text-[11px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
        >
          <ExternalLink className="h-3 w-3" /> Notes
        </button>
        <button
          type="button"
          onClick={() => dismissUpdate(true)}
          className="rounded-lg px-2 py-1 text-[11px] font-medium text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          Skip
        </button>
        <button
          type="button"
          title="Remind me next launch"
          onClick={() => dismissUpdate(false)}
          className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
