import { Compass, Disc3, Download, FileMusic, Home, Library, Play, Plus, Search, Settings } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";

export function CommandPalette() {
  const open = useAppStore((s) => s.commandPaletteOpen);
  const setOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const playlists = useAppStore((s) => s.playlists);
  const recentPlays = useAppStore((s) => s.recentPlays);
  const favorites = useAppStore((s) => s.favorites);
  const setRoute = useAppStore((s) => s.setRoute);
  const runSearch = useAppStore((s) => s.runSearch);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const setImportModalOpen = useAppStore((s) => s.setImportModalOpen);

  const [query, setQuery] = useState("");

  useEffect(() => {
    if (open) setQuery("");
  }, [open]);

  if (!open) return null;

  const q = query.trim().toLowerCase();

  const actions = [
    { id: "home", label: "Go to Home", icon: Home, run: () => setRoute({ view: "home" }) },
    { id: "search", label: "Go to Search", icon: Compass, run: () => setRoute({ view: "search" }) },
    { id: "library", label: "Go to Favorites & Library", icon: Library, run: () => setRoute({ view: "library" }) },
    { id: "downloads", label: "Go to Downloads", icon: Download, run: () => setRoute({ view: "downloads" }) },
    { id: "local", label: "Go to Local Music", icon: FileMusic, run: () => setRoute({ view: "local" }) },
    { id: "import", label: "Import Spotify / YT / SC Playlist", icon: Plus, run: () => setImportModalOpen(true) },
    { id: "settings", label: "Open Settings", icon: Settings, run: () => setSettingsOpen(true, "appearance") },
  ].filter((a) => !q || a.label.toLowerCase().includes(q));

  const matchedPlaylists = playlists.filter((p) => !q || p.name.toLowerCase().includes(q)).slice(0, 6);

  const seenTracks = new Set<string>();
  const matchedTracks = [...favorites, ...recentPlays]
    .filter((t) => {
      if (seenTracks.has(t.id)) return false;
      seenTracks.add(t.id);
      if (!q) return true;
      return t.title.toLowerCase().includes(q) || t.artist.toLowerCase().includes(q);
    })
    .slice(0, 6);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 pt-20 p-4 backdrop-blur-xs"
      onClick={() => setOpen(false)}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl overflow-hidden rounded-2xl bg-[var(--bg-sidebar)] shadow-2xl border border-[var(--border-subtle)]"
      >
        <div className="flex items-center gap-3 px-4 py-3 border-b border-[var(--border-subtle)] bg-[var(--bg-rail)]">
          <Search className="h-4 w-4 text-[var(--text-muted)]" />
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                setOpen(false);
                runSearch(query.trim());
              }
            }}
            placeholder="Jump to playlist, track, action — or press Enter to search online..."
            className="flex-1 bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
          <kbd className="rounded bg-[var(--bg-stage)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">ESC</kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-2 space-y-3 text-xs">
          {query.trim() ? (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                runSearch(query.trim());
              }}
              className="flex w-full items-center gap-2.5 rounded-lg bg-[var(--accent-soft)] px-3 py-2 font-semibold text-[var(--accent)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
            >
              <Search className="h-4 w-4" />
              Search YouTube, YT Music & SoundCloud for "{query.trim()}"
            </button>
          ) : null}

          {matchedPlaylists.length > 0 ? (
            <div>
              <div className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                Playlists
              </div>
              {matchedPlaylists.map((pl) => (
                <button
                  key={pl.id}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    setRoute({ view: "playlist", playlistId: pl.id });
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <span className="flex items-center gap-2 truncate">
                    <Disc3 className="h-3.5 w-3.5 text-[var(--accent)]" />
                    <span dir="auto" className="truncate">{pl.name}</span>
                  </span>
                  <span className="text-[11px] text-[var(--text-muted)]">{pl.track_count} tracks</span>
                </button>
              ))}
            </div>
          ) : null}

          {matchedTracks.length > 0 ? (
            <div>
              <div className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                Saved & Recent Tracks
              </div>
              {matchedTracks.map((tr) => (
                <button
                  key={tr.id}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    api.playTrack(tr).catch(() => {});
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <Play className="h-3.5 w-3.5 shrink-0 text-[var(--success)]" />
                    <span dir="auto" className="truncate font-medium text-[var(--text-primary)]">{tr.title}</span>
                    <span dir="auto" className="truncate text-[var(--text-muted)]">— {tr.artist}</span>
                  </span>
                  <span className="text-[11px] text-[var(--text-muted)] shrink-0">{tr.duration_label}</span>
                </button>
              ))}
            </div>
          ) : null}

          {actions.length > 0 ? (
            <div>
              <div className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                Quick Actions
              </div>
              {actions.map((act) => {
                const Icon = act.icon;
                return (
                  <button
                    key={act.id}
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      act.run();
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <Icon className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                    <span>{act.label}</span>
                  </button>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
