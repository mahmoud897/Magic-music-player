import {
  Compass,
  Download,
  FileMusic,
  Home,
  Library,
  Minimize2,
  Moon,
  Plus,
  Settings,
} from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";
import { SleepTimerPopover } from "./modals/SleepTimerPopover";

interface RailButtonProps {
  active?: boolean;
  label: string;
  badge?: number;
  accent?: boolean;
  green?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}

function RailButton({ active, label, badge, accent, green, onClick, children }: RailButtonProps) {
  return (
    <div className="group relative flex items-center justify-center w-full">
      <span
        className={`absolute left-0 w-1 rounded-r-full bg-[var(--text-primary)] transition-all duration-150 ${
          active ? "h-9 opacity-100" : "h-0 opacity-0 group-hover:h-4 group-hover:opacity-100"
        }`}
      />
      <button
        type="button"
        title={label}
        onClick={onClick}
        className={`relative flex h-11 w-11 items-center justify-center transition-all duration-150 cursor-pointer ${
          active
            ? "rounded-2xl bg-[var(--accent)] text-white shadow-md"
            : green
            ? "rounded-3xl bg-[var(--bg-stage)] text-[var(--success)] hover:rounded-2xl hover:bg-[var(--success)] hover:text-white"
            : accent
            ? "rounded-3xl bg-[var(--accent)]/20 text-[var(--accent)] hover:rounded-2xl hover:bg-[var(--accent)] hover:text-white"
            : "rounded-3xl bg-[var(--bg-stage)] text-[var(--text-secondary)] hover:rounded-2xl hover:bg-[var(--accent)] hover:text-white"
        }`}
      >
        {children}
        {badge && badge > 0 ? (
          <span className="absolute -bottom-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-[var(--danger)] px-1 text-[10px] font-bold text-white ring-2 ring-[var(--bg-rail)]">
            {badge > 99 ? "99+" : badge}
          </span>
        ) : null}
      </button>
    </div>
  );
}

export function IconRail() {
  const route = useAppStore((s) => s.route);
  const setRoute = useAppStore((s) => s.setRoute);
  const playlists = useAppStore((s) => s.playlists);
  const downloads = useAppStore((s) => s.downloads);
  const sleepTimer = useAppStore((s) => s.playback.sleep_timer);
  const setImportModalOpen = useAppStore((s) => s.setImportModalOpen);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const [sleepOpen, setSleepOpen] = useState(false);

  const activeDownloadCount = downloads.tasks.filter(
    (t) => t.status === "downloading" || t.status === "queued" || t.status === "processing"
  ).length;
  const pinnedPlaylists = playlists.filter((p) => p.pinned).slice(0, 6);

  return (
    <aside className="relative z-20 flex h-full w-[68px] shrink-0 flex-col items-center gap-2 bg-[var(--bg-rail)] py-3 select-none border-r border-[var(--border-subtle)]">
      <RailButton
        label="Home"
        active={route.view === "home"}
        onClick={() => setRoute({ view: "home" })}
      >
        <Home className="h-5 w-5" />
      </RailButton>

      <RailButton
        label="Search (Ctrl+F)"
        active={route.view === "search"}
        onClick={() => setRoute({ view: "search" })}
      >
        <Compass className="h-5 w-5" />
      </RailButton>

      <RailButton
        label="Library"
        active={route.view === "library"}
        onClick={() => setRoute({ view: "library", tab: "favorites" })}
      >
        <Library className="h-5 w-5" />
      </RailButton>

      <RailButton
        label="Downloads"
        badge={activeDownloadCount}
        active={route.view === "downloads"}
        onClick={() => setRoute({ view: "downloads" })}
      >
        <Download className="h-5 w-5" />
      </RailButton>

      <RailButton
        label="Local Music"
        active={route.view === "local"}
        onClick={() => setRoute({ view: "local" })}
      >
        <FileMusic className="h-5 w-5" />
      </RailButton>

      <div className="my-1 h-[2px] w-8 rounded-full bg-[var(--border-subtle)]" />

      <div className="flex flex-1 flex-col items-center gap-2 overflow-y-auto overflow-x-hidden w-full py-0.5">
        {pinnedPlaylists.map((pl) => {
          const isActive = route.view === "playlist" && route.playlistId === pl.id;
          const initials = pl.name
            .split(/\s+/)
            .slice(0, 2)
            .map((w) => w[0]?.toUpperCase() || "")
            .join("") || "P";
          return (
            <RailButton
              key={pl.id}
              label={`${pl.name} (${pl.track_count})`}
              active={isActive}
              onClick={() => setRoute({ view: "playlist", playlistId: pl.id })}
            >
              <span className="text-xs font-bold tracking-tight">{initials}</span>
            </RailButton>
          );
        })}

        <RailButton
          label="New or Import Playlist (Spotify / YT / SC)"
          green
          onClick={() => setImportModalOpen(true)}
        >
          <Plus className="h-5 w-5" />
        </RailButton>
      </div>

      <div className="my-1 h-[2px] w-8 rounded-full bg-[var(--border-subtle)]" />

      <div className="relative">
        <RailButton
          label="Sleep / Focus Timer"
          active={sleepTimer.active}
          onClick={() => setSleepOpen((v) => !v)}
        >
          <Moon className="h-5 w-5" />
        </RailButton>
        {sleepOpen ? <SleepTimerPopover onClose={() => setSleepOpen(false)} /> : null}
      </div>

      <RailButton
        label="Mini Player"
        onClick={() => api.toggleMiniPlayer(true).catch(() => {})}
      >
        <Minimize2 className="h-5 w-5" />
      </RailButton>

      <RailButton
        label="Settings (Ctrl+,)"
        onClick={() => setSettingsOpen(true, "appearance")}
      >
        <Settings className="h-5 w-5" />
      </RailButton>
    </aside>
  );
}
