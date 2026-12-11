import {
  CheckCircle2,
  Disc3,
  Download,
  FileDown,
  HardDrive,
  Loader2,
  Pin,
  PinOff,
  Play,
  RefreshCw,
  Search,
  Shuffle,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { api, thumbProxyUrl } from "../api/client";
import { TrackList } from "../components/TrackList";
import { useAppStore } from "../store/useAppStore";
import { formatDuration, sourceBadgeMeta } from "../utils/format";

export function PlaylistView({ playlistId }: { playlistId: string }) {
  const detail = useAppStore((s) => s.activePlaylistDetail);
  const downloadedIds = useAppStore((s) => s.downloadedIds);
  const loadPlaylistDetail = useAppStore((s) => s.loadPlaylistDetail);
  const setRoute = useAppStore((s) => s.setRoute);
  const addToast = useAppStore((s) => s.addToast);

  const [filter, setFilter] = useState("");
  const [syncing, setSyncing] = useState(false);

  if (!detail || detail.playlist.id !== playlistId) {
    return (
      <div className="flex flex-1 items-center justify-center text-xs text-[var(--text-muted)]">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading playlist...
      </div>
    );
  }

  const { playlist, tracks } = detail;
  const cover = thumbProxyUrl(playlist.cover_url);
  const badge = sourceBadgeMeta(playlist.source_platform);

  const filteredTracks = filter.trim()
    ? tracks.filter(
        (t) =>
          t.title.toLowerCase().includes(filter.toLowerCase()) ||
          t.artist.toLowerCase().includes(filter.toLowerCase())
      )
    : tracks;

  const isTrackDownloaded = (t: (typeof tracks)[number]) =>
    downloadedIds.has(t.id) ||
    Boolean(t.external_id && downloadedIds.has(t.external_id)) ||
    t.source.toLowerCase() === "local";

  const offlineTracks = filteredTracks.filter(isTrackDownloaded);
  const missingTracks = filteredTracks.filter((t) => !isTrackDownloaded(t));
  const allOffline = filteredTracks.length > 0 && missingTracks.length === 0;

  const handlePlayAll = async (shuffle = false) => {
    if (filteredTracks.length === 0) return;
    const list = shuffle ? [...filteredTracks].sort(() => Math.random() - 0.5) : filteredTracks;
    await api.playTrack(list[0], list, 0);
  };

  const handlePlayOffline = async () => {
    if (offlineTracks.length === 0) return;
    await api.playTrack(offlineTracks[0], offlineTracks, 0);
    addToast(`Playing ${offlineTracks.length} offline tracks`, "success");
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Playlist Hero */}
      <div className="flex flex-wrap items-end gap-5 bg-gradient-to-b from-[var(--accent)]/20 to-transparent px-6 py-5 border-b border-[var(--border-subtle)]">
        <div className="h-32 w-32 shrink-0 overflow-hidden rounded-2xl bg-[var(--bg-rail)] shadow-xl">
          {cover ? (
            <img src={cover} alt="" className="h-full w-full object-cover" />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-[var(--text-muted)]">
              <Disc3 className="h-12 w-12 opacity-40" />
            </div>
          )}
        </div>

        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase text-white"
              style={{ backgroundColor: badge.color }}
            >
              {badge.label}
            </span>
            <span className="text-xs text-[var(--text-muted)]">
              {playlist.track_count} tracks · {formatDuration(playlist.total_duration)}
            </span>
            {offlineTracks.length > 0 ? (
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  allOffline
                    ? "bg-[var(--success)]/20 text-[var(--success)]"
                    : "bg-[var(--bg-rail)] text-[var(--text-secondary)]"
                }`}
              >
                <CheckCircle2 className="h-3 w-3 text-[var(--success)]" />
                {offlineTracks.length} / {filteredTracks.length} offline
              </span>
            ) : null}
          </div>

          <h1 dir="auto" className="truncate text-2xl font-extrabold text-[var(--text-primary)]">
            {playlist.name}
          </h1>
          {playlist.description ? (
            <p dir="auto" className="truncate text-xs text-[var(--text-secondary)]">
              {playlist.description}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              onClick={() => handlePlayAll(false)}
              className="flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              <Play className="h-3.5 w-3.5 fill-current" /> Play All
            </button>

            <button
              type="button"
              onClick={() => handlePlayAll(true)}
              className="flex items-center gap-1.5 rounded-xl bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] cursor-pointer"
            >
              <Shuffle className="h-3.5 w-3.5" /> Shuffle
            </button>

            {offlineTracks.length > 0 ? (
              <button
                type="button"
                onClick={handlePlayOffline}
                title="Play only downloaded offline tracks (works with zero internet)"
                className="flex items-center gap-1.5 rounded-xl bg-[var(--success)]/20 px-3 py-2 text-xs font-semibold text-[var(--success)] hover:bg-[var(--success)] hover:text-white border border-[var(--success)]/40 cursor-pointer"
              >
                <HardDrive className="h-3.5 w-3.5" /> Play Offline ({offlineTracks.length})
              </button>
            ) : null}

            <button
              type="button"
              disabled={allOffline}
              onClick={() => {
                api.startBatchDownload(missingTracks).catch(() => {});
              }}
              className={`flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold border cursor-pointer ${
                allOffline
                  ? "bg-[var(--success)]/15 text-[var(--success)] border-[var(--success)]/30 cursor-default"
                  : "bg-[var(--bg-sidebar)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)] border-[var(--border-subtle)]"
              }`}
            >
              {allOffline ? (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" /> All Offline
                </>
              ) : offlineTracks.length > 0 ? (
                <>
                  <Download className="h-3.5 w-3.5" /> Download Missing ({missingTracks.length})
                </>
              ) : (
                <>
                  <Download className="h-3.5 w-3.5" /> Download All
                </>
              )}
            </button>

            {playlist.source_url ? (
              <button
                type="button"
                disabled={syncing}
                onClick={async () => {
                  setSyncing(true);
                  try {
                    await api.syncPlaylist(playlist.id);
                    await loadPlaylistDetail(playlist.id);
                  } catch (err: any) {
                    addToast(err?.message || "Sync failed", "error");
                  } finally {
                    setSyncing(false);
                  }
                }}
                className="flex items-center gap-1.5 rounded-xl bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] cursor-pointer"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} /> Sync
              </button>
            ) : null}

            <button
              type="button"
              title={playlist.pinned ? "Unpin from Rail" : "Pin to Rail"}
              onClick={() => api.updatePlaylist(playlist.id, { pinned: !playlist.pinned }).catch(() => {})}
              className="rounded-xl bg-[var(--bg-sidebar)] p-2 text-[var(--text-secondary)] hover:text-white border border-[var(--border-subtle)] cursor-pointer"
            >
              {playlist.pinned ? <PinOff className="h-4 w-4 text-[var(--accent)]" /> : <Pin className="h-4 w-4" />}
            </button>

            <a
              href={api.exportPlaylistUrl(playlist.id, "m3u8")}
              download
              title="Export .M3U8"
              className="rounded-xl bg-[var(--bg-sidebar)] p-2 text-[var(--text-secondary)] hover:text-white border border-[var(--border-subtle)]"
            >
              <FileDown className="h-4 w-4" />
            </a>

            <button
              type="button"
              title="Delete Playlist"
              onClick={async () => {
                await api.deletePlaylist(playlist.id);
                setRoute({ view: "home" });
                addToast(`Deleted playlist "${playlist.name}"`, "info");
              }}
              className="rounded-xl bg-[var(--bg-sidebar)] p-2 text-[var(--text-muted)] hover:bg-[var(--danger)]/20 hover:text-[var(--danger)] border border-[var(--border-subtle)] cursor-pointer"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Filter Input */}
      <div className="px-5 py-2.5 border-b border-[var(--border-subtle)] flex items-center gap-2">
        <div className="flex flex-1 max-w-sm items-center gap-2 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 ring-1 ring-[var(--border-subtle)]">
          <Search className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter tracks in playlist..."
            className="w-full bg-transparent text-xs text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
        </div>
        <span className="text-xs text-[var(--text-muted)]">
          Drag rows to reorder · Right-click to change ad-free audio match
        </span>
      </div>

      <TrackList
        tracks={filteredTracks}
        playlistId={playlist.id}
        draggableReorder={!filter.trim()}
        onReorder={(from, to) => api.reorderPlaylist(playlist.id, from, to).catch(() => {})}
        emptyText="This playlist is empty. Drag tracks onto it in the sidebar or use '+' on any song."
      />
    </div>
  );
}
