import {
  Compass,
  Disc3,
  Download,
  FileMusic,
  Home,
  Library,
  ListMusic,
  Mic2,
  Minimize2,
  Pause,
  Play,
  Plus,
  Search,
  Settings,
  Shuffle,
  SkipForward,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  sublabel?: string;
  rightText?: string;
  icon: React.ComponentType<{ className?: string }>;
  iconClass?: string;
  accent?: boolean;
  run: () => void;
}

export function CommandPalette() {
  const open = useAppStore((s) => s.commandPaletteOpen);
  const setOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const playlists = useAppStore((s) => s.playlists);
  const recentPlays = useAppStore((s) => s.recentPlays);
  const favorites = useAppStore((s) => s.favorites);
  const playbackPaused = useAppStore((s) => s.playback.paused);
  const setRoute = useAppStore((s) => s.setRoute);
  const runSearch = useAppStore((s) => s.runSearch);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const setImportModalOpen = useAppStore((s) => s.setImportModalOpen);
  const toggleRightPanel = useAppStore((s) => s.toggleRightPanel);

  const [query, setQuery] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setSelectedIdx(0);
    }
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const q = query.trim().toLowerCase();
    const out: PaletteItem[] = [];

    if (query.trim()) {
      out.push({
        id: "online-search",
        group: "Search",
        label: `Search YouTube, YT Music & SoundCloud for "${query.trim()}"`,
        icon: Search,
        accent: true,
        run: () => runSearch(query.trim()),
      });
    }

    const matchedPlaylists = playlists
      .filter((p) => !q || p.name.toLowerCase().includes(q))
      .slice(0, 6);
    for (const pl of matchedPlaylists) {
      out.push({
        id: `pl-${pl.id}`,
        group: "Playlists",
        label: pl.name,
        rightText: `${pl.track_count} tracks`,
        icon: Disc3,
        iconClass: "text-[var(--accent)]",
        run: () => setRoute({ view: "playlist", playlistId: pl.id }),
      });
    }

    const seenTracks = new Set<string>();
    const matchedTracks = [...favorites, ...recentPlays]
      .filter((t) => {
        if (seenTracks.has(t.id)) return false;
        seenTracks.add(t.id);
        if (!q) return true;
        return t.title.toLowerCase().includes(q) || t.artist.toLowerCase().includes(q);
      })
      .slice(0, 6);
    for (const tr of matchedTracks) {
      out.push({
        id: `tr-${tr.id}`,
        group: "Saved & Recent Tracks",
        label: tr.title,
        sublabel: tr.artist,
        rightText: tr.duration_label,
        icon: Play,
        iconClass: "text-[var(--success)]",
        run: () => {
          api.playTrack(tr).catch(() => {});
        },
      });
    }

    const actions: PaletteItem[] = [
      {
        id: "play-pause",
        group: "Playback & Quick Actions",
        label: playbackPaused ? "Resume Playback" : "Pause Playback",
        icon: playbackPaused ? Play : Pause,
        run: () => {
          api.togglePause().catch(() => {});
        },
      },
      {
        id: "next-track",
        group: "Playback & Quick Actions",
        label: "Next Track",
        icon: SkipForward,
        run: () => {
          api.next().catch(() => {});
        },
      },
      {
        id: "shuffle",
        group: "Playback & Quick Actions",
        label: "Toggle Shuffle",
        icon: Shuffle,
        run: () => {
          api.toggleShuffle().catch(() => {});
        },
      },
      {
        id: "toggle-lyrics",
        group: "Playback & Quick Actions",
        label: "Toggle Lyrics Panel",
        icon: Mic2,
        run: () => toggleRightPanel("lyrics"),
      },
      {
        id: "toggle-queue",
        group: "Playback & Quick Actions",
        label: "Toggle Queue Panel",
        icon: ListMusic,
        run: () => toggleRightPanel("queue"),
      },
      {
        id: "mini-player",
        group: "Playback & Quick Actions",
        label: "Switch to Mini Player",
        icon: Minimize2,
        run: () => {
          api.toggleMiniPlayer(true).catch(() => {});
        },
      },
      { id: "home", group: "Navigation", label: "Go to Home", icon: Home, run: () => setRoute({ view: "home" }) },
      { id: "search", group: "Navigation", label: "Go to Search", icon: Compass, run: () => setRoute({ view: "search" }) },
      { id: "library", group: "Navigation", label: "Go to Favorites & Library", icon: Library, run: () => setRoute({ view: "library" }) },
      { id: "downloads", group: "Navigation", label: "Go to Downloads", icon: Download, run: () => setRoute({ view: "downloads" }) },
      { id: "local", group: "Navigation", label: "Go to Local Music", icon: FileMusic, run: () => setRoute({ view: "local" }) },
      { id: "import", group: "Navigation", label: "Import Spotify / YT / SC Playlist", icon: Plus, run: () => setImportModalOpen(true) },
      { id: "settings", group: "Navigation", label: "Open Settings", icon: Settings, run: () => setSettingsOpen(true, "appearance") },
    ].filter((a) => !q || a.label.toLowerCase().includes(q));

    out.push(...actions);
    return out;
  }, [
    query,
    playlists,
    favorites,
    recentPlays,
    playbackPaused,
    runSearch,
    setRoute,
    setSettingsOpen,
    setImportModalOpen,
    toggleRightPanel,
  ]);

  useEffect(() => {
    setSelectedIdx(0);
  }, [query]);

  useEffect(() => {
    const el = itemRefs.current[selectedIdx];
    if (el) {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [selectedIdx]);

  if (!open) return null;

  const activate = (item: PaletteItem | undefined) => {
    if (!item) return;
    setOpen(false);
    item.run();
  };

  // Group items while preserving flat index for keyboard highlight
  const grouped: Array<{ group: string; entries: Array<{ item: PaletteItem; flatIdx: number }> }> = [];
  items.forEach((item, flatIdx) => {
    let bucket = grouped.find((g) => g.group === item.group);
    if (!bucket) {
      bucket = { group: item.group, entries: [] };
      grouped.push(bucket);
    }
    bucket.entries.push({ item, flatIdx });
  });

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
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSelectedIdx((i) => (items.length ? (i + 1) % items.length : 0));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSelectedIdx((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                activate(items[selectedIdx] || items[0]);
              }
            }}
            placeholder="Jump to playlist, track, command — ↑↓ to navigate, Enter to run..."
            className="flex-1 bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
          <kbd className="rounded bg-[var(--bg-stage)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">ESC</kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-2 space-y-3 text-xs">
          {grouped.map((sec) => (
            <div key={sec.group}>
              {sec.group !== "Search" ? (
                <div className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                  {sec.group}
                </div>
              ) : null}
              <div className="space-y-0.5">
                {sec.entries.map(({ item, flatIdx }) => {
                  const Icon = item.icon;
                  const active = flatIdx === selectedIdx;
                  return (
                    <button
                      key={item.id}
                      ref={(el) => {
                        itemRefs.current[flatIdx] = el;
                      }}
                      type="button"
                      onMouseEnter={() => setSelectedIdx(flatIdx)}
                      onClick={() => activate(item)}
                      className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 cursor-pointer transition-colors ${
                        active
                          ? "bg-[var(--accent)] text-white"
                          : item.accent
                          ? "bg-[var(--accent-soft)] font-semibold text-[var(--accent)]"
                          : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <Icon
                          className={`h-3.5 w-3.5 shrink-0 ${
                            active ? "text-white" : item.iconClass || "text-[var(--text-muted)]"
                          }`}
                        />
                        <span dir="auto" className="truncate font-medium">
                          {item.label}
                        </span>
                        {item.sublabel ? (
                          <span
                            dir="auto"
                            className={`truncate ${active ? "text-white/80" : "text-[var(--text-muted)]"}`}
                          >
                            — {item.sublabel}
                          </span>
                        ) : null}
                      </span>
                      {item.rightText ? (
                        <span className={`text-[11px] shrink-0 ${active ? "text-white/80" : "text-[var(--text-muted)]"}`}>
                          {item.rightText}
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
