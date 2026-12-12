import {
  AlertCircle,
  CheckCircle2,
  Download,
  Heart,
  ListMusic,
  Loader2,
  Mic2,
  Minimize2,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  Repeat1,
  Shuffle,
  SkipBack,
  SkipForward,
  Sliders,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import { formatDuration, sourceBadgeMeta } from "../utils/format";
import { TrackArtwork } from "./TrackArtwork";
import { VoltBoltLoader, VoltWave } from "./VoltEffects";
import { VoltSlider } from "./VoltSlider";

export function PlayerBar() {
  const playback = useAppStore((s) => s.playback);
  const settings = useAppStore((s) => s.settings);
  const rightPanel = useAppStore((s) => s.rightPanel);
  const downloadedIds = useAppStore((s) => s.downloadedIds);
  const downloadTasks = useAppStore((s) => s.downloads.tasks);
  const toggleRightPanel = useAppStore((s) => s.toggleRightPanel);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const setRematchTrack = useAppStore((s) => s.setRematchTrack);
  const addToast = useAppStore((s) => s.addToast);

  const [seekingPos, setSeekingPos] = useState<number | null>(null);
  const seekingRef = useRef<number | null>(null);
  const [speedOpen, setSpeedOpen] = useState(false);

  // Optimistic local volume draft with lightweight throttle so dragging doesn't hammer SQLite
  const [volDraft, setVolDraft] = useState<number | null>(null);
  const volTimerRef = useRef<number | null>(null);
  const latestVolRef = useRef<number>(70);

  const commitSeek = (pos?: number | null) => {
    const val = pos !== undefined ? pos : seekingRef.current;
    if (val !== null) {
      seekingRef.current = null;
      setSeekingPos(null);
      api.seek(val).catch(() => {});
    }
  };

  useEffect(() => {
    const onWindowPointerUp = () => {
      if (seekingRef.current !== null) {
        commitSeek();
      }
    };
    window.addEventListener("pointerup", onWindowPointerUp);
    return () => window.removeEventListener("pointerup", onWindowPointerUp);
  }, []);

  useEffect(() => {
    return () => {
      if (volTimerRef.current !== null) {
        window.clearTimeout(volTimerRef.current);
      }
    };
  }, []);

  const handleVolumeChange = (nextVol: number) => {
    setVolDraft(nextVol);
    latestVolRef.current = nextVol;
    if (volTimerRef.current === null) {
      volTimerRef.current = window.setTimeout(() => {
        volTimerRef.current = null;
        api.setVolume(latestVolRef.current).catch(() => {});
        setVolDraft(null);
      }, 65);
    }
  };

  const track = playback.track;
  const maxVol = settings?.max_volume ?? 100;
  const duration = playback.duration || track?.duration || 0;
  const displayPos = seekingPos !== null ? seekingPos : playback.position;
  const showThumbs = settings?.show_thumbnails !== false;
  const badge = track ? sourceBadgeMeta(track.source) : null;
  const isBusy = playback.status === "loading" || playback.status === "resolving";
  const isPlaying = playback.status === "playing" && !playback.paused;
  const isError = playback.status === "error";
  const showVisualizer = settings?.show_visualizer !== false;

  const isDownloaded =
    track != null &&
    (downloadedIds.has(track.id) ||
      Boolean(track.external_id && downloadedIds.has(track.external_id)) ||
      track.source.toLowerCase() === "local");
  const activeTask =
    track != null
      ? downloadTasks.find(
          (t) =>
            (t.status === "queued" || t.status === "downloading" || t.status === "processing") &&
            (t.track.id === track.id ||
              t.track.external_id === track.id ||
              (track.external_id && t.track.external_id === track.external_id))
        )
      : undefined;
  const canRematch =
    track != null &&
    Boolean(
      track.external_id ||
        track.webpage_url.startsWith("spotify:") ||
        track.webpage_url.startsWith("deezer:") ||
        track.webpage_url.startsWith("apple:")
    );

  const rtlDir = settings?.rtl_mode === "rtl" ? "rtl" : settings?.rtl_mode === "ltr" ? "ltr" : "auto";
  const displayedVol = volDraft !== null ? volDraft : playback.muted ? 0 : playback.volume;

  return (
    <footer className="relative z-30 flex h-[78px] shrink-0 items-center justify-between gap-4 bg-[var(--bg-player)] px-4 border-t border-[var(--border-subtle)] select-none">
      {/* Left: Now Playing Track Info */}
      <div className="flex w-[30%] min-w-[230px] items-center gap-3">
        <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-lg bg-[var(--bg-rail)] shadow-sm">
          <TrackArtwork url={track?.thumbnail_url} enabled={showThumbs} iconClassName="h-5 w-5" />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 min-w-0">
            <span dir={rtlDir} className="truncate text-sm font-semibold text-[var(--text-primary)]">
              {track ? track.title : "Nothing playing"}
            </span>
            {isPlaying && showVisualizer ? (
              <VoltWave active className="h-3 shrink-0 ml-0.5" />
            ) : isBusy ? (
              <VoltBoltLoader className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
            ) : null}
          </div>
          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] min-w-0">
            {isError ? (
              <button
                type="button"
                onClick={() => api.togglePause().catch(() => {})}
                className="inline-flex items-center gap-1 text-[var(--danger)] hover:underline cursor-pointer truncate"
                title="Playback failed — click to retry"
              >
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                <span>Playback error · Click to retry</span>
              </button>
            ) : (
              <span dir={rtlDir} className="truncate">
                {playback.status === "resolving"
                  ? "Finding ad-free audio..."
                  : playback.status === "loading"
                  ? "Loading stream..."
                  : track
                  ? track.artist
                  : "Search or import a playlist"}
              </span>
            )}
            {badge && !isError ? (
              <span
                className="shrink-0 rounded px-1.5 py-0.2 text-[10px] font-semibold text-white"
                style={{ backgroundColor: badge.color }}
              >
                {badge.label}
              </span>
            ) : null}
            {playback.playing_offline && !isError ? (
              <span className="shrink-0 rounded bg-[var(--success)]/20 px-1.5 py-0.2 text-[10px] font-semibold text-[var(--success)]">
                Offline
              </span>
            ) : null}
          </div>
        </div>

        {track ? (
          <div className="flex items-center gap-0.5 shrink-0">
            <button
              type="button"
              title={playback.is_favorite ? "Remove from Favorites" : "Save to Favorites"}
              onClick={() => api.toggleFavorite(track).catch(() => {})}
              className={`rounded-md p-1.5 transition-colors cursor-pointer ${
                playback.is_favorite
                  ? "text-[var(--danger)]"
                  : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Heart className={`h-4 w-4 ${playback.is_favorite ? "fill-current" : ""}`} />
            </button>

            <button
              type="button"
              title={
                activeTask
                  ? `Downloading (${Math.round(activeTask.percent)}%)`
                  : isDownloaded
                  ? "Downloaded (Offline Ready)"
                  : "Download current track"
              }
              onClick={async () => {
                try {
                  await api.startDownload(track);
                  addToast(
                    isDownloaded ? `Already downloaded: ${track.title}` : `Queued download: ${track.title}`,
                    isDownloaded ? "success" : "info"
                  );
                } catch (err: any) {
                  addToast(err?.message || "Download failed", "error");
                }
              }}
              className={`rounded-md p-1.5 transition-colors cursor-pointer ${
                isDownloaded
                  ? "text-[var(--success)]"
                  : activeTask
                  ? "text-[var(--accent)]"
                  : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              {activeTask ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : isDownloaded ? (
                <CheckCircle2 className="h-4 w-4" />
              ) : (
                <Download className="h-4 w-4" />
              )}
            </button>

            {canRematch ? (
              <button
                type="button"
                title="Change Ad-Free Audio Match"
                onClick={() => setRematchTrack(track)}
                className="rounded-md p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      {/* Center: Transport Controls + Seek Bar */}
      <div className="flex max-w-[44%] flex-1 flex-col items-center gap-1.5">
        <div className="flex items-center gap-3">
          <button
            type="button"
            title="Shuffle"
            onClick={() => api.toggleShuffle().catch(() => {})}
            className={`rounded-md p-1.5 transition-colors cursor-pointer ${
              playback.shuffle
                ? "text-[var(--accent)] bg-[var(--accent-soft)]"
                : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            }`}
          >
            <Shuffle className="h-4 w-4" />
          </button>

          <button
            type="button"
            title="Previous Track"
            onClick={() => api.prev().catch(() => {})}
            className="rounded-md p-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <SkipBack className="h-4 w-4 fill-current" />
          </button>

          <button
            type="button"
            title="Play / Pause (Space)"
            onClick={() => api.togglePause().catch(() => {})}
            className={`flex h-9 w-9 items-center justify-center rounded-full bg-[var(--text-primary)] text-[var(--bg-rail)] shadow hover:scale-105 transition-transform cursor-pointer ${
              isBusy ? "volt-ring-pulse" : ""
            }`}
          >
            {isBusy ? (
              <VoltBoltLoader className="h-4 w-4 text-[var(--accent)]" />
            ) : playback.paused ? (
              <Play className="h-4 w-4 fill-current translate-x-0.5" />
            ) : (
              <Pause className="h-4 w-4 fill-current" />
            )}
          </button>

          <button
            type="button"
            title="Next Track"
            onClick={() => api.next().catch(() => {})}
            className="rounded-md p-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <SkipForward className="h-4 w-4 fill-current" />
          </button>

          <button
            type="button"
            title={`Repeat: ${playback.repeat}`}
            onClick={() => api.cycleRepeat().catch(() => {})}
            className={`rounded-md p-1.5 transition-colors cursor-pointer ${
              playback.repeat !== "off"
                ? "text-[var(--accent)] bg-[var(--accent-soft)]"
                : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            }`}
          >
            {playback.repeat === "one" ? <Repeat1 className="h-4 w-4" /> : <Repeat className="h-4 w-4" />}
          </button>
        </div>

        <div className="flex w-full items-center gap-2.5 text-[11px] tabular-nums text-[var(--text-muted)]">
          <span className="w-10 text-right">{formatDuration(displayPos)}</span>
          <VoltSlider
            min={0}
            max={Math.max(1, duration)}
            step={0.5}
            value={Math.min(displayPos, Math.max(1, duration))}
            loading={isBusy}
            active={isPlaying}
            ariaLabel="Playback position"
            onChange={(v) => {
              seekingRef.current = v;
              setSeekingPos(v);
            }}
            onCommit={() => commitSeek()}
            className="flex-1"
          />
          <span className="w-10">{formatDuration(duration)}</span>
        </div>
      </div>

      {/* Right: Speed, EQ, Lyrics, Queue, Volume, Mini */}
      <div className="flex w-[26%] min-w-[220px] items-center justify-end gap-1.5">
        <div className="relative">
          <button
            type="button"
            title="Playback Speed"
            onClick={() => setSpeedOpen((v) => !v)}
            className={`rounded px-1.5 py-1 text-xs font-semibold transition-colors cursor-pointer ${
              playback.speed !== 1
                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
            }`}
          >
            {playback.speed}x
          </button>
          {speedOpen ? (
            <div
              className="absolute bottom-9 right-0 z-40 w-24 rounded-lg bg-[var(--bg-rail)] p-1 shadow-xl border border-[var(--border-subtle)]"
              onMouseLeave={() => setSpeedOpen(false)}
            >
              {[0.75, 0.9, 1.0, 1.15, 1.25, 1.5, 2.0].map((spd) => (
                <button
                  key={spd}
                  type="button"
                  onClick={() => {
                    setSpeedOpen(false);
                    api.setSpeed(spd).catch(() => {});
                  }}
                  className={`block w-full rounded px-2 py-1 text-left text-xs cursor-pointer ${
                    playback.speed === spd
                      ? "bg-[var(--accent)] text-white"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                  }`}
                >
                  {spd}x
                </button>
              ))}
            </div>
          ) : null}
        </div>

        <button
          type="button"
          title="10-Band Equalizer"
          onClick={() => setSettingsOpen(true, "eq")}
          className="rounded-md p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Sliders className="h-4 w-4" />
        </button>

        <button
          type="button"
          title="Lyrics (L)"
          onClick={() => toggleRightPanel("lyrics")}
          className={`rounded-md p-1.5 transition-colors cursor-pointer ${
            rightPanel === "lyrics"
              ? "bg-[var(--accent-soft)] text-[var(--accent)]"
              : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
          }`}
        >
          <Mic2 className="h-4 w-4" />
        </button>

        <button
          type="button"
          title="Up Next Queue (Q)"
          onClick={() => toggleRightPanel("queue")}
          className={`rounded-md p-1.5 transition-colors cursor-pointer ${
            rightPanel === "queue"
              ? "bg-[var(--accent-soft)] text-[var(--accent)]"
              : "text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
          }`}
        >
          <ListMusic className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-1.5 pl-1">
          <button
            type="button"
            title="Mute (M)"
            onClick={() => api.toggleMute().catch(() => {})}
            className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {playback.muted || displayedVol === 0 ? (
              <VolumeX className="h-4 w-4 text-[var(--danger)]" />
            ) : (
              <Volume2 className="h-4 w-4" />
            )}
          </button>
          <VoltSlider
            min={0}
            max={maxVol}
            step={1}
            value={displayedVol}
            active={!playback.muted && displayedVol > 0}
            boostThreshold={100}
            title={`Volume: ${displayedVol}%`}
            ariaLabel="Volume"
            compact
            onChange={(v) => handleVolumeChange(v)}
            onCommit={() => {
              if (volTimerRef.current !== null) {
                window.clearTimeout(volTimerRef.current);
                volTimerRef.current = null;
              }
              if (volDraft !== null) {
                api.setVolume(volDraft).catch(() => {});
                setVolDraft(null);
              }
            }}
            className="w-24"
          />
        </div>

        <button
          type="button"
          title="Mini Player"
          onClick={() => api.toggleMiniPlayer(true).catch(() => {})}
          className="hidden lg:inline-flex rounded-md p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Minimize2 className="h-4 w-4" />
        </button>
      </div>
    </footer>
  );
}
