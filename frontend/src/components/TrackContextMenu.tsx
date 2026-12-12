import {
  Copy,
  Download,
  Heart,
  ListEnd,
  ListPlus,
  Play,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";

export function TrackContextMenu() {
  const menu = useAppStore((s) => s.contextMenu);
  const setContextMenu = useAppStore((s) => s.setContextMenu);
  const playlists = useAppStore((s) => s.playlists);
  const favoriteIds = useAppStore((s) => s.favoriteIds);
  const downloadedIds = useAppStore((s) => s.downloadedIds);
  const setRematchTrack = useAppStore((s) => s.setRematchTrack);
  const addToast = useAppStore((s) => s.addToast);

  const menuRef = useRef<HTMLDivElement>(null);
  const [coords, setCoords] = useState<{ left: number; top: number }>({ left: 0, top: 0 });

  useLayoutEffect(() => {
    if (!menu) return;
    const el = menuRef.current;
    const width = el ? el.offsetWidth : 224;
    const height = el ? el.offsetHeight : 300;
    const margin = 8;
    let left = menu.x;
    let top = menu.y;
    if (left + width > window.innerWidth - margin) {
      left = Math.max(margin, window.innerWidth - width - margin);
    }
    if (top + height > window.innerHeight - margin) {
      top = Math.max(margin, menu.y - height - 6);
    }
    setCoords({ left, top });
  }, [menu]);

  useEffect(() => {
    if (!menu) return;
    const onOutside = (e: MouseEvent) => {
      if (menuRef.current && menuRef.current.contains(e.target as Node)) {
        return;
      }
      setContextMenu(null);
    };
    const onBlur = () => setContextMenu(null);
    const timer = window.setTimeout(() => {
      window.addEventListener("mousedown", onOutside);
      window.addEventListener("blur", onBlur);
    }, 0);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("mousedown", onOutside);
      window.removeEventListener("blur", onBlur);
    };
  }, [menu, setContextMenu]);

  if (!menu) return null;

  const { track, playlistId, playlistIndex } = menu;
  const isFav = favoriteIds.has(track.id);
  const isDownloaded =
    downloadedIds.has(track.id) ||
    Boolean(track.external_id && downloadedIds.has(track.external_id)) ||
    track.source.toLowerCase() === "local";

  return (
    <div
      ref={menuRef}
      style={{ left: coords.left, top: coords.top }}
      onClick={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      className="fixed z-50 w-56 rounded-lg bg-[var(--bg-rail)] p-1.5 shadow-2xl border border-[var(--border-subtle)] text-xs text-[var(--text-secondary)] select-none"
    >
      <div className="px-2 py-1.5 border-b border-[var(--border-subtle)] mb-1">
        <div dir="auto" className="truncate font-semibold text-[var(--text-primary)]">{track.title}</div>
        <div dir="auto" className="truncate text-[11px] text-[var(--text-muted)]">{track.artist}</div>
      </div>

      <button
        type="button"
        onClick={() => {
          setContextMenu(null);
          api.playTrack(track).catch(() => {});
        }}
        className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
      >
        <Play className="h-3.5 w-3.5" /> {isDownloaded ? "Play Offline" : "Play Now"}
      </button>

      <button
        type="button"
        onClick={() => {
          setContextMenu(null);
          api.queuePlayNext(track).catch(() => {});
        }}
        className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
      >
        <ListEnd className="h-3.5 w-3.5" /> Play Next
      </button>

      <button
        type="button"
        onClick={() => {
          setContextMenu(null);
          api.queueAdd(track).catch(() => {});
        }}
        className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
      >
        <ListPlus className="h-3.5 w-3.5" /> Add to Queue
      </button>

      <button
        type="button"
        onClick={() => {
          setContextMenu(null);
          api.toggleFavorite(track).catch(() => {});
        }}
        className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
      >
        <Heart className={`h-3.5 w-3.5 ${isFav ? "fill-current text-[var(--danger)]" : ""}`} />
        {isFav ? "Remove from Favorites" : "Save to Favorites"}
      </button>

      <button
        type="button"
        onClick={async () => {
          setContextMenu(null);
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
        className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
      >
        <Download className="h-3.5 w-3.5" /> {isDownloaded ? "Downloaded (Offline Ready)" : "Download Audio"}
      </button>

      {(track.external_id || track.webpage_url.startsWith("spotify:") || track.webpage_url.startsWith("deezer:") || track.webpage_url.startsWith("apple:")) ? (
        <button
          type="button"
          onClick={() => {
            setContextMenu(null);
            setRematchTrack(track);
          }}
          className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Change Audio Match
        </button>
      ) : null}

      {playlists.length > 0 ? (
        <div className="my-1 border-t border-[var(--border-subtle)] pt-1">
          <div className="px-2 py-0.5 text-[10px] font-bold uppercase text-[var(--text-muted)]">
            Add to Playlist
          </div>
          <div className="max-h-28 overflow-y-auto">
            {playlists.map((pl) => (
              <button
                key={pl.id}
                type="button"
                onClick={async () => {
                  setContextMenu(null);
                  await api.addTracksToPlaylist(pl.id, [track]);
                  addToast(`Added to ${pl.name}`, "success");
                }}
                className="flex w-full items-center gap-2 rounded px-2 py-1 hover:bg-[var(--accent)] hover:text-white cursor-pointer"
              >
                <Plus className="h-3 w-3 shrink-0" />
                <span className="truncate">{pl.name}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      <div className="my-1 border-t border-[var(--border-subtle)] pt-1">
        <button
          type="button"
          onClick={() => {
            setContextMenu(null);
            navigator.clipboard?.writeText(track.webpage_url);
            addToast("Track URL copied", "success");
          }}
          className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Copy className="h-3.5 w-3.5" /> Copy Track Link
        </button>

        {playlistId && playlistIndex !== undefined ? (
          <button
            type="button"
            onClick={() => {
              setContextMenu(null);
              api.removePlaylistTrack(playlistId, playlistIndex).catch(() => {});
            }}
            className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-[var(--danger)] hover:bg-[var(--danger)]/15 cursor-pointer"
          >
            <Trash2 className="h-3.5 w-3.5" /> Remove from Playlist
          </button>
        ) : null}
      </div>
    </div>
  );
}
