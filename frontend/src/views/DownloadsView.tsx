import { CheckCircle2, Download, FolderOpen, Play, RotateCw, Trash2, X, XCircle } from "lucide-react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import type { Track } from "../types/mmp";

export function DownloadsView() {
  const downloads = useAppStore((s) => s.downloads);

  const playDownloadedFile = (file: { name: string; stem: string; path: string }) => {
    const tr: Track = {
      id: `local:${file.path}`,
      title: file.stem,
      artist: "Downloaded Audio",
      duration: null,
      source: "Local",
      webpage_url: `local:${file.path}`,
      duration_label: "--:--",
    };
    api.playTrack(tr).catch(() => {});
  };

  return (
    <div className="flex flex-1 flex-col overflow-y-auto px-6 py-5 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
        <div>
          <h1 className="text-xl font-bold text-[var(--text-primary)]">Downloads & Offline Audio</h1>
          <p className="text-xs text-[var(--text-muted)]">Saving to: {downloads.download_dir}</p>
        </div>
        <div className="flex items-center gap-2">
          {downloads.tasks.length > 0 ? (
            <button
              type="button"
              onClick={() => api.clearDownloads().then(() => api.getDownloads()).catch(() => {})}
              className="rounded-lg bg-[var(--bg-sidebar)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-white border border-[var(--border-subtle)] cursor-pointer"
            >
              Clear Finished
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => api.openDownloadFolder().catch(() => {})}
            className="flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
          >
            <FolderOpen className="h-3.5 w-3.5" /> Open Folder
          </button>
        </div>
      </div>

      {/* Active & Recent Tasks */}
      {downloads.tasks.length > 0 ? (
        <section className="space-y-2">
          <h2 className="text-xs font-bold uppercase tracking-wider text-[var(--text-muted)]">
            Transfer Queue ({downloads.tasks.length})
          </h2>
          <div className="space-y-2">
            {downloads.tasks.map((task) => {
              const active = task.status === "downloading" || task.status === "processing" || task.status === "queued";
              return (
                <div
                  key={task.track.id}
                  className="rounded-xl bg-[var(--bg-sidebar)] p-3 border border-[var(--border-subtle)] space-y-2"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div dir="auto" className="truncate text-sm font-semibold text-[var(--text-primary)]">
                        {task.track.title}
                      </div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {task.status.toUpperCase()}
                        {task.speed ? ` · ${task.speed}` : ""}
                        {task.eta ? ` · ETA ${task.eta}` : ""}
                        {task.error ? ` · ${task.error}` : ""}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {task.status === "completed" ? (
                        <CheckCircle2 className="h-4 w-4 text-[var(--success)]" />
                      ) : task.status === "failed" || task.status === "cancelled" ? (
                        <button
                          type="button"
                          onClick={() => api.retryDownload(task.track.id).catch(() => {})}
                          className="flex items-center gap-1 rounded bg-[var(--bg-rail)] px-2.5 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--accent)] cursor-pointer"
                        >
                          <RotateCw className="h-3 w-3" /> Retry
                        </button>
                      ) : active ? (
                        <button
                          type="button"
                          onClick={() => api.cancelDownload(task.track.id).catch(() => {})}
                          className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      ) : (
                        <XCircle className="h-4 w-4 text-[var(--danger)]" />
                      )}
                    </div>
                  </div>

                  {active ? (
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-rail)]">
                      <div
                        className="h-full bg-[var(--accent)] transition-all duration-200"
                        style={{ width: `${Math.min(100, Math.max(4, task.percent))}%` }}
                      />
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* Downloaded Files on Disk */}
      <section className="space-y-2">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[var(--text-muted)]">
          Downloaded Files ({downloads.files.length})
        </h2>

        {downloads.files.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border-subtle)] py-12 text-xs text-[var(--text-muted)]">
            <Download className="mb-2 h-8 w-8 opacity-40" />
            <p>No downloaded audio files yet. Click Download on any song or playlist.</p>
          </div>
        ) : (
          <div className="space-y-1.5">
            {downloads.files.map((f) => (
              <div
                key={f.path}
                className="group flex items-center justify-between gap-3 rounded-xl bg-[var(--bg-sidebar)] px-3.5 py-2.5 hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)]"
              >
                <div className="min-w-0 flex-1">
                  <div dir="auto" className="truncate text-sm font-medium text-[var(--text-primary)]">
                    {f.name}
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)]">
                    {f.ext.toUpperCase()} · {f.size_mb} MB
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    title="Play Offline"
                    onClick={() => playDownloadedFile(f)}
                    className="rounded-lg bg-[var(--accent)] p-2 text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                  >
                    <Play className="h-3.5 w-3.5 fill-current" />
                  </button>
                  <button
                    type="button"
                    title="Show in Explorer"
                    onClick={() => api.showDownloadFile(f.path).catch(() => {})}
                    className="rounded-lg bg-[var(--bg-rail)] p-2 text-[var(--text-secondary)] hover:text-white cursor-pointer"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Delete File"
                    onClick={async () => {
                      await api.deleteDownloadFile(f.path);
                      const dl = await api.getDownloads();
                      useAppStore.setState({ downloads: dl });
                    }}
                    className="rounded-lg bg-[var(--bg-rail)] p-2 text-[var(--text-muted)] hover:bg-[var(--danger)]/20 hover:text-[var(--danger)] cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
