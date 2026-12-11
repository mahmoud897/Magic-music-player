import { Moon, X } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";

export function SleepTimerPopover({ onClose }: { onClose: () => void }) {
  const sleepTimer = useAppStore((s) => s.playback.sleep_timer);
  const [customMins, setCustomMins] = useState("20");

  const presets = [15, 25, 30, 45, 60];

  return (
    <div className="absolute bottom-0 left-14 z-50 w-60 rounded-xl bg-[var(--bg-rail)] p-3 shadow-2xl border border-[var(--border-subtle)] text-xs">
      <div className="flex items-center justify-between pb-2 mb-2 border-b border-[var(--border-subtle)]">
        <span className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
          <Moon className="h-3.5 w-3.5 text-[var(--accent)]" /> Sleep / Focus Timer
        </span>
        <button type="button" onClick={onClose} className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {sleepTimer.active ? (
        <div className="mb-2.5 rounded-lg bg-[var(--accent-soft)] p-2 text-[var(--text-primary)]">
          <div className="font-medium">
            {sleepTimer.end_of_track
              ? "Stops at end of track"
              : `Stops in ${Math.ceil(sleepTimer.remaining_seconds / 60)}m (${sleepTimer.remaining_seconds}s)`}
          </div>
          <button
            type="button"
            onClick={() => {
              api.setSleepTimer({ cancel: true }).catch(() => {});
              onClose();
            }}
            className="mt-1.5 text-[11px] font-semibold text-[var(--danger)] hover:underline cursor-pointer"
          >
            Cancel Timer
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-3 gap-1.5 mb-2">
        {presets.map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => {
              api.setSleepTimer({ minutes: m }).catch(() => {});
              onClose();
            }}
            className="rounded-md bg-[var(--bg-stage)] py-1.5 font-medium text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
          >
            {m === 25 ? "25m Focus" : `${m}m`}
          </button>
        ))}
        <button
          type="button"
          onClick={() => {
            api.setSleepTimer({ end_of_track: true }).catch(() => {});
            onClose();
          }}
          className="rounded-md bg-[var(--bg-stage)] py-1.5 font-medium text-[var(--text-secondary)] hover:bg-[var(--accent)] hover:text-white cursor-pointer"
        >
          End Track
        </button>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          const mins = Math.max(1, parseInt(customMins, 10) || 15);
          api.setSleepTimer({ minutes: mins }).catch(() => {});
          onClose();
        }}
        className="flex items-center gap-1.5"
      >
        <input
          type="number"
          min={1}
          max={480}
          value={customMins}
          onChange={(e) => setCustomMins(e.target.value)}
          className="w-16 rounded bg-[var(--bg-input)] px-2 py-1 text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
        />
        <span className="text-[var(--text-muted)]">min</span>
        <button
          type="submit"
          className="ml-auto rounded bg-[var(--accent)] px-2.5 py-1 font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
        >
          Start
        </button>
      </form>
    </div>
  );
}
