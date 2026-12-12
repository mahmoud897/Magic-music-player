import { useVirtualizer } from "@tanstack/react-virtual";
import {
  Copy,
  ListMusic,
  Mic2,
  Music2,
  Power,
  Radio,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import { formatDuration } from "../utils/format";
import { ConfirmModal } from "./modals/ConfirmModal";

export function RightPanel() {
  const rightPanel = useAppStore((s) => s.rightPanel);
  const setRightPanel = useAppStore((s) => s.setRightPanel);
  const queue = useAppStore((s) => s.queue);
  const playback = useAppStore((s) => s.playback);
  const lyrics = useAppStore((s) => s.lyrics);
  const settings = useAppStore((s) => s.settings);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const addToast = useAppStore((s) => s.addToast);

  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [savingPl, setSavingPl] = useState(false);
  const [plName, setPlName] = useState("");
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);
  const activeLineRef = useRef<HTMLButtonElement>(null);
  const queueScrollRef = useRef<HTMLDivElement>(null);

  const synced = lyrics.synced || [];
  const offsetSec = (settings?.lyrics_offset_ms || 0) / 1000;
  const effectivePos = playback.position + offsetSec;
  let activeLyricIdx = -1;
  for (let i = 0; i < synced.length; i++) {
    if (synced[i].timestamp <= effectivePos) {
      activeLyricIdx = i;
    } else {
      break;
    }
  }

  const queueVirtualizer = useVirtualizer({
    count: queue.tracks.length,
    getScrollElement: () => queueScrollRef.current,
    estimateSize: () => 46,
    overscan: 10,
  });

  useEffect(() => {
    if (rightPanel === "lyrics" && settings?.auto_karaoke_scroll && activeLineRef.current) {
      activeLineRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [activeLyricIdx, rightPanel, settings?.auto_karaoke_scroll]);

  if (rightPanel === "none") return null;

  const fontSizeClass =
    settings?.lyrics_font_size === "sm"
      ? "text-xs"
      : settings?.lyrics_font_size === "lg"
      ? "text-base"
      : settings?.lyrics_font_size === "xl"
      ? "text-lg"
      : "text-sm";

  const handleClearQueueClick = () => {
    if (settings?.confirm_clear_queue !== false && queue.tracks.length > 1) {
      setConfirmClearOpen(true);
      return;
    }
    api.queueClear().catch(() => {});
  };

  return (
    <aside className="flex h-full w-[310px] shrink-0 flex-col bg-[var(--bg-sidebar)] border-l border-[var(--border-subtle)] select-none">
      {/* Header Tabs */}
      <div className="flex items-center justify-between px-3 py-2.5 border-b border-[var(--border-subtle)]">
        <div className="flex items-center gap-1 rounded-lg bg-[var(--bg-rail)] p-0.5">
          <button
            type="button"
            onClick={() => setRightPanel("queue")}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors cursor-pointer ${
              rightPanel === "queue"
                ? "bg-[var(--accent)] text-white"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            <ListMusic className="h-3.5 w-3.5" />
            Queue ({queue.tracks.length})
          </button>
          <button
            type="button"
            onClick={() => setRightPanel("lyrics")}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors cursor-pointer ${
              rightPanel === "lyrics"
                ? "bg-[var(--accent)] text-white"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            <Mic2 className="h-3.5 w-3.5" />
            Lyrics
          </button>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            title="Hide Panel"
            onClick={() => setRightPanel("none")}
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
          <span className="mx-0.5 h-4 w-px bg-[var(--border-subtle)]" />
          <button
            type="button"
            title="Quit Voltra completely (exit background & tray)"
            onClick={() => api.quitApp().catch(() => {})}
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--danger)]/15 hover:text-[var(--danger)] transition-colors cursor-pointer"
          >
            <Power className="h-4 w-4" />
          </button>
        </div>
      </div>

      {rightPanel === "queue" ? (
        <div className="flex flex-1 flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-1 px-3 py-2 border-b border-[var(--border-subtle)] text-xs">
            <button
              type="button"
              onClick={() => updateSettings({ auto_radio: !settings?.auto_radio })}
              className={`flex items-center gap-1.5 rounded-md px-2 py-1 font-medium transition-colors cursor-pointer ${
                settings?.auto_radio
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "bg-[var(--bg-rail)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              }`}
              title="Automatically queue similar tracks when queue ends"
            >
              <Radio className="h-3.5 w-3.5" />
              Auto-Radio {settings?.auto_radio ? "ON" : "OFF"}
            </button>
            <div className="flex items-center gap-1">
              {queue.tracks.length > 0 ? (
                <>
                  <button
                    type="button"
                    title="Save Queue as Playlist"
                    onClick={() => {
                      setPlName(playback.track ? `${playback.track.title} Mix` : "Queue Mix");
                      setSavingPl((v) => !v);
                    }}
                    className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <Save className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Clear Queue"
                    onClick={handleClearQueueClick}
                    className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--danger)]/20 hover:text-[var(--danger)] cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </>
              ) : null}
            </div>
          </div>

          {savingPl ? (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!plName.trim()) return;
                await api.saveQueueAsPlaylist(plName.trim());
                setSavingPl(false);
                addToast(`Saved playlist "${plName.trim()}"`, "success");
              }}
              className="flex items-center gap-1.5 px-3 py-2 bg-[var(--bg-rail)] border-b border-[var(--border-subtle)]"
            >
              <input
                type="text"
                value={plName}
                onChange={(e) => setPlName(e.target.value)}
                placeholder="Playlist name..."
                className="flex-1 rounded bg-[var(--bg-input)] px-2 py-1 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)] focus:ring-[var(--accent)]"
              />
              <button
                type="submit"
                className="rounded bg-[var(--accent)] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                Save
              </button>
            </form>
          ) : null}

          <div ref={queueScrollRef} className="flex-1 overflow-y-auto p-2">
            {queue.tracks.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-12 text-center text-xs text-[var(--text-muted)]">
                <Music2 className="mb-2 h-8 w-8 opacity-40" />
                <p>Queue is empty</p>
              </div>
            ) : (
              <div
                style={{
                  height: `${queueVirtualizer.getTotalSize()}px`,
                  width: "100%",
                  position: "relative",
                }}
              >
                {queueVirtualizer.getVirtualItems().map((vRow) => {
                  const idx = vRow.index;
                  const tr = queue.tracks[idx];
                  const isCurrent = idx === queue.current_index;
                  return (
                    <div
                      key={`${tr.id}-${idx}`}
                      draggable
                      onDragStart={() => setDragIdx(idx)}
                      onDragOver={(e) => {
                        if (dragIdx !== null) e.preventDefault();
                      }}
                      onDrop={() => {
                        if (dragIdx !== null && dragIdx !== idx) {
                          api.queueReorder(dragIdx, idx).catch(() => {});
                        }
                        setDragIdx(null);
                      }}
                      onDragEnd={() => setDragIdx(null)}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: "42px",
                        transform: `translateY(${vRow.start}px)`,
                      }}
                      className={`group flex items-center gap-2 rounded-md px-2 text-xs transition-colors cursor-pointer ${
                        isCurrent
                          ? "bg-[var(--accent-soft)] text-[var(--text-primary)] ring-1 ring-[var(--accent)]/40"
                          : "hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
                      }`}
                    >
                      <span className="w-4 shrink-0 text-center text-[11px] text-[var(--text-muted)]">
                        {isCurrent ? "▶" : idx + 1}
                      </span>
                      <div className="min-w-0 flex-1" onClick={() => api.queueJump(idx).catch(() => {})}>
                        <div dir="auto" className={`truncate font-medium ${isCurrent ? "text-[var(--accent)]" : ""}`}>
                          {tr.title}
                        </div>
                        <div dir="auto" className="truncate text-[11px] text-[var(--text-muted)]">
                          {tr.artist}
                        </div>
                      </div>
                      <span className="text-[11px] tabular-nums text-[var(--text-muted)]">
                        {tr.duration_label || formatDuration(tr.duration)}
                      </span>
                      <button
                        type="button"
                        title="Remove from queue"
                        onClick={(e) => {
                          e.stopPropagation();
                          api.queueRemove(idx).catch(() => {});
                        }}
                        className="rounded p-1 opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="flex flex-1 flex-col overflow-hidden">
          <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border-subtle)] text-xs text-[var(--text-muted)]">
            <div className="flex items-center gap-1">
              <span>Sync:</span>
              <button
                type="button"
                onClick={() => updateSettings({ lyrics_offset_ms: (settings?.lyrics_offset_ms || 0) - 250 })}
                className="rounded bg-[var(--bg-rail)] px-1.5 py-0.5 hover:text-[var(--text-primary)] cursor-pointer"
              >
                -250ms
              </button>
              <span className="tabular-nums px-1">{settings?.lyrics_offset_ms || 0}ms</span>
              <button
                type="button"
                onClick={() => updateSettings({ lyrics_offset_ms: (settings?.lyrics_offset_ms || 0) + 250 })}
                className="rounded bg-[var(--bg-rail)] px-1.5 py-0.5 hover:text-[var(--text-primary)] cursor-pointer"
              >
                +250ms
              </button>
            </div>
            {(synced.length > 0 || lyrics.plain) ? (
              <button
                type="button"
                title="Copy Lyrics"
                onClick={() => {
                  const text = synced.length
                    ? synced.map((l) => l.text).join("\n")
                    : lyrics.plain || "";
                  navigator.clipboard?.writeText(text);
                  addToast("Lyrics copied to clipboard", "success");
                }}
                className="rounded p-1 hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <Copy className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>

          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-2">
            {!playback.track ? (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">
                Play a song to load synchronized lyrics.
              </div>
            ) : synced.length > 0 ? (
              synced.map((line, i) => {
                const isActive = i === activeLyricIdx;
                return (
                  <button
                    key={`${line.timestamp}-${i}`}
                    ref={isActive ? activeLineRef : undefined}
                    type="button"
                    onClick={() => api.seek(line.timestamp).catch(() => {})}
                    dir="auto"
                    className={`block w-full text-left rounded-md px-2 py-1 transition-all cursor-pointer ${fontSizeClass} ${
                      isActive
                        ? "bg-[var(--accent-soft)] text-[var(--text-primary)] font-semibold scale-[1.01]"
                        : "text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
                    }`}
                  >
                    {settings?.lyrics_show_timestamps ? (
                      <span className="mr-2 text-[10px] opacity-60 tabular-nums">
                        [{formatDuration(line.timestamp)}]
                      </span>
                    ) : null}
                    {line.text || "♪"}
                  </button>
                );
              })
            ) : lyrics.plain ? (
              <pre dir="auto" className={`whitespace-pre-wrap font-sans leading-relaxed text-[var(--text-secondary)] ${fontSizeClass}`}>
                {lyrics.plain}
              </pre>
            ) : (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">
                No lyrics found for "{playback.track.title}".
              </div>
            )}
          </div>
        </div>
      )}

      <ConfirmModal
        open={confirmClearOpen}
        title="Clear Playback Queue?"
        message={`This will stop playback and remove all ${queue.tracks.length} tracks from your current queue.`}
        confirmLabel="Clear Queue"
        onCancel={() => setConfirmClearOpen(false)}
        onConfirm={() => {
          setConfirmClearOpen(false);
          api.queueClear().catch(() => {});
        }}
      />
    </aside>
  );
}
