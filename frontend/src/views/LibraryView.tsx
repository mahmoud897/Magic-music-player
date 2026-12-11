import { Clock, Flame, Heart, Play, Search } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { TrackList } from "../components/TrackList";
import { useAppStore } from "../store/useAppStore";

export function LibraryView({ initialTab = "favorites" }: { initialTab?: "favorites" | "recent" | "most_played" }) {
  const favorites = useAppStore((s) => s.favorites);
  const recentPlays = useAppStore((s) => s.recentPlays);
  const mostPlayed = useAppStore((s) => s.mostPlayed);
  const setRoute = useAppStore((s) => s.setRoute);

  const [filter, setFilter] = useState("");
  const tab = initialTab;

  const sourceList = tab === "favorites" ? favorites : tab === "recent" ? recentPlays : mostPlayed;
  const filtered = filter.trim()
    ? sourceList.filter(
        (t) =>
          t.title.toLowerCase().includes(filter.toLowerCase()) ||
          t.artist.toLowerCase().includes(filter.toLowerCase())
      )
    : sourceList;

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-4 border-b border-[var(--border-subtle)]">
        <div className="flex items-center gap-1 rounded-xl bg-[var(--bg-rail)] p-1">
          <button
            type="button"
            onClick={() => setRoute({ view: "library", tab: "favorites" })}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer ${
              tab === "favorites" ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
            }`}
          >
            <Heart className="h-3.5 w-3.5" /> Favorites ({favorites.length})
          </button>
          <button
            type="button"
            onClick={() => setRoute({ view: "library", tab: "recent" })}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer ${
              tab === "recent" ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
            }`}
          >
            <Clock className="h-3.5 w-3.5" /> Recently Played ({recentPlays.length})
          </button>
          <button
            type="button"
            onClick={() => setRoute({ view: "library", tab: "most_played" })}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer ${
              tab === "most_played" ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
            }`}
          >
            <Flame className="h-3.5 w-3.5" /> Most Played ({mostPlayed.length})
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 ring-1 ring-[var(--border-subtle)]">
            <Search className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            <input
              type="text"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter library..."
              className="w-40 bg-transparent text-xs text-[var(--text-primary)] outline-none"
            />
          </div>
          {filtered.length > 0 ? (
            <button
              type="button"
              onClick={() => api.playTrack(filtered[0], filtered, 0).catch(() => {})}
              className="flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              <Play className="h-3.5 w-3.5 fill-current" /> Play All
            </button>
          ) : null}
        </div>
      </div>

      <TrackList
        tracks={filtered}
        emptyText={
          tab === "favorites"
            ? "No favorites yet. Click the heart on any song to save it."
            : "No playback history yet."
        }
      />
    </div>
  );
}
