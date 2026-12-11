import {
  Clock,
  Disc3,
  Flame,
  Link2,
  Loader2,
  Play,
  Plus,
  Search,
  Sparkles,
} from "lucide-react";
import { useState } from "react";
import { api, thumbProxyUrl } from "../api/client";
import { TrackList } from "../components/TrackList";
import { useAppStore } from "../store/useAppStore";
import { formatDuration, sourceBadgeMeta } from "../utils/format";

export function HomeView() {
  const playback = useAppStore((s) => s.playback);
  const recentPlays = useAppStore((s) => s.recentPlays);
  const mostPlayed = useAppStore((s) => s.mostPlayed);
  const playlists = useAppStore((s) => s.playlists);
  const setRoute = useAppStore((s) => s.setRoute);
  const setImportModalOpen = useAppStore((s) => s.setImportModalOpen);
  const runSearch = useAppStore((s) => s.runSearch);
  const addToast = useAppStore((s) => s.addToast);

  const [quickLink, setQuickLink] = useState("");
  const [importing, setImporting] = useState(false);

  const handleQuickImport = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = quickLink.trim();
    if (!val) return;
    if (val.startsWith("http://") || val.startsWith("https://")) {
      setImporting(true);
      try {
        const res = await api.importPlaylistUrl(val);
        setQuickLink("");
        setRoute({ view: "playlist", playlistId: res.playlist.id });
      } catch {
        // Not a playlist link; fall back to direct URL search
        await runSearch(val);
      } finally {
        setImporting(false);
      }
      return;
    }
    await runSearch(val);
  };

  return (
    <div className="flex flex-1 flex-col overflow-y-auto px-6 py-5 space-y-6">
      {/* Hero Banner */}
      <div className="rounded-2xl bg-gradient-to-br from-[var(--accent)]/25 via-[var(--bg-sidebar)] to-[var(--bg-rail)] p-6 border border-[var(--border-subtle)]">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 text-[11px] font-bold text-[var(--accent)] mb-2">
              <Sparkles className="h-3 w-3" /> AD-FREE WORK MUSIC ENGINE
            </div>
            <h1 className="text-2xl font-extrabold tracking-tight text-[var(--text-primary)]">
              Welcome back to Magic Music Player
            </h1>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Search YouTube, YT Music & SoundCloud or paste any Spotify / Deezer / Apple Music playlist link to play with zero ads.
            </p>
          </div>

          {playback.track ? (
            <button
              type="button"
              onClick={() => api.togglePause().catch(() => {})}
              className="flex items-center gap-3 rounded-xl bg-[var(--bg-rail)]/90 px-4 py-2.5 text-left hover:bg-[var(--bg-rail)] border border-[var(--border-subtle)] cursor-pointer"
            >
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--accent)] text-white">
                <Play className="h-4 w-4 fill-current translate-x-0.5" />
              </div>
              <div className="min-w-0 max-w-[200px]">
                <div className="text-[10px] font-bold uppercase text-[var(--accent)]">
                  {playback.paused ? "Resume Session" : "Now Playing"}
                </div>
                <div dir="auto" className="truncate text-xs font-semibold text-[var(--text-primary)]">
                  {playback.track.title}
                </div>
              </div>
            </button>
          ) : null}
        </div>

        {/* Instant Search / Playlist Paste Bar */}
        <form onSubmit={handleQuickImport} className="mt-5 flex items-center gap-2">
          <div className="flex flex-1 items-center gap-2.5 rounded-xl bg-[var(--bg-input)] px-3.5 py-2.5 ring-1 ring-[var(--border-subtle)] focus-within:ring-[var(--accent)]">
            <Search className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
            <input
              type="text"
              dir="auto"
              value={quickLink}
              onChange={(e) => setQuickLink(e.target.value)}
              placeholder="Search songs (English / العربية) or paste a Spotify / YouTube / SoundCloud / Deezer playlist URL..."
              className="w-full bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
            />
          </div>
          <button
            type="submit"
            disabled={importing}
            className="flex items-center gap-2 rounded-xl bg-[var(--accent)] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer shrink-0"
          >
            {importing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
            Go
          </button>
          <button
            type="button"
            onClick={() => setImportModalOpen(true)}
            className="flex items-center gap-1.5 rounded-xl bg-[var(--bg-sidebar)] px-3.5 py-2.5 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] cursor-pointer shrink-0"
          >
            <Plus className="h-4 w-4 text-[var(--success)]" /> Import Playlist
          </button>
        </form>
      </div>

      {/* Your Playlists Grid */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-[var(--text-secondary)]">
            <Disc3 className="h-4 w-4 text-[var(--accent)]" /> Your Playlists
          </h2>
          <button
            type="button"
            onClick={() => setImportModalOpen(true)}
            className="text-xs font-semibold text-[var(--accent)] hover:underline cursor-pointer"
          >
            + Import or Create
          </button>
        </div>

        {playlists.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--border-subtle)] bg-[var(--bg-sidebar)]/50 p-6 text-center text-xs text-[var(--text-muted)]">
            No playlists yet. Click <strong>Import Playlist</strong> to pull your Spotify, YouTube, or SoundCloud playlists ad-free!
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-3">
            {playlists.map((pl) => {
              const badge = sourceBadgeMeta(pl.source_platform);
              const cover = thumbProxyUrl(pl.cover_url);
              return (
                <button
                  key={pl.id}
                  type="button"
                  onClick={() => setRoute({ view: "playlist", playlistId: pl.id })}
                  className="group flex flex-col rounded-xl bg-[var(--bg-sidebar)] p-3 text-left transition-all hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] cursor-pointer"
                >
                  <div className="relative mb-2.5 aspect-square w-full overflow-hidden rounded-lg bg-[var(--bg-rail)]">
                    {cover ? (
                      <img src={cover} alt="" className="h-full w-full object-cover group-hover:scale-105 transition-transform" />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-[var(--text-muted)]">
                        <Disc3 className="h-10 w-10 opacity-40" />
                      </div>
                    )}
                    <span
                      className="absolute bottom-2 left-2 rounded px-1.5 py-0.5 text-[10px] font-bold text-white shadow"
                      style={{ backgroundColor: badge.color }}
                    >
                      {badge.label}
                    </span>
                  </div>
                  <div dir="auto" className="truncate text-sm font-semibold text-[var(--text-primary)]">
                    {pl.name}
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)]">
                    {pl.track_count} tracks · {formatDuration(pl.total_duration)}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Recently Played */}
      {recentPlays.length > 0 ? (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-[var(--text-secondary)]">
              <Clock className="h-4 w-4 text-[var(--text-muted)]" /> Jump Back In
            </h2>
            <button
              type="button"
              onClick={() => setRoute({ view: "library", tab: "recent" })}
              className="text-xs font-semibold text-[var(--accent)] hover:underline cursor-pointer"
            >
              View All
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {recentPlays.slice(0, 6).map((tr, i) => {
              const thumb = thumbProxyUrl(tr.thumbnail_url);
              return (
                <button
                  key={`${tr.id}-${i}`}
                  type="button"
                  onClick={() => api.playTrack(tr, recentPlays, i).catch(() => addToast("Playback error", "error"))}
                  className="group flex items-center gap-3 rounded-xl bg-[var(--bg-sidebar)] p-2 text-left hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] cursor-pointer"
                >
                  <div className="h-11 w-11 shrink-0 overflow-hidden rounded-lg bg-[var(--bg-rail)]">
                    {thumb ? (
                      <img src={thumb} alt="" className="h-full w-full object-cover" />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-[var(--text-muted)]">
                        <Play className="h-4 w-4" />
                      </div>
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div dir="auto" className="truncate text-xs font-semibold text-[var(--text-primary)]">
                      {tr.title}
                    </div>
                    <div dir="auto" className="truncate text-[11px] text-[var(--text-muted)]">
                      {tr.artist}
                    </div>
                  </div>
                  <div className="mr-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white opacity-0 group-hover:opacity-100 transition-opacity">
                    <Play className="h-3.5 w-3.5 fill-current translate-x-0.5" />
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* Most Played */}
      {mostPlayed.length > 0 ? (
        <section className="flex flex-col min-h-[260px]">
          <h2 className="mb-2 flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-[var(--text-secondary)]">
            <Flame className="h-4 w-4 text-[var(--warning)]" /> Heavy Rotation
          </h2>
          <div className="flex flex-1 rounded-xl bg-[var(--bg-sidebar)]/50 border border-[var(--border-subtle)] overflow-hidden min-h-[240px]">
            <TrackList tracks={mostPlayed.slice(0, 10)} />
          </div>
        </section>
      ) : null}
    </div>
  );
}
