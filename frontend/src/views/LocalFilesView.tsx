import { FolderPlus, Play, RefreshCw, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { TrackList } from "../components/TrackList";
import { useAppStore } from "../store/useAppStore";

export function LocalFilesView() {
  const folders = useAppStore((s) => s.localFolders);
  const tracks = useAppStore((s) => s.localTracks);
  const [filter, setFilter] = useState("");
  const [scanning, setScanning] = useState(false);

  const filtered = filter.trim()
    ? tracks.filter(
        (t) =>
          t.title.toLowerCase().includes(filter.toLowerCase()) ||
          t.artist.toLowerCase().includes(filter.toLowerCase())
      )
    : tracks;

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="px-6 py-4 border-b border-[var(--border-subtle)] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)]">Local Music Library</h1>
            <p className="text-xs text-[var(--text-muted)]">
              Play MP3, FLAC, M4A, WAV & Opus files from your PC with 0ms latency.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={async () => {
                const picked = await api.pickFolder();
                if (picked.path) {
                  setScanning(true);
                  await api.addLocalFolder(picked.path).finally(() => setScanning(false));
                }
              }}
              className="flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              <FolderPlus className="h-3.5 w-3.5" /> Add Music Folder
            </button>
            <button
              type="button"
              disabled={scanning}
              onClick={async () => {
                setScanning(true);
                await api.scanLocalFiles().finally(() => setScanning(false));
              }}
              className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-medium text-[var(--text-secondary)] hover:text-white border border-[var(--border-subtle)] cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} /> Rescan
            </button>
          </div>
        </div>

        {folders.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2">
            {folders.map((f) => (
              <div
                key={f.path}
                className="flex items-center gap-2 rounded-lg bg-[var(--bg-sidebar)] px-2.5 py-1 text-xs text-[var(--text-secondary)] border border-[var(--border-subtle)]"
              >
                <span className="max-w-xs truncate">{f.path}</span>
                <button
                  type="button"
                  onClick={() => api.removeLocalFolder(f.path).catch(() => {})}
                  className="text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            ))}
          </div>
        ) : null}

        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 ring-1 ring-[var(--border-subtle)]">
            <Search className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            <input
              type="text"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter local tracks..."
              className="w-56 bg-transparent text-xs text-[var(--text-primary)] outline-none"
            />
          </div>
          {filtered.length > 0 ? (
            <button
              type="button"
              onClick={() => api.playTrack(filtered[0], filtered, 0).catch(() => {})}
              className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-sidebar)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--accent)] border border-[var(--border-subtle)] cursor-pointer"
            >
              <Play className="h-3.5 w-3.5 fill-current" /> Play All ({filtered.length})
            </button>
          ) : null}
        </div>
      </div>

      <TrackList
        tracks={filtered}
        emptyText="No local folders added yet. Click 'Add Music Folder' to scan your PC music."
      />
    </div>
  );
}
