import { Maximize2, Music2, Pause, Play, SkipBack, SkipForward, Volume2, VolumeX } from "lucide-react";
import { api, thumbProxyUrl } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import { formatDuration } from "../utils/format";

export function MiniPlayer() {
  const playback = useAppStore((s) => s.playback);
  const settings = useAppStore((s) => s.settings);
  const track = playback.track;
  const duration = playback.duration || track?.duration || 0;
  const pct = duration > 0 ? Math.min(100, (playback.position / duration) * 100) : 0;
  const thumbSrc = settings?.show_thumbnails !== false ? thumbProxyUrl(track?.thumbnail_url) : null;

  return (
    <div className="flex h-screen w-screen flex-col justify-between bg-[var(--bg-player)] p-3 select-none">
      <div className="flex items-center gap-3">
        <div className="h-12 w-12 shrink-0 overflow-hidden rounded-lg bg-[var(--bg-rail)]">
          {thumbSrc ? (
            <img src={thumbSrc} alt="" className="h-full w-full object-cover" />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-[var(--text-muted)]">
              <Music2 className="h-5 w-5" />
            </div>
          )}
        </div>

        <div className="min-w-0 flex-1">
          <div dir="auto" className="truncate text-sm font-semibold text-[var(--text-primary)]">
            {track ? track.title : "Nothing playing"}
          </div>
          <div dir="auto" className="truncate text-xs text-[var(--text-muted)]">
            {track ? `${track.artist} · ${formatDuration(playback.position)} / ${formatDuration(duration)}` : "Magic Music Player"}
          </div>
        </div>

        <button
          type="button"
          title="Expand Player"
          onClick={() => api.toggleMiniPlayer(false).catch(() => {})}
          className="rounded-md p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Maximize2 className="h-4 w-4" />
        </button>
      </div>

      {/* Progress Bar */}
      <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--bg-rail)]">
        <div
          className="h-full bg-[var(--accent)] transition-all duration-200"
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Controls */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => api.prev().catch(() => {})}
            className="rounded p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <SkipBack className="h-4 w-4 fill-current" />
          </button>
          <button
            type="button"
            onClick={() => api.togglePause().catch(() => {})}
            className="flex h-7 w-7 items-center justify-center rounded-full bg-[var(--accent)] text-white cursor-pointer"
          >
            {playback.paused ? <Play className="h-3.5 w-3.5 fill-current" /> : <Pause className="h-3.5 w-3.5 fill-current" />}
          </button>
          <button
            type="button"
            onClick={() => api.next().catch(() => {})}
            className="rounded p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <SkipForward className="h-4 w-4 fill-current" />
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => api.toggleMute().catch(() => {})}
            className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {playback.muted || playback.volume === 0 ? (
              <VolumeX className="h-3.5 w-3.5 text-[var(--danger)]" />
            ) : (
              <Volume2 className="h-3.5 w-3.5" />
            )}
          </button>
          <input
            type="range"
            min={0}
            max={settings?.max_volume ?? 100}
            value={playback.muted ? 0 : playback.volume}
            onChange={(e) => api.setVolume(Number(e.target.value)).catch(() => {})}
            className="discord-range w-20"
          />
        </div>
      </div>
    </div>
  );
}
