import { ListMusic, Power } from "lucide-react";
import { useEffect } from "react";
import { api } from "./api/client";
import { IconRail } from "./components/IconRail";
import { MiniPlayer } from "./components/MiniPlayer";
import { PlayerBar } from "./components/PlayerBar";
import { RightPanel } from "./components/RightPanel";
import { Sidebar } from "./components/Sidebar";
import { ToastContainer } from "./components/ToastContainer";
import { TrackContextMenu } from "./components/TrackContextMenu";
import { UpdateBanner } from "./components/UpdateBanner";
import { VoltBoltLoader } from "./components/VoltEffects";
import { CommandPalette } from "./components/modals/CommandPalette";
import { ImportPlaylistModal } from "./components/modals/ImportPlaylistModal";
import { RematchModal } from "./components/modals/RematchModal";
import { SettingsModal } from "./components/modals/SettingsModal";
import { useKeyboardShortcuts } from "./hooks/useKeyboardShortcuts";
import { useAppStore } from "./store/useAppStore";
import { DownloadsView } from "./views/DownloadsView";
import { HomeView } from "./views/HomeView";
import { LibraryView } from "./views/LibraryView";
import { LocalFilesView } from "./views/LocalFilesView";
import { PlaylistView } from "./views/PlaylistView";
import { SearchView } from "./views/SearchView";

export function App() {
  const connectWebSocket = useAppStore((s) => s.connectWebSocket);
  const hydrated = useAppStore((s) => s.hydrated);
  const route = useAppStore((s) => s.route);
  const rightPanel = useAppStore((s) => s.rightPanel);
  const setRightPanel = useAppStore((s) => s.setRightPanel);
  const miniPlayer = useAppStore((s) => s.miniPlayer);

  useKeyboardShortcuts();

  useEffect(() => {
    connectWebSocket();
  }, [connectWebSocket]);

  if (!hydrated) {
    return (
      <div className="flex h-screen w-screen flex-col items-center justify-center gap-3.5 bg-[var(--bg-rail)] text-[var(--text-secondary)]">
        <div className="rounded-2xl volt-ring-pulse">
          <img
            src="/voltra-logo.png"
            alt="Voltra"
            className="h-14 w-14 rounded-2xl shadow-lg"
          />
        </div>
        <div className="flex items-center gap-2">
          <VoltBoltLoader className="h-4 w-4 text-[var(--accent)]" />
          <span className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
            Starting Voltra...
          </span>
        </div>
      </div>
    );
  }

  if (miniPlayer) {
    return (
      <>
        <MiniPlayer />
        <ToastContainer />
      </>
    );
  }

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[var(--bg-rail)] text-[var(--text-primary)]">
      {/* Main 4-region Discord Workspace */}
      <div className="flex flex-1 overflow-hidden">
        <IconRail />
        <Sidebar />

        <main className="relative flex flex-1 flex-col overflow-hidden bg-[var(--bg-stage)]">
          {rightPanel === "none" ? (
            <div className="absolute top-2.5 right-3 z-30 flex items-center gap-1 rounded-lg bg-[var(--bg-sidebar)]/90 px-1.5 py-1 border border-[var(--border-subtle)] shadow-md backdrop-blur-sm">
              <button
                type="button"
                title="Show Queue / Lyrics Panel"
                onClick={() => setRightPanel("queue")}
                className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <ListMusic className="h-4 w-4" />
              </button>
              <span className="h-4 w-px bg-[var(--border-subtle)]" />
              <button
                type="button"
                title="Quit Voltra completely (exit background & tray)"
                onClick={() => api.quitApp().catch(() => {})}
                className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--danger)]/15 hover:text-[var(--danger)] transition-colors cursor-pointer"
              >
                <Power className="h-4 w-4" />
              </button>
            </div>
          ) : null}
          <UpdateBanner />
          {route.view === "home" ? <HomeView /> : null}
          {route.view === "search" ? <SearchView /> : null}
          {route.view === "library" ? <LibraryView initialTab={route.tab} /> : null}
          {route.view === "downloads" ? <DownloadsView /> : null}
          {route.view === "local" ? <LocalFilesView /> : null}
          {route.view === "playlist" ? <PlaylistView playlistId={route.playlistId} /> : null}
        </main>

        <RightPanel />
      </div>

      {/* Persistent Bottom Player Bar */}
      <PlayerBar />

      {/* Overlays & Modals */}
      <SettingsModal />
      <CommandPalette />
      <ImportPlaylistModal />
      <RematchModal />
      <TrackContextMenu />
      <ToastContainer />
    </div>
  );
}
export default App;
