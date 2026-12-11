import { Loader2 } from "lucide-react";
import { useEffect } from "react";
import { IconRail } from "./components/IconRail";
import { MiniPlayer } from "./components/MiniPlayer";
import { PlayerBar } from "./components/PlayerBar";
import { RightPanel } from "./components/RightPanel";
import { Sidebar } from "./components/Sidebar";
import { ToastContainer } from "./components/ToastContainer";
import { TrackContextMenu } from "./components/TrackContextMenu";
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
  const miniPlayer = useAppStore((s) => s.miniPlayer);

  useKeyboardShortcuts();

  useEffect(() => {
    connectWebSocket();
  }, [connectWebSocket]);

  if (!hydrated) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-[var(--bg-rail)] text-[var(--text-secondary)]">
        <Loader2 className="mr-2.5 h-5 w-5 animate-spin text-[var(--accent)]" />
        <span className="text-sm font-medium">Starting Magic Music Player...</span>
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

        <main className="flex flex-1 flex-col overflow-hidden bg-[var(--bg-stage)]">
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
