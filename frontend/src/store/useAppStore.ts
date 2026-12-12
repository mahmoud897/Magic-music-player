import { create } from "zustand";
import { api, AUTH_TOKEN } from "../api/client";
import type {
  ActiveRoute,
  AppSettings,
  Diagnostics,
  DownloadsState,
  DownloadTask,
  EqState,
  LocalFolder,
  LyricsPayload,
  PlaybackState,
  PlaylistSummary,
  ProviderStatus,
  QueueState,
  Track,
  UpdateInfo,
} from "../types/mmp";

export interface ToastItem {
  id: string;
  message: string;
  level: "info" | "success" | "error";
}

export interface ContextMenuState {
  track: Track;
  x: number;
  y: number;
  playlistId?: string;
  playlistIndex?: number;
  queueIndex?: number;
}

const ACCENT_MAP: Record<string, { base: string; hover: string; soft: string }> = {
  blurple: { base: "#5865f2", hover: "#4752c4", soft: "rgba(88, 101, 242, 0.18)" },
  refined_blue: { base: "#3a76ad", hover: "#4f8ac0", soft: "rgba(58, 118, 173, 0.2)" },
  violet: { base: "#7557c9", hover: "#8a70d8", soft: "rgba(117, 87, 201, 0.2)" },
  teal: { base: "#258f7d", hover: "#37a693", soft: "rgba(37, 143, 125, 0.2)" },
  emerald: { base: "#23a559", hover: "#1e8f4d", soft: "rgba(35, 165, 89, 0.2)" },
  rose: { base: "#da3760", hover: "#e44c72", soft: "rgba(218, 55, 96, 0.2)" },
  amber: { base: "#d99226", hover: "#e6a43e", soft: "rgba(217, 146, 38, 0.2)" },
};

export function applyThemeToDom(settings: AppSettings | null): void {
  if (!settings) return;
  const root = document.documentElement;
  root.setAttribute("data-theme", settings.theme || "discord_dark");
  root.classList.toggle("reduced-motion", Boolean(settings.reduced_motion || settings.low_power_mode));
  root.style.fontSize = `${Math.round((settings.ui_scale || 1.0) * 16)}px`;

  const accKey = settings.accent_color || "blurple";
  const mapped = ACCENT_MAP[accKey];
  if (mapped) {
    root.style.setProperty("--accent", mapped.base);
    root.style.setProperty("--accent-hover", mapped.hover);
    root.style.setProperty("--accent-soft", mapped.soft);
  } else if (/^#[0-9a-fA-F]{6}$/.test(accKey)) {
    root.style.setProperty("--accent", accKey);
    root.style.setProperty("--accent-hover", accKey);
    root.style.setProperty("--accent-soft", `${accKey}33`);
  }
}

interface AppStore {
  connected: boolean;
  hydrated: boolean;
  version: string;
  route: ActiveRoute;
  rightPanel: "none" | "queue" | "lyrics";

  settings: AppSettings | null;
  playback: PlaybackState;
  queue: QueueState;
  favoriteIds: Set<string>;
  favorites: Track[];
  recentPlays: Track[];
  mostPlayed: Track[];
  playlists: PlaylistSummary[];
  activePlaylistDetail: { playlist: PlaylistSummary; tracks: Track[] } | null;

  downloads: DownloadsState;
  downloadedIds: Set<string>;
  recentSearches: string[];
  searchQuery: string;
  searchResults: Track[];
  searchLoading: boolean;
  searchGeneration: number;
  providerStatuses: Record<string, ProviderStatus>;
  detectedPlaylistUrl: { platform: string; kind: string; url: string } | null;

  lyrics: LyricsPayload;
  eq: EqState | null;
  localFolders: LocalFolder[];
  localTracks: Track[];
  diagnostics: Diagnostics | null;
  updateInfo: UpdateInfo | null;
  checkingUpdates: boolean;
  updateBannerHidden: boolean;

  miniPlayer: boolean;
  alwaysOnTop: boolean;

  // Modals & overlays
  settingsOpen: boolean;
  settingsSection: string;
  commandPaletteOpen: boolean;
  importModalOpen: boolean;
  rematchTrack: Track | null;
  contextMenu: ContextMenuState | null;
  toasts: ToastItem[];

  // Actions
  connectWebSocket: () => void;
  setRoute: (route: ActiveRoute) => void;
  setRightPanel: (panel: "none" | "queue" | "lyrics") => void;
  toggleRightPanel: (panel: "queue" | "lyrics") => void;

  setSettingsOpen: (open: boolean, section?: string) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  setImportModalOpen: (open: boolean) => void;
  setRematchTrack: (track: Track | null) => void;
  setContextMenu: (menu: ContextMenuState | null) => void;
  addToast: (message: string, level?: "info" | "success" | "error") => void;
  removeToast: (id: string) => void;

  runSearch: (
    query: string,
    refresh?: boolean,
    options?: Record<string, unknown>,
    autoPlayFirst?: boolean
  ) => Promise<void>;
  loadPlaylistDetail: (playlistId: string) => Promise<void>;
  refreshLyrics: () => Promise<void>;
  refreshDiagnostics: () => Promise<void>;
  checkForUpdates: (force?: boolean) => Promise<UpdateInfo | null>;
  dismissUpdate: (skipPermanently?: boolean) => Promise<void>;
  updateSettings: (patch: Partial<AppSettings>) => Promise<void>;
  applySettings: (next: AppSettings) => void;
}

const DEFAULT_PLAYBACK: PlaybackState = {
  track: null,
  status: "idle",
  paused: true,
  position: 0,
  duration: 0,
  volume: 70,
  muted: false,
  repeat: "off",
  shuffle: false,
  speed: 1.0,
  is_favorite: false,
  sleep_timer: { active: false, end_of_track: false, minutes: null, remaining_seconds: 0 },
};

let wsInstance: WebSocket | null = null;
let reconnectTimer: number | null = null;
let activeSearchReqId = 0;

export const useAppStore = create<AppStore>((set, get) => ({
  connected: false,
  hydrated: false,
  version: "2.0.0",
  route: { view: "home" },
  rightPanel: "queue",

  settings: null,
  playback: DEFAULT_PLAYBACK,
  queue: { tracks: [], current_index: -1, repeat: "off", shuffle: false },
  favoriteIds: new Set<string>(),
  favorites: [],
  recentPlays: [],
  mostPlayed: [],
  playlists: [],
  activePlaylistDetail: null,

  downloads: { tasks: [], files: [], download_dir: "", downloaded_ids: [] },
  downloadedIds: new Set<string>(),
  recentSearches: [],
  searchQuery: "",
  searchResults: [],
  searchLoading: false,
  searchGeneration: 0,
  providerStatuses: {},
  detectedPlaylistUrl: null,

  lyrics: { track_id: null, synced: [], plain: null },
  eq: null,
  localFolders: [],
  localTracks: [],
  diagnostics: null,
  updateInfo: null,
  checkingUpdates: false,
  updateBannerHidden: false,

  miniPlayer: false,
  alwaysOnTop: false,

  settingsOpen: false,
  settingsSection: "appearance",
  commandPaletteOpen: false,
  importModalOpen: false,
  rematchTrack: null,
  contextMenu: null,
  toasts: [],

  connectWebSocket: () => {
    if (wsInstance && (wsInstance.readyState === WebSocket.OPEN || wsInstance.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws?token=${encodeURIComponent(AUTH_TOKEN)}`;
    const ws = new WebSocket(wsUrl);
    wsInstance = ws;

    ws.onopen = () => {
      set({ connected: true });
      if (reconnectTimer) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    ws.onclose = () => {
      set({ connected: false });
      wsInstance = null;
      if (!reconnectTimer) {
        reconnectTimer = window.setTimeout(() => {
          reconnectTimer = null;
          get().connectWebSocket();
        }, 1200);
      }
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { type: string; payload: any };
        const { type, payload } = msg;

        if (type === "hydrate") {
          applyThemeToDom(payload.settings);
          set({
            hydrated: true,
            version: payload.version || "2.0.0",
            settings: payload.settings,
            playback: payload.playback || DEFAULT_PLAYBACK,
            queue: payload.queue || { tracks: [], current_index: -1, repeat: "off", shuffle: false },
            favoriteIds: new Set<string>(payload.library?.favorite_ids || []),
            favorites: payload.library?.favorites || [],
            recentPlays: payload.library?.recent || [],
            mostPlayed: payload.library?.most_played || [],
            playlists: payload.library?.playlists || [],
            downloads: payload.downloads || { tasks: [], files: [], download_dir: "", downloaded_ids: [] },
            downloadedIds: new Set<string>(payload.downloads?.downloaded_ids || []),
            recentSearches: payload.recent_searches || [],
            eq: payload.eq || null,
            localFolders: payload.local_folders || [],
            localTracks: payload.local_tracks || [],
            updateInfo: payload.update || null,
            miniPlayer: Boolean(payload.desktop?.mini_player),
            alwaysOnTop: Boolean(payload.desktop?.always_on_top),
          });
          return;
        }

        if (type === "playback_tick") {
          set((s) => ({
            playback: {
              ...s.playback,
              position: payload.position ?? s.playback.position,
              duration: payload.duration ?? s.playback.duration,
              paused: payload.paused ?? s.playback.paused,
              volume: payload.volume ?? s.playback.volume,
              status: payload.status ?? s.playback.status,
              sleep_timer: payload.sleep_timer ?? s.playback.sleep_timer,
            },
          }));
          return;
        }

        if (type === "playback_state") {
          const prevId = get().playback.track?.id;
          const nextId = payload.track?.id;
          set({ playback: payload });
          if (nextId && nextId !== prevId && get().rightPanel === "lyrics") {
            get().refreshLyrics();
          }
          return;
        }

        if (type === "queue_updated") {
          set({ queue: payload });
          return;
        }

        if (type === "library_updated") {
          set({
            favoriteIds: new Set<string>(payload.favorite_ids || []),
            favorites: payload.favorites || [],
            recentPlays: payload.recent || [],
            mostPlayed: payload.most_played || [],
            playlists: payload.playlists || [],
          });
          const activeRoute = get().route;
          if (activeRoute.view === "playlist") {
            get().loadPlaylistDetail(activeRoute.playlistId);
          }
          return;
        }

        if (type === "history_updated") {
          set({
            recentPlays: payload.recent || [],
            mostPlayed: payload.most_played || [],
          });
          return;
        }

        if (type === "search_partial") {
          const gen = Number(payload.generation || 0);
          if (payload.query === get().searchQuery && gen >= get().searchGeneration) {
            set({ searchResults: payload.results || [], searchGeneration: gen });
          }
          return;
        }

        if (type === "search_provider_status") {
          set((s) => ({
            providerStatuses: {
              ...s.providerStatuses,
              [payload.provider]: payload,
            },
          }));
          return;
        }

        if (type === "recent_searches_updated") {
          set({ recentSearches: payload.recent_searches || [] });
          return;
        }

        if (type === "download_updated") {
          const updatedTask = payload as DownloadTask;
          set((s) => {
            const others = s.downloads.tasks.filter((t) => t.track.id !== updatedTask.track.id);
            const nextIds = new Set(s.downloadedIds);
            if (updatedTask.status === "completed") {
              nextIds.add(updatedTask.track.id);
              if (updatedTask.track.external_id) {
                nextIds.add(updatedTask.track.external_id);
              }
            }
            return {
              downloadedIds: nextIds,
              downloads: {
                ...s.downloads,
                tasks: [updatedTask, ...others],
              },
            };
          });
          if (updatedTask.status === "completed") {
            api
              .getDownloads()
              .then((dl) => set({ downloads: dl, downloadedIds: new Set<string>(dl.downloaded_ids || []) }))
              .catch(() => {});
          }
          return;
        }

        if (type === "downloads_updated") {
          set({
            downloads: payload,
            downloadedIds: new Set<string>(payload.downloaded_ids || []),
          });
          return;
        }

        if (type === "settings_updated") {
          applyThemeToDom(payload.settings);
          set({ settings: payload.settings });
          return;
        }

        if (type === "eq_updated") {
          set({ eq: payload });
          return;
        }

        if (type === "local_files_updated") {
          set({
            localTracks: payload.tracks || [],
            localFolders: payload.folders || [],
          });
          return;
        }

        if (type === "desktop_updated") {
          set({
            miniPlayer: Boolean(payload.mini_player),
            alwaysOnTop: Boolean(payload.always_on_top),
          });
          return;
        }

        if (type === "update_available") {
          set({ updateInfo: payload as UpdateInfo, updateBannerHidden: false });
          return;
        }

        if (type === "update_dismissed") {
          set({ updateInfo: null, updateBannerHidden: true });
          return;
        }

        if (type === "toast") {
          get().addToast(payload.message, payload.level || "info");
        }
      } catch {
        // ignore malformed frame
      }
    };
  },

  setRoute: (route) => {
    set({ route });
    if (route.view === "playlist") {
      get().loadPlaylistDetail(route.playlistId);
    } else if (route.view === "downloads") {
      api
        .getDownloads()
        .then((dl) => set({ downloads: dl, downloadedIds: new Set<string>(dl.downloaded_ids || []) }))
        .catch(() => {});
    } else if (route.view === "local") {
      api.getLocalFiles().then((lf) => set({ localFolders: lf.folders, localTracks: lf.tracks })).catch(() => {});
    }
  },

  setRightPanel: (panel) => {
    set({ rightPanel: panel });
    if (panel === "lyrics") {
      get().refreshLyrics();
    }
  },

  toggleRightPanel: (panel) => {
    const next = get().rightPanel === panel ? "none" : panel;
    get().setRightPanel(next);
  },

  setSettingsOpen: (open, section) =>
    set((s) => ({
      settingsOpen: open,
      settingsSection: section || s.settingsSection,
    })),

  setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
  setImportModalOpen: (open) => set({ importModalOpen: open }),
  setRematchTrack: (track) => set({ rematchTrack: track }),
  setContextMenu: (menu) => set({ contextMenu: menu }),

  addToast: (message, level = "info") => {
    const notificationsEnabled = get().settings?.notifications_enabled;
    if (notificationsEnabled === false && level !== "error") {
      return;
    }
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, message, level }] }));
    window.setTimeout(() => get().removeToast(id), 3600);
  },

  removeToast: (id) =>
    set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  runSearch: async (query, refresh = false, options, autoPlayFirst = false) => {
    const clean = query.trim();
    if (!clean) return;
    const reqId = ++activeSearchReqId;
    set({
      searchQuery: clean,
      searchLoading: true,
      detectedPlaylistUrl: null,
      providerStatuses: {},
      route: { view: "search" },
    });
    try {
      const res = await api.search(clean, refresh, options);
      if (reqId !== activeSearchReqId) return;
      if (res.detected_playlist) {
        set({
          detectedPlaylistUrl: res.detected_playlist,
          searchResults: [],
          searchLoading: false,
        });
        return;
      }
      const results = res.results || [];
      set({
        searchResults: results,
        searchGeneration: res.generation || 0,
        searchLoading: false,
      });
      if (autoPlayFirst && results.length > 0) {
        api.playTrack(results[0], results, 0).catch(() => {});
      }
    } catch (err: any) {
      if (reqId !== activeSearchReqId) return;
      set({ searchLoading: false });
      get().addToast(err?.message || "Search failed", "error");
    }
  },

  loadPlaylistDetail: async (playlistId) => {
    try {
      const detail = await api.getPlaylistDetail(playlistId);
      set({ activePlaylistDetail: detail });
    } catch {
      set({ activePlaylistDetail: null });
    }
  },

  refreshLyrics: async () => {
    try {
      const data = await api.getCurrentLyrics();
      set({ lyrics: data });
    } catch {
      // ignore
    }
  },

  refreshDiagnostics: async () => {
    try {
      const diag = await api.getDiagnostics();
      set({ diagnostics: diag });
    } catch {
      // ignore
    }
  },

  checkForUpdates: async (force = true) => {
    set({ checkingUpdates: true });
    try {
      const info = await api.checkUpdates(force);
      set({
        updateInfo: info,
        checkingUpdates: false,
        updateBannerHidden: info.update_available ? false : get().updateBannerHidden,
      });
      if (force) {
        if (info.error) {
          get().addToast(`Could not check for updates: ${info.error}`, "error");
        } else if (info.update_available) {
          get().addToast(`Voltra v${info.latest_version} is available!`, "success");
        } else {
          get().addToast(`You're up to date (Voltra v${info.current_version})`, "info");
        }
      }
      return info;
    } catch (err: any) {
      set({ checkingUpdates: false });
      if (force) {
        get().addToast(err?.message || "Update check failed", "error");
      }
      return null;
    }
  },

  dismissUpdate: async (skipPermanently = false) => {
    const info = get().updateInfo;
    set({ updateBannerHidden: true });
    if (skipPermanently && info?.latest_version) {
      try {
        await api.dismissUpdate(info.latest_version);
        set({ updateInfo: null });
      } catch {
        // ignore
      }
    }
  },

  updateSettings: async (patch) => {
    const current = get().settings;
    if (current) {
      const optimistic = { ...current, ...patch };
      applyThemeToDom(optimistic);
      set({ settings: optimistic });
    }
    const res = await api.updateSettings(patch);
    applyThemeToDom(res.settings);
    set({ settings: res.settings });
  },

  applySettings: (next) => {
    applyThemeToDom(next);
    set({ settings: next });
  },
}));
