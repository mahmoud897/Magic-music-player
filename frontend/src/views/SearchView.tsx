import { ArrowDownWideNarrow, CheckCircle2, Link2, Loader2, RefreshCw, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { TrackList } from "../components/TrackList";
import { useAppStore } from "../store/useAppStore";

export function SearchView() {
  const searchQuery = useAppStore((s) => s.searchQuery);
  const searchResults = useAppStore((s) => s.searchResults);
  const searchLoading = useAppStore((s) => s.searchLoading);
  const recentSearches = useAppStore((s) => s.recentSearches);
  const providerStatuses = useAppStore((s) => s.providerStatuses);
  const detectedPlaylistUrl = useAppStore((s) => s.detectedPlaylistUrl);
  const settings = useAppStore((s) => s.settings);
  const runSearch = useAppStore((s) => s.runSearch);
  const setRoute = useAppStore((s) => s.setRoute);
  const addToast = useAppStore((s) => s.addToast);

  const [input, setInput] = useState(searchQuery);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [showSuggest, setShowSuggest] = useState(false);

  const [sourceFilter, setSourceFilter] = useState<string>(settings?.default_search_source || "all");
  const [fetchedSource, setFetchedSource] = useState<string>("all");
  const [searchType, setSearchType] = useState<string>("all");
  const [durationFilter, setDurationFilter] = useState<string>("any");
  const [sortBy, setSortBy] = useState<string>("relevance");
  const [page, setPage] = useState(1);
  const [importingDetected, setImportingDetected] = useState(false);

  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setInput(searchQuery);
  }, [searchQuery]);

  useEffect(() => {
    if (!searchQuery && settings?.default_search_source) {
      setSourceFilter(settings.default_search_source);
    }
  }, [settings?.default_search_source, searchQuery]);

  useEffect(() => {
    const clean = input.trim();
    if (!settings?.search_suggestions || clean.length < 2 || clean.startsWith("http")) {
      setSuggestions([]);
      return;
    }
    const timer = window.setTimeout(() => {
      api
        .getSuggestions(clean)
        .then((res) => setSuggestions(res.suggestions || []))
        .catch(() => {});
    }, 180);
    return () => window.clearTimeout(timer);
  }, [input, settings?.search_suggestions]);

  const executeSearch = (
    q: string,
    refresh = false,
    nextPage = 1,
    overrideSource?: string,
    autoPlayFirst = false
  ) => {
    const targetSource = overrideSource ?? sourceFilter;
    setShowSuggest(false);
    setPage(nextPage);
    setFetchedSource(targetSource);
    runSearch(
      q,
      refresh,
      {
        source: targetSource,
        search_type: searchType,
        duration_filter: durationFilter,
        sort_by: sortBy,
        page: nextPage,
      },
      autoPlayFirst
    );
  };

  // Client-side source pill narrowing if results already loaded
  const visibleResults =
    sourceFilter === "all"
      ? searchResults
      : searchResults.filter((t) => {
          const s = t.source.toLowerCase();
          if (sourceFilter === "ytmusic") return s.includes("youtube music");
          if (sourceFilter === "youtube") return s === "youtube";
          if (sourceFilter === "soundcloud") return s.includes("soundcloud");
          return true;
        });

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Search Header */}
      <div className="px-5 pt-4 pb-3 border-b border-[var(--border-subtle)] space-y-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            executeSearch(input, false, 1, undefined, Boolean(settings?.quick_play_on_enter));
          }}
          className="relative flex items-center gap-2"
        >
          <div className="flex flex-1 items-center gap-2.5 rounded-xl bg-[var(--bg-input)] px-3.5 py-2.5 ring-1 ring-[var(--border-subtle)] focus-within:ring-[var(--accent)]">
            <Search className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
            <input
              ref={inputRef}
              id="mmp-search-input"
              type="text"
              dir="auto"
              value={input}
              onFocus={() => setShowSuggest(true)}
              onBlur={() => window.setTimeout(() => setShowSuggest(false), 160)}
              onChange={(e) => {
                setInput(e.target.value);
                setShowSuggest(true);
              }}
              placeholder="Search YouTube, YT Music & SoundCloud (English / العربية) or paste link..."
              className="w-full bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
            />
            {input ? (
              <button
                type="button"
                onClick={() => {
                  setInput("");
                  inputRef.current?.focus();
                }}
                className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            ) : null}
          </div>

          <button
            type="submit"
            disabled={searchLoading}
            className="flex items-center gap-2 rounded-xl bg-[var(--accent)] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
          >
            {searchLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            Search
          </button>

          {searchQuery ? (
            <button
              type="button"
              title="Refresh from network"
              onClick={() => executeSearch(searchQuery, true, 1)}
              className="rounded-xl bg-[var(--bg-sidebar)] p-2.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-white border border-[var(--border-subtle)] cursor-pointer"
            >
              <RefreshCw className={`h-4 w-4 ${searchLoading ? "animate-spin" : ""}`} />
            </button>
          ) : null}

          {/* Autocomplete Dropdown */}
          {showSuggest && suggestions.length > 0 ? (
            <div className="absolute left-0 right-24 top-12 z-40 rounded-xl bg-[var(--bg-rail)] p-1.5 shadow-2xl border border-[var(--border-subtle)]">
              {suggestions.map((sug) => (
                <button
                  key={sug}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    setInput(sug);
                    executeSearch(sug, false, 1);
                  }}
                  dir="auto"
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-1.5 text-left text-xs text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
                >
                  <Search className="h-3 w-3 shrink-0 opacity-60" />
                  <span className="truncate">{sug}</span>
                </button>
              ))}
            </div>
          ) : null}
        </form>

        {/* Recent Search Pills */}
        {recentSearches.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-[11px] font-semibold text-[var(--text-muted)] mr-1">Recent:</span>
            {recentSearches.map((term) => (
              <button
                key={term}
                type="button"
                dir="auto"
                onClick={() => {
                  setInput(term);
                  executeSearch(term, false, 1);
                }}
                className="rounded-full bg-[var(--bg-sidebar)] px-2.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white transition-colors cursor-pointer"
              >
                {term}
              </button>
            ))}
            <button
              type="button"
              onClick={() => api.clearRecentSearches().catch(() => {})}
              className="ml-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
            >
              Clear
            </button>
          </div>
        ) : null}

        {/* Source Chips + Advanced Filters */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              { id: "all", label: "All Sources" },
              { id: "ytmusic", label: "YT Music", provider: "YouTube Music" },
              { id: "youtube", label: "YouTube", provider: "YouTube" },
              { id: "soundcloud", label: "SoundCloud", provider: "SoundCloud" },
            ].map((tab) => {
              const st = tab.provider ? providerStatuses[tab.provider] : undefined;
              const active = sourceFilter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    setSourceFilter(tab.id);
                    if (!searchQuery) return;
                    // Re-query backend whenever switching away from a narrowed search or when results are empty.
                    const alreadyHasSource = fetchedSource === "all" || fetchedSource === tab.id;
                    if (!alreadyHasSource || searchResults.length === 0) {
                      executeSearch(searchQuery, false, 1, tab.id);
                    }
                  }}
                  className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                    active
                      ? "bg-[var(--accent)] text-white"
                      : "bg-[var(--bg-sidebar)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                  }`}
                >
                  <span>{tab.label}</span>
                  {st?.state === "done" ? (
                    <span className="text-[10px] opacity-80">
                      ({st.count}) · {Math.round(st.duration_ms)}ms
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={searchType}
              onChange={(e) => {
                setSearchType(e.target.value);
                if (searchQuery) {
                  runSearch(searchQuery, false, {
                    source: sourceFilter,
                    search_type: e.target.value,
                    duration_filter: durationFilter,
                    sort_by: sortBy,
                    page: 1,
                  });
                }
              }}
              className="rounded-lg bg-[var(--bg-sidebar)] px-2 py-1 text-xs text-[var(--text-secondary)] outline-none border border-[var(--border-subtle)]"
            >
              <option value="all">Type: All</option>
              <option value="songs">Songs Only</option>
              <option value="videos">Videos</option>
            </select>

            <select
              value={durationFilter}
              onChange={(e) => {
                setDurationFilter(e.target.value);
                if (searchQuery) {
                  runSearch(searchQuery, false, {
                    source: sourceFilter,
                    search_type: searchType,
                    duration_filter: e.target.value,
                    sort_by: sortBy,
                    page: 1,
                  });
                }
              }}
              className="rounded-lg bg-[var(--bg-sidebar)] px-2 py-1 text-xs text-[var(--text-secondary)] outline-none border border-[var(--border-subtle)]"
            >
              <option value="any">Duration: Any</option>
              <option value="short">Short (&lt; 4m)</option>
              <option value="medium">Medium (4–10m)</option>
              <option value="long">Long / Mixes (&gt; 10m)</option>
            </select>

            <div className="flex items-center gap-1 rounded-lg bg-[var(--bg-sidebar)] px-2 py-1 border border-[var(--border-subtle)]">
              <ArrowDownWideNarrow className="h-3.5 w-3.5 text-[var(--text-muted)]" />
              <select
                value={sortBy}
                onChange={(e) => {
                  setSortBy(e.target.value);
                  if (searchQuery) {
                    runSearch(searchQuery, false, {
                      source: sourceFilter,
                      search_type: searchType,
                      duration_filter: durationFilter,
                      sort_by: e.target.value,
                      page: 1,
                    });
                  }
                }}
                className="bg-transparent text-xs text-[var(--text-secondary)] outline-none"
              >
                <option value="relevance">Relevance</option>
                <option value="views">Most Played</option>
                <option value="duration_asc">Shortest</option>
                <option value="duration_desc">Longest</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Detected Playlist Banner */}
      {detectedPlaylistUrl ? (
        <div className="mx-5 mt-4 flex items-center justify-between gap-4 rounded-xl bg-[var(--success)]/15 p-4 border border-[var(--success)]/40">
          <div className="flex items-center gap-3">
            <Link2 className="h-5 w-5 text-[var(--success)]" />
            <div>
              <div className="text-sm font-bold text-[var(--text-primary)]">
                Detected {detectedPlaylistUrl.platform.toUpperCase()} {detectedPlaylistUrl.kind} link!
              </div>
              <div className="text-xs text-[var(--text-secondary)]">
                Import it directly into your library to listen with zero ads.
              </div>
            </div>
          </div>
          <button
            type="button"
            disabled={importingDetected}
            onClick={async () => {
              setImportingDetected(true);
              try {
                const res = await api.importPlaylistUrl(detectedPlaylistUrl.url);
                setRoute({ view: "playlist", playlistId: res.playlist.id });
              } catch (err: any) {
                addToast(err?.message || "Import failed", "error");
              } finally {
                setImportingDetected(false);
              }
            }}
            className="flex items-center gap-2 rounded-lg bg-[var(--success)] px-4 py-2 text-xs font-semibold text-white cursor-pointer"
          >
            {importingDetected ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
            Import Ad-Free Playlist
          </button>
        </div>
      ) : null}

      {/* Virtualized Results */}
      <TrackList
        tracks={visibleResults}
        emptyText={
          searchLoading
            ? "Searching YouTube Music, YouTube & SoundCloud..."
            : searchQuery
            ? `No results found for "${searchQuery}".`
            : "Search for any song, artist, or paste a YouTube / SoundCloud / Spotify link."
        }
      />

      {visibleResults.length > 0 ? (
        <div className="flex justify-center py-2.5 border-t border-[var(--border-subtle)] bg-[var(--bg-stage)]">
          <button
            type="button"
            disabled={searchLoading}
            onClick={() => executeSearch(searchQuery, true, page + 1)}
            className="rounded-lg bg-[var(--bg-sidebar)] px-4 py-1.5 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
          >
            {searchLoading ? "Loading more..." : "Load More Results"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
