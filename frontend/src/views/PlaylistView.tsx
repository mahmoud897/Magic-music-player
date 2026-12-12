import {
  Check,
  CheckCircle2,
  Download,
  FileDown,
  FileJson,
  HardDrive,
  Info,
  Loader2,
  Pencil,
  Pin,
  PinOff,
  Play,
  RefreshCw,
  Search,
  Shuffle,
  Trash2,
  X,
} from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { TrackArtwork } from "../components/TrackArtwork";
import { TrackList } from "../components/TrackList";
import { ConfirmModal } from "../components/modals/ConfirmModal";
import { useAppStore } from "../store/useAppStore";
import { formatDuration, sourceBadgeMeta } from "../utils/format";

function fisherYatesShuffle<T>(items: T[]): T[] {
  const arr = [...items];
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export function PlaylistView({ playlistId }: { playlistId: string }) {
  const detail = useAppStore((s) => s.activePlaylistDetail);
  const downloadedIds = useAppStore((s) => s.downloadedIds);
  const settings = useAppStore((s) => s.settings);
  const loadPlaylistDetail = useAppStore((s) => s.loadPlaylistDetail);
  const setRoute = useAppStore((s) => s.setRoute);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const addToast = useAppStore((s) => s.addToast);

  const [filter, setFilter] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editAutoSync, setEditAutoSync] = useState(false);

  if (!detail || detail.playlist.id !== playlistId) {
    return (
      <div className="flex flex-1 items-center justify-center text-xs text-[var(--text-muted)]">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading playlist...
      </div>
    );
  }

  const { playlist, tracks } = detail;
  const badge = sourceBadgeMeta(playlist.source_platform);

  const trimmedFilter = filter.trim().toLowerCase();
  const filteredEntries = trimmedFilter
    ? tracks
        .map((track, idx) => ({ track, idx }))
        .filter(
          ({ track }) =>
            track.title.toLowerCase().includes(trimmedFilter) ||
            track.artist.toLowerCase().includes(trimmedFilter)
        )
    : tracks.map((track, idx) => ({ track, idx }));

  const filteredTracks = filteredEntries.map((e) => e.track);
  const originalIndices = filteredEntries.map((e) => e.idx);

  const isTrackDownloaded = (t: (typeof tracks)[number]) =>
    downloadedIds.has(t.id) ||
    Boolean(t.external_id && downloadedIds.has(t.external_id)) ||
    t.source.toLowerCase() === "local";

  const offlineTracks = filteredTracks.filter(isTrackDownloaded);
  const missingTracks = filteredTracks.filter((t) => !isTrackDownloaded(t));
  const allOffline = filteredTracks.length > 0 && missingTracks.length === 0;

  const showSpotifyLimitBanner =
    playlist.source_platform === "spotify" &&
    playlist.track_count === 100 &&
    !settings?.spotify_client_id;

  const handlePlayAll = async (shuffle = false) => {
    if (filteredTracks.length === 0) return;
    const list = shuffle ? fisherYatesShuffle(filteredTracks) : filteredTracks;
    await api.playTrack(list[0], list, 0);
  };

  const handlePlayOffline = async () => {
    if (offlineTracks.length === 0) return;
    await api.playTrack(offlineTracks[0], offlineTracks, 0);
    addToast(`Playing ${offlineTracks.length} offline tracks`, "success");
  };

  const openEditor = () => {
    setEditName(playlist.name);
    setEditDesc(playlist.description || "");
    setEditAutoSync(Boolean(playlist.auto_sync));
    setEditing(true);
  };

  const saveEditor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editName.trim()) return;
    try {
      await api.updatePlaylist(playlist.id, {
        name: editName.trim(),
        description: editDesc.trim(),
        auto_sync: editAutoSync,
      });
      await loadPlaylistDetail(playlist.id);
      setEditing(false);
      addToast("Playlist updated", "success");
    } catch {
      addToast("Could not update playlist", "error");
    }
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Playlist Hero */}
      <div className="flex flex-wrap items-end gap-5 bg-gradient-to-b from-[var(--accent)]/20 to-transparent px-6 py-5 border-b border-[var(--border-subtle)]">
        <div className="h-32 w-32 shrink-0 overflow-hidden rounded-2xl bg-[var(--bg-rail)] shadow-xl">
          <TrackArtwork
            url={playlist.cover_url}
            enabled={settings?.show_thumbnails !== false}
            icon="disc"
            iconClassName="h-12 w-12 opacity-40"
          />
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

          {editing ? (
            <form onSubmit={saveEditor} className="space-y-2 max-w-lg">
              <input
                type="text"
                autoFocus
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                placeholder="Playlist name"
                className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-sm font-bold text-[var(--text-primary)] outline-none ring-1 ring-[var(--accent)]"
              />
              <input
                type="text"
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
                placeholder="Description (optional)"
                className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-xs text-[var(--text-secondary)] outline-none ring-1 ring-[var(--border-subtle)] focus:ring-[var(--accent)]"
              />
              <div className="flex flex-wrap items-center gap-3">
                {playlist.source_url ? (
                  <label className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editAutoSync}
                      onChange={(e) => setEditAutoSync(e.target.checked)}
                      className="accent-[var(--accent)]"
                    />
                    Auto-sync on launch
                  </label>
                ) : null}
                <div className="ml-auto flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="flex items-center gap-1 rounded-lg bg-[var(--bg-rail)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:text-white cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" /> Cancel
                  </button>
                  <button
                    type="submit"
                    className="flex items-center gap-1 rounded-lg bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                  >
                    <Check className="h-3.5 w-3.5" /> Save
                  </button>
                </div>
              </div>
            </form>
          ) : (
            <>
              <div className="flex items-center gap-2 min-w-0">
                <h1 dir="auto" className="truncate text-2xl font-extrabold text-[var(--text-primary)]">
                  {playlist.name}
                </h1>
                <button
                  type="button"
                  title="Rename / Edit Playlist"
                  onClick={openEditor}
                  className="shrink-0 rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <Pencil className="h-3.5 w-3.5" />
                </button>
              </div>
              {playlist.description ? (
                <p dir="auto" className="truncate text-xs text-[var(--text-secondary)]">
                  {playlist.description}
                </p>
              ) : null}
            </>
          )}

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
                api.startBatchDownload(missingTracks).catch(() => {
                  addToast("Failed to queue batch download", "error");
                });
              }}
              className={`flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold border cursor-pointer ${
                allOffline
                  ? "bg-[var(--success)]/15 text-[var(--success)] border-[var(--success)]/30 cursor-default"
                  : "bg-[var(--bg-sidebar)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)]"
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

            <a
              href={api.exportPlaylistUrl(playlist.id, "json")}
              download
              title="Export .JSON Backup"
              className="rounded-xl bg-[var(--bg-sidebar)] p-2 text-[var(--text-secondary)] hover:text-white border border-[var(--border-subtle)]"
            >
              <FileJson className="h-4 w-4" />
            </a>

            <button
              type="button"
              title="Delete Playlist"
              onClick={() => setConfirmDeleteOpen(true)}
              className="rounded-xl bg-[var(--bg-sidebar)] p-2 text-[var(--text-muted)] hover:bg-[var(--danger)]/20 hover:text-[var(--danger)] border border-[var(--border-subtle)] cursor-pointer"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Spotify 100-track embed ceiling hint */}
      {showSpotifyLimitBanner ? (
        <div className="mx-5 mt-3 flex items-center justify-between gap-3 rounded-xl bg-[var(--accent-soft)] px-3.5 py-2.5 text-xs border border-[var(--accent)]/30">
          <div className="flex items-center gap-2 text-[var(--text-secondary)]">
            <Info className="h-4 w-4 shrink-0 text-[var(--accent)]" />
            <span>
              Spotify public embeds return up to <strong>100 tracks</strong>. Add free Spotify API credentials to sync all tracks in huge playlists.
            </span>
          </div>
          <button
            type="button"
            onClick={() => setSettingsOpen(true, "playlists")}
            className="shrink-0 rounded-lg bg-[var(--accent)] px-3 py-1 font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
          >
            Add Keys
          </button>
        </div>
      ) : null}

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
        originalIndices={originalIndices}
        draggableReorder={!trimmedFilter}
        onReorder={(from, to) => api.reorderPlaylist(playlist.id, from, to).catch(() => {})}
        emptyText="This playlist is empty. Drag tracks onto it in the sidebar or use '+' on any song."
      />

      <ConfirmModal
        open={confirmDeleteOpen}
        title="Delete Playlist?"
        message={`Are you sure you want to permanently delete "${playlist.name}" (${playlist.track_count} tracks)? Your downloaded audio files will not be deleted.`}
        confirmLabel="Delete Playlist"
        onCancel={() => setConfirmDeleteOpen(false)}
        onConfirm={async () => {
          setConfirmDeleteOpen(false);
          await api.deletePlaylist(playlist.id);
          setRoute({ view: "home" });
          addToast(`Deleted playlist "${playlist.name}"`, "info");
        }}
      />
    </div>
  );
}
