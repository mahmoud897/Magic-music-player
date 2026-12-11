import { useEffect } from "react";
import { api } from "../api/client";
import { useAppStore } from "../store/useAppStore";

export function useKeyboardShortcuts() {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput =
        target != null &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      const ctrl = e.ctrlKey || e.metaKey;

      if (ctrl && e.key.toLowerCase() === "k") {
        e.preventDefault();
        const st = useAppStore.getState();
        st.setCommandPaletteOpen(!st.commandPaletteOpen);
        return;
      }

      if (ctrl && e.key === ",") {
        e.preventDefault();
        const st = useAppStore.getState();
        st.setSettingsOpen(!st.settingsOpen);
        return;
      }

      if (ctrl && e.key.toLowerCase() === "f") {
        e.preventDefault();
        useAppStore.getState().setRoute({ view: "search" });
        window.setTimeout(() => document.getElementById("mmp-search-input")?.focus(), 40);
        return;
      }

      if (e.key === "Escape") {
        const st = useAppStore.getState();
        if (st.commandPaletteOpen) st.setCommandPaletteOpen(false);
        else if (st.importModalOpen) st.setImportModalOpen(false);
        else if (st.rematchTrack) st.setRematchTrack(null);
        else if (st.settingsOpen) st.setSettingsOpen(false);
        else if (st.contextMenu) st.setContextMenu(null);
        return;
      }

      if (isInput) return;

      const st = useAppStore.getState();
      if (st.settingsOpen || st.commandPaletteOpen || st.importModalOpen) return;

      if (e.code === "Space") {
        e.preventDefault();
        api.togglePause().catch(() => {});
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        api.seek(st.playback.position + 5).catch(() => {});
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        api.seek(Math.max(0, st.playback.position - 5)).catch(() => {});
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        const step = st.settings?.volume_step || 5;
        const maxV = st.settings?.max_volume || 100;
        api.setVolume(Math.min(maxV, st.playback.volume + step)).catch(() => {});
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        const step = st.settings?.volume_step || 5;
        api.setVolume(Math.max(0, st.playback.volume - step)).catch(() => {});
      } else if (e.key.toLowerCase() === "m") {
        api.toggleMute().catch(() => {});
      } else if (e.key.toLowerCase() === "l") {
        st.toggleRightPanel("lyrics");
      } else if (e.key.toLowerCase() === "q") {
        st.toggleRightPanel("queue");
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);
}
