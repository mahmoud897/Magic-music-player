import { FileUp, Link2, Loader2, Music, Plus, X } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";

export function ImportPlaylistModal() {
  const open = useAppStore((s) => s.importModalOpen);
  const setOpen = useAppStore((s) => s.setImportModalOpen);
  const setRoute = useAppStore((s) => s.setRoute);
  const addToast = useAppStore((s) => s.addToast);

  const [tab, setTab] = useState<"import" | "create">("import");
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleImportUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.importPlaylistUrl(url.trim());
      setOpen(false);
      setUrl("");
      setRoute({ view: "playlist", playlistId: res.playlist.id });
    } catch (err: any) {
      setError(err?.message || "Failed to import playlist");
    } finally {
      setLoading(false);
    }
  };

  const handleImportFile = async () => {
    setLoading(true);
    setError(null);
    try {
      const picked = await api.pickFile();
      if (!picked?.content) {
        setLoading(false);
        return;
      }
      const res = await api.importPlaylistFile(picked.content, picked.filename || "playlist.m3u8");
      setOpen(false);
      setRoute({ view: "playlist", playlistId: res.playlist.id });
    } catch (err: any) {
      setError(err?.message || "Failed to import file");
    } finally {
      setLoading(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.createPlaylist(name.trim(), description.trim());
      setOpen(false);
      setName("");
      setDescription("");
      addToast(`Created playlist "${res.playlist.name}"`, "success");
      setRoute({ view: "playlist", playlistId: res.playlist.id });
    } catch (err: any) {
      setError(err?.message || "Could not create playlist");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
      onClick={() => !loading && setOpen(false)}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-2xl bg-[var(--bg-sidebar)] p-5 shadow-2xl border border-[var(--border-subtle)]"
      >
        <div className="flex items-center justify-between pb-3 border-b border-[var(--border-subtle)]">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--accent)] text-white">
              <Music className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">Playlists & Ad-Free Import</h2>
              <p className="text-xs text-[var(--text-muted)]">
                Import from Spotify, YouTube, YT Music, SoundCloud, Deezer, or Apple Music
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => setOpen(false)}
            className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 flex gap-2 rounded-lg bg-[var(--bg-rail)] p-1">
          <button
            type="button"
            onClick={() => setTab("import")}
            className={`flex-1 rounded-md py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
              tab === "import" ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
            }`}
          >
            Import from Platform Link / File
          </button>
          <button
            type="button"
            onClick={() => setTab("create")}
            className={`flex-1 rounded-md py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
              tab === "create" ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
            }`}
          >
            Create Empty Playlist
          </button>
        </div>

        {error ? (
          <div className="mt-3 rounded-lg bg-[var(--danger)]/15 px-3 py-2 text-xs text-[var(--danger)]">
            {error}
          </div>
        ) : null}

        {tab === "import" ? (
          <form onSubmit={handleImportUrl} className="mt-4 space-y-3">
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                Playlist / Album URL
              </label>
              <div className="flex items-center gap-2 rounded-lg bg-[var(--bg-input)] px-3 py-2 ring-1 ring-[var(--border-subtle)] focus-within:ring-[var(--accent)]">
                <Link2 className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
                <input
                  type="text"
                  autoFocus
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://open.spotify.com/playlist/... or YouTube / SoundCloud / Deezer"
                  className="w-full bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                />
              </div>
              <p className="mt-1.5 text-[11px] text-[var(--text-muted)]">
                Tracks are automatically matched to ad-free audio streams (YT Music / YouTube / SoundCloud).
              </p>
            </div>

            <div className="flex items-center justify-between pt-2">
              <button
                type="button"
                disabled={loading}
                onClick={handleImportFile}
                className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-stage)] px-3 py-2 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <FileUp className="h-3.5 w-3.5" />
                Import .M3U8 / .JSON
              </button>

              <button
                type="submit"
                disabled={loading || !url.trim()}
                className="flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
              >
                {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                {loading ? "Importing..." : "Import Playlist"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleCreate} className="mt-4 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                Playlist Name
              </label>
              <input
                type="text"
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Deep Focus, Office Vibes..."
                className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-2 text-sm text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)] focus:ring-[var(--accent)]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                Description (optional)
              </label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Notes about this playlist"
                className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-2 text-sm text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)] focus:ring-[var(--accent)]"
              />
            </div>
            <div className="flex justify-end pt-2">
              <button
                type="submit"
                disabled={loading || !name.trim()}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
              >
                Create Playlist
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
