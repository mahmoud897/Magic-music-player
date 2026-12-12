import { useVirtualizer } from "@tanstack/react-virtual";
import {
  Check,
  CheckCircle2,
  Download,
  Heart,
  ListPlus,
  Loader2,
  MoreHorizontal,
  Music2,
  Pause,
  Play,
  Plus,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import type { Track } from "../types/mmp";
import { formatDuration, formatViews, sourceBadgeMeta } from "../utils/format";
import { TrackArtwork } from "./TrackArtwork";
import { VoltBoltLoader, VoltWave } from "./VoltEffects";

interface TrackListProps {
  tracks: Track[];
  emptyText?: string;
  playlistId?: string;
  originalIndices?: number[];
  draggableReorder?: boolean;
  onReorder?: (fromIndex: number, toIndex: number) => void;
}

export function TrackList({
  tracks,
  emptyText = "No tracks to display.",
  playlistId,
  originalIndices,
  draggableReorder = false,
  onReorder,
}: TrackListProps) {
  const parentRef = useRef<HTMLDivElement>(null);
  const currentTrack = useAppStore((s) => s.playback.track);
  const playbackPaused = useAppStore((s) => s.playback.paused);
  const playbackStatus = useAppStore((s) => s.playback.status);
  const favoriteIds = useAppStore((s) => s.favoriteIds);
  const downloadedIds = useAppStore((s) => s.downloadedIds);
  const downloadTasks = useAppStore((s) => s.downloads.tasks);
  const playlists = useAppStore((s) => s.playlists);
  const settings = useAppStore((s) => s.settings);
  const contextMenu = useAppStore((s) => s.contextMenu);
  const setContextMenu = useAppStore((s) => s.setContextMenu);
  const addToast = useAppStore((s) => s.addToast);

  const [plMenu, setPlMenu] = useState<{ track: Track; left: number; top: number } | null>(null);
  const [dragIdx, setDragIdx] = useState<number | null>(null);

  const compact = settings?.ui_density === "compact";
  const showThumbs = settings?.show_thumbnails !== false;
  const showVisualizer = settings?.show_visualizer !== false;
  const rowHeight = compact ? 52 : 64;

  const virtualizer = useVirtualizer({
    count: tracks.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => rowHeight,
    overscan: 8,
  });

  useEffect(() => {
    virtualizer.measure();
  }, [rowHeight, virtualizer]);

  useEffect(() => {
    if (!plMenu) return;
    const close = () => setPlMenu(null);
    window.addEventListener("mousedown", close);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [plMenu]);

  if (tracks.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center py-16 text-center text-sm text-[var(--text-muted)]">
        <Music2 className="mb-3 h-10 w-10 opacity-40" />
        <p>{emptyText}</p>
      </div>
    );
  }

  const rtlDir = settings?.rtl_mode === "rtl" ? "rtl" : settings?.rtl_mode === "ltr" ? "ltr" : "auto";

  return (
    <div ref={parentRef} className="flex-1 overflow-y-auto px-3 pb-4">
      <div
        style={{
          height: `${virtualizer.getTotalSize()}px`,
          width: "100%",
          position: "relative",
        }}
      >
        {virtualizer.getVirtualItems().map((vRow) => {
          const idx = vRow.index;
          const truePlaylistIndex = playlistId
            ? originalIndices
              ? originalIndices[idx]
              : idx
            : undefined;
          const track = tracks[idx];
          const isCurrent =
            currentTrack != null &&
            (currentTrack.id === track.id ||
              (track.external_id != null && currentTrack.external_id === track.external_id));
          const isPlaying = isCurrent && !playbackPaused && playbackStatus === "playing";
          const isLoadingTrack =
            isCurrent && (playbackStatus === "loading" || playbackStatus === "resolving");
          const isFav = favoriteIds.has(track.id);
          const isDownloaded =
            downloadedIds.has(track.id) ||
            Boolean(track.external_id && downloadedIds.has(track.external_id)) ||
            track.source.toLowerCase() === "local";
          const activeTask = downloadTasks.find(
            (t) =>
              (t.status === "queued" || t.status === "downloading" || t.status === "processing") &&
              (t.track.id === track.id ||
                t.track.external_id === track.id ||
                (track.external_id && t.track.external_id === track.external_id))
          );
          const badge = sourceBadgeMeta(track.source);
          const views = formatViews(track.views);

          return (
            <div
              key={`${track.id}-${idx}`}
              draggable
              onDragStart={(e) => {
                setDragIdx(idx);
                e.dataTransfer.setData("application/x-mmp-track", JSON.stringify(track));
                e.dataTransfer.effectAllowed = "copyMove";
              }}
              onDragOver={(e) => {
                if (draggableReorder && dragIdx !== null) {
                  e.preventDefault();
                }
              }}
              onDrop={(e) => {
                if (draggableReorder && dragIdx !== null && dragIdx !== idx && onReorder) {
                  e.preventDefault();
                  onReorder(dragIdx, idx);
                }
                setDragIdx(null);
              }}
              onDragEnd={() => setDragIdx(null)}
              onContextMenu={(e) => {
                e.preventDefault();
                setContextMenu({
                  track,
                  x: e.clientX,
                  y: e.clientY,
                  playlistId,
                  playlistIndex: truePlaylistIndex,
                });
              }}
              onDoubleClick={() => api.playTrack(track, tracks, idx).catch(() => {})}
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                width: "100%",
                height: `${rowHeight - 4}px`,
                transform: `translateY(${vRow.start}px)`,
              }}
              className={`group flex items-center gap-3 rounded-lg px-2.5 transition-colors select-none ${
                isCurrent
                  ? "bg-[var(--accent-soft)] ring-1 ring-[var(--accent)]/40"
                  : "hover:bg-[var(--bg-hover)]"
              }`}
            >
              {/* Index / Play button */}
              <button
                type="button"
                onClick={() => {
                  if (isCurrent) {
                    api.togglePause().catch(() => {});
                  } else {
                    api.playTrack(track, tracks, idx).catch(() => {});
                  }
                }}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-xs font-medium text-[var(--text-muted)] hover:bg-[var(--accent)] hover:text-white transition-colors cursor-pointer"
              >
                {isLoadingTrack ? (
                  <VoltBoltLoader className="h-4 w-4 text-[var(--accent)]" />
                ) : isPlaying ? (
                  <>
                    {showVisualizer ? (
                      <VoltWave active className="h-3.5 group-hover:hidden" />
                    ) : (
                      <Play className="h-3.5 w-3.5 text-[var(--accent)] fill-current group-hover:hidden" />
                    )}
                    <Pause className="hidden h-4 w-4 group-hover:block" />
                  </>
                ) : (
                  <>
                    <span className="group-hover:hidden">{idx + 1}</span>
                    <Play className="hidden h-4 w-4 group-hover:block fill-current" />
                  </>
                )}
              </button>

              {/* Thumbnail */}
              {showThumbs ? (
                <div
                  className={`relative shrink-0 overflow-hidden rounded-md bg-[var(--bg-rail)] ${
                    compact ? "h-9 w-9" : "h-11 w-11"
                  }`}
                >
                  <TrackArtwork url={track.thumbnail_url} enabled={showThumbs} />
                </div>
              ) : null}

              {/* Title + Artist */}
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    dir={rtlDir}
                    className={`truncate text-sm font-medium ${
                      isCurrent ? "text-[var(--accent)] font-semibold" : "text-[var(--text-primary)]"
                    }`}
                  >
                    {track.title}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] min-w-0">
                  <span dir={rtlDir} className="truncate">
                    {track.artist}
                  </span>
                  {track.album ? (
                    <span className="hidden md:inline truncate opacity-75">· {track.album}</span>
                  ) : null}
                  {views ? <span className="hidden lg:inline shrink-0">· {views}</span> : null}
                </div>
              </div>

              {/* Offline / Progress / Source Badges */}
              <div className="hidden sm:flex items-center gap-1.5 shrink-0">
                {activeTask ? (
                  <span
                    title={`Downloading (${activeTask.status})`}
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--accent)]"
                  >
                    <Loader2 className="h-3 w-3 animate-spin" />
                    {activeTask.status === "queued" ? "Queued" : `${Math.round(activeTask.percent)}%`}
                  </span>
                ) : isDownloaded ? (
                  <span
                    title="Downloaded — plays 100% offline"
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--success)]/15 px-2 py-0.5 text-[11px] font-semibold text-[var(--success)]"
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    Offline
                  </span>
                ) : null}

                <span
                  className="inline-flex items-center gap-1.5 rounded-full bg-[var(--bg-rail)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)]"
                >
                  <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: badge.color }} />
                  {badge.label}
                </span>
              </div>

              {/* Quick Actions */}
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  title={isFav ? "Remove from Favorites" : "Save to Favorites"}
                  onClick={() => api.toggleFavorite(track).catch(() => {})}
                  className={`rounded p-1.5 transition-colors cursor-pointer ${
                    isFav
                      ? "text-[var(--danger)]"
                      : "text-[var(--text-muted)] opacity-0 group-hover:opacity-100 hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <Heart className={`h-4 w-4 ${isFav ? "fill-current" : ""}`} />
                </button>

                <button
                  type="button"
                  title="Add to Queue"
                  onClick={() => api.queueAdd(track).catch(() => {})}
                  className="rounded p-1.5 text-[var(--text-muted)] opacity-0 group-hover:opacity-100 hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <ListPlus className="h-4 w-4" />
                </button>

                {playlists.length > 0 ? (
                  <button
                    type="button"
                    title="Add to Playlist"
                    onMouseDown={(e) => e.stopPropagation()}
                    onClick={(e) => {
                      e.stopPropagation();
                      const rect = e.currentTarget.getBoundingClientRect();
                      const menuW = 200;
                      const menuH = Math.min(240, playlists.length * 32 + 34);
                      const left = Math.max(8, Math.min(rect.right - menuW, window.innerWidth - menuW - 8));
                      const top =
                        rect.bottom + menuH + 8 > window.innerHeight
                          ? Math.max(8, rect.top - menuH - 4)
                          : rect.bottom + 4;
                      setPlMenu({ track, left, top });
                    }}
                    className="rounded p-1.5 text-[var(--text-muted)] opacity-0 group-hover:opacity-100 hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <Plus className="h-4 w-4" />
                  </button>
                ) : null}

                <button
                  type="button"
                  title={isDownloaded ? "Downloaded (Offline Ready)" : "Download"}
                  onClick={async (e) => {
                    e.stopPropagation();
                    try {
                      await api.startDownload(track);
                      addToast(
                        isDownloaded ? `Already downloaded: ${track.title}` : `Queued download: ${track.title}`,
                        isDownloaded ? "success" : "info"
                      );
                    } catch (err: any) {
                      addToast(err?.message || `Download failed: ${track.title}`, "error");
                    }
                  }}
                  className={`rounded p-1.5 cursor-pointer ${
                    isDownloaded
                      ? "text-[var(--success)] hover:bg-[var(--bg-active)]"
                      : "text-[var(--text-muted)] opacity-0 group-hover:opacity-100 hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {isDownloaded ? <CheckCircle2 className="h-4 w-4" /> : <Download className="h-4 w-4" />}
                </button>

                <button
                  type="button"
                  title="More actions"
                  onClick={(e) => {
                    e.stopPropagation();
                    const rect = e.currentTarget.getBoundingClientRect();
                    if (
                      contextMenu &&
                      contextMenu.track.id === track.id &&
                      contextMenu.playlistIndex === truePlaylistIndex
                    ) {
                      setContextMenu(null);
                      return;
                    }
                    setContextMenu({
                      track,
                      x: rect.right,
                      y: rect.bottom + 4,
                      playlistId,
                      playlistIndex: truePlaylistIndex,
                    });
                  }}
                  className="rounded p-1.5 text-[var(--text-muted)] opacity-60 group-hover:opacity-100 hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <MoreHorizontal className="h-4 w-4" />
                </button>
              </div>

              {/* Duration */}
              <div className="w-12 shrink-0 text-right text-xs tabular-nums text-[var(--text-muted)]">
                {track.duration_label || formatDuration(track.duration)}
              </div>
            </div>
          );
        })}
      </div>

      {/* Viewport-safe fixed Add-to-Playlist Popover */}
      {plMenu ? (
        <div
          style={{ left: plMenu.left, top: plMenu.top }}
          onMouseDown={(e) => e.stopPropagation()}
          className="fixed z-50 w-52 max-h-60 overflow-y-auto rounded-lg bg-[var(--bg-rail)] p-1.5 shadow-2xl border border-[var(--border-subtle)]"
        >
          <div className="px-2 py-1 text-[10px] font-bold uppercase text-[var(--text-muted)]">
            Add to Playlist
          </div>
          {playlists.map((pl) => (
            <button
              key={pl.id}
              type="button"
              onClick={async () => {
                const targetTrack = plMenu.track;
                setPlMenu(null);
                try {
                  await api.addTracksToPlaylist(pl.id, [targetTrack]);
                  addToast(`Added to ${pl.name}`, "success");
                } catch {
                  addToast("Could not add track to playlist", "error");
                }
              }}
              className="group/item flex w-full items-center justify-between rounded px-2 py-1.5 text-xs text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
            >
              <span dir="auto" className="truncate">{pl.name}</span>
              <Check className="h-3 w-3 shrink-0 opacity-0 group-hover/item:opacity-100" />
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
