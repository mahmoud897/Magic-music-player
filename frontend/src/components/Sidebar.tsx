import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Flame,
  Heart,
  Link2,
  Pin,
  Plus,
  Search,
  Settings,
  Sliders,
  Zap,
} from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import type { Track } from "../types/mmp";
import { sourceBadgeMeta } from "../utils/format";

export function Sidebar() {
  const route = useAppStore((s) => s.route);
  const setRoute = useAppStore((s) => s.setRoute);
  const playlists = useAppStore((s) => s.playlists);
  const settings = useAppStore((s) => s.settings);
  const eq = useAppStore((s) => s.eq);
  const updateInfo = useAppStore((s) => s.updateInfo);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const setImportModalOpen = useAppStore((s) => s.setImportModalOpen);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const addToast = useAppStore((s) => s.addToast);

  const [playlistsExpanded, setPlaylistsExpanded] = useState(true);
  const [dragOverPl, setDragOverPl] = useState<string | null>(null);

  const collapsed = Boolean(settings?.sidebar_collapsed);
  if (collapsed) {
    return (
      <div className="flex h-full w-8 shrink-0 flex-col items-center bg-[var(--bg-sidebar)] py-3 border-r border-[var(--border-subtle)]">
        <button
          type="button"
          title="Expand Sidebar"
          onClick={() => updateSettings({ sidebar_collapsed: false })}
          className="rounded-md p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    );
  }

  const handleDropOnPlaylist = async (e: React.DragEvent, playlistId: string, playlistName: string) => {
    e.preventDefault();
    setDragOverPl(null);
    const raw = e.dataTransfer.getData("application/x-mmp-track");
    if (!raw) return;
    try {
      const track = JSON.parse(raw) as Track;
      await api.addTracksToPlaylist(playlistId, [track]);
      addToast(`Added "${track.title}" to ${playlistName}`, "success");
    } catch {
      addToast("Could not add track to playlist", "error");
    }
  };

  return (
    <aside className="flex h-full w-[236px] shrink-0 flex-col bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] select-none">
      {/* Header + Quick Switcher */}
      <div className="flex items-center justify-between px-3 pt-3 pb-2 border-b border-[var(--border-subtle)]">
        <div className="flex items-center gap-2 min-w-0">
          <img
            src="/voltra-logo.png"
            alt="Voltra"
            className="h-7 w-7 shrink-0 rounded-lg shadow-sm"
          />
          <span className="truncate text-sm font-extrabold tracking-tight text-[var(--text-primary)]">
            Voltra
          </span>
        </div>
        <button
          type="button"
          title="Collapse Sidebar"
          onClick={() => updateSettings({ sidebar_collapsed: true })}
          className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
      </div>

      <div className="px-2.5 pt-2.5 pb-1">
        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          className="flex w-full items-center justify-between rounded-md bg-[var(--bg-input)] px-2.5 py-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-1.5">
            <Search className="h-3.5 w-3.5" />
            Quick Switcher
          </span>
          <kbd className="rounded bg-[var(--bg-elevated)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-secondary)]">
            Ctrl+K
          </kbd>
        </button>
      </div>

      {/* Navigation Channels */}
      <div className="flex-1 overflow-y-auto px-2 py-2 space-y-4">
        <div>
          <div className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
            Library Channels
          </div>
          <div className="space-y-0.5">
            <button
              type="button"
              onClick={() => setRoute({ view: "library", tab: "favorites" })}
              className={`flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
                route.view === "library" && (!route.tab || route.tab === "favorites")
                  ? "bg-[var(--bg-active)] text-[var(--text-primary)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Heart className="h-4 w-4 text-[var(--danger)]" />
              <span>Favorites</span>
            </button>
            <button
              type="button"
              onClick={() => setRoute({ view: "library", tab: "recent" })}
              className={`flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
                route.view === "library" && route.tab === "recent"
                  ? "bg-[var(--bg-active)] text-[var(--text-primary)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Clock className="h-4 w-4 text-[var(--text-muted)]" />
              <span>Recently Played</span>
            </button>
            <button
              type="button"
              onClick={() => setRoute({ view: "library", tab: "most_played" })}
              className={`flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
                route.view === "library" && route.tab === "most_played"
                  ? "bg-[var(--bg-active)] text-[var(--text-primary)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Flame className="h-4 w-4 text-[var(--warning)]" />
              <span>Most Played</span>
            </button>
          </div>
        </div>

        {/* Playlists Section */}
        <div>
          <div className="flex items-center justify-between px-2 pb-1">
            <button
              type="button"
              onClick={() => setPlaylistsExpanded((v) => !v)}
              className="flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] hover:text-[var(--text-secondary)] cursor-pointer"
            >
              <ChevronDown
                className={`h-3 w-3 transition-transform ${playlistsExpanded ? "" : "-rotate-90"}`}
              />
              <span>Playlists ({playlists.length})</span>
            </button>
            <button
              type="button"
              title="Import or Create Playlist"
              onClick={() => setImportModalOpen(true)}
              className="rounded p-0.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>

          {playlistsExpanded ? (
            <div className="space-y-0.5">
              {playlists.length === 0 ? (
                <button
                  type="button"
                  onClick={() => setImportModalOpen(true)}
                  className="flex w-full items-center gap-2 rounded-md border border-dashed border-[var(--border-subtle)] px-2.5 py-2 text-xs text-[var(--text-muted)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
                >
                  <Link2 className="h-3.5 w-3.5 shrink-0 text-[var(--success)]" />
                  <span className="text-left">Import Spotify / YT / SC playlist</span>
                </button>
              ) : (
                playlists.map((pl) => {
                  const active = route.view === "playlist" && route.playlistId === pl.id;
                  const badge = sourceBadgeMeta(pl.source_platform);
                  return (
                    <button
                      key={pl.id}
                      type="button"
                      onClick={() => setRoute({ view: "playlist", playlistId: pl.id })}
                      onDragOver={(e) => {
                        if (e.dataTransfer.types.includes("application/x-mmp-track")) {
                          e.preventDefault();
                          setDragOverPl(pl.id);
                        }
                      }}
                      onDragLeave={() => setDragOverPl(null)}
                      onDrop={(e) => handleDropOnPlaylist(e, pl.id, pl.name)}
                      className={`group flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-sm transition-colors cursor-pointer ${
                        dragOverPl === pl.id
                          ? "bg-[var(--accent-soft)] ring-1 ring-[var(--accent)]"
                          : active
                          ? "bg-[var(--bg-active)] text-[var(--text-primary)] font-medium"
                          : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: badge.color }}
                          title={badge.label}
                        />
                        <span dir="auto" className="truncate">
                          {pl.name}
                        </span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0 text-[11px] text-[var(--text-muted)]">
                        {pl.pinned ? <Pin className="h-3 w-3 text-[var(--accent)]" /> : null}
                        <span>{pl.track_count}</span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          ) : null}
        </div>
      </div>

      {/* Bottom Discord-Style Audio Status Panel */}
      <div className="flex items-center justify-between gap-2 bg-[var(--bg-rail)]/80 px-2.5 py-2 border-t border-[var(--border-subtle)]">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)] truncate">
            <span className="h-2 w-2 rounded-full bg-[var(--success)] shrink-0" />
            <span className="truncate">
              {settings?.audio_device && settings.audio_device !== "auto"
                ? settings.audio_device
                : "Audio Ready"}
            </span>
          </div>
          <div className="text-[11px] text-[var(--text-muted)] truncate">
            EQ: {eq?.enabled ? eq.preset : "Bypass"} · {settings?.stream_quality || "best"}
          </div>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            title={settings?.low_power_mode ? "Low-Power Mode: ON" : "Low-Power Mode: OFF"}
            onClick={() => updateSettings({ low_power_mode: !settings?.low_power_mode })}
            className={`rounded p-1.5 transition-colors cursor-pointer ${
              settings?.low_power_mode
                ? "text-[var(--success)] bg-[var(--success)]/15"
                : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
            }`}
          >
            <Zap className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Equalizer Settings"
            onClick={() => setSettingsOpen(true, "eq")}
            className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <Sliders className="h-4 w-4" />
          </button>
          <button
            type="button"
            title={updateInfo?.update_available ? `All Settings (Voltra v${updateInfo.latest_version} available)` : "All Settings"}
            onClick={() => setSettingsOpen(true, updateInfo?.update_available ? "diagnostics" : "appearance")}
            className="relative rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <Settings className="h-4 w-4" />
            {updateInfo?.update_available ? (
              <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-[#38bdf8] ring-2 ring-[var(--bg-rail)]" />
            ) : null}
          </button>
        </div>
      </div>
    </aside>
  );
}
