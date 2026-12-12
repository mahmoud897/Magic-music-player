import { Check, Loader2, Play, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";
import type { Track } from "../../types/mmp";
import { sourceBadgeMeta } from "../../utils/format";

export function RematchModal() {
  const track = useAppStore((s) => s.rematchTrack);
  const setTrack = useAppStore((s) => s.setRematchTrack);
  const addToast = useAppStore((s) => s.addToast);

  const [candidates, setCandidates] = useState<Track[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!track) return;
    setLoading(true);
    setCandidates([]);
    api
      .getRematchCandidates(track)
      .then((res) => setCandidates(res.candidates || []))
      .catch(() => addToast("Failed to search alternatives", "error"))
      .finally(() => setLoading(false));
  }, [track, addToast]);

  if (!track) return null;

  const sourceKey = track.external_id || track.webpage_url || track.id;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
      onClick={() => setTrack(null)}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl rounded-2xl bg-[var(--bg-sidebar)] p-5 shadow-2xl border border-[var(--border-subtle)]"
      >
        <div className="flex items-center justify-between pb-3 border-b border-[var(--border-subtle)]">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-[var(--text-primary)]">
              <RefreshCw className="h-4 w-4 text-[var(--accent)]" /> Change Ad-Free Audio Match
            </h2>
            <p dir="auto" className="text-xs text-[var(--text-muted)]">
              Target: {track.title} — {track.artist} ({track.duration_label})
            </p>
          </div>
          <button
            type="button"
            onClick={() => setTrack(null)}
            className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 max-h-80 overflow-y-auto space-y-1.5">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-xs text-[var(--text-muted)]">
              <Loader2 className="h-4 w-4 animate-spin" /> Finding best ad-free matches...
            </div>
          ) : candidates.length === 0 ? (
            <div className="py-10 text-center text-xs text-[var(--text-muted)]">No alternatives found.</div>
          ) : (
            candidates.map((cand) => {
              const badge = sourceBadgeMeta(cand.source);
              return (
                <div
                  key={cand.webpage_url}
                  className="flex items-center justify-between gap-3 rounded-lg bg-[var(--bg-stage)] px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div dir="auto" className="truncate font-semibold text-[var(--text-primary)]">
                      {cand.title}
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-[var(--text-muted)]">
                      <span dir="auto" className="truncate">{cand.artist}</span>
                      <span>· {cand.duration_label}</span>
                      <span
                        className="rounded px-1.5 py-0.2 text-[10px] font-semibold text-white"
                        style={{ backgroundColor: badge.color }}
                      >
                        {badge.label}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      title="Preview"
                      onClick={() => api.playTrack(cand).catch(() => {})}
                      className="rounded-md bg-[var(--bg-rail)] p-1.5 text-[var(--text-secondary)] hover:text-white cursor-pointer"
                    >
                      <Play className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.selectRematch(sourceKey, cand);
                        setTrack(null);
                        await api.playTrack({
                          ...cand,
                          external_id: sourceKey,
                          thumbnail_url: track.thumbnail_url || cand.thumbnail_url,
                        });
                      }}
                      className="flex items-center gap-1 rounded-md bg-[var(--accent)] px-2.5 py-1.5 font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                    >
                      <Check className="h-3.5 w-3.5" /> Use This
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
