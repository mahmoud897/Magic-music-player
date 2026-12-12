import type {
  AppSettings,
  AudioDevice,
  Diagnostics,
  DownloadsState,
  EqState,
  LyricsPayload,
  PlaylistSummary,
  Track,
  UpdateInfo,
} from "../types/mmp";

function resolveAuthToken(): string {
  const params = new URLSearchParams(window.location.search);
  const urlTok = params.get("token");
  if (urlTok) {
    sessionStorage.setItem("mmp_token", urlTok);
    return urlTok;
  }
  return sessionStorage.getItem("mmp_token") || "";
}

export const AUTH_TOKEN = resolveAuthToken();

export function thumbProxyUrl(rawUrl?: string | null): string | null {
  if (!rawUrl) return null;
  if (!rawUrl.startsWith("http://") && !rawUrl.startsWith("https://")) return null;
  return `/api/thumb?url=${encodeURIComponent(rawUrl)}&token=${encodeURIComponent(AUTH_TOKEN)}`;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (AUTH_TOKEN) {
    headers.set("X-MMP-Token", AUTH_TOKEN);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let errMsg = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.error) errMsg = data.error;
    } catch {
      // ignore
    }
    throw new Error(errMsg);
  }
  const contentType = resp.headers.get("Content-Type") || "";
  if (contentType.includes("application/json")) {
    return (await resp.json()) as T;
  }
  return (await resp.text()) as unknown as T;
}

export const api = {
  getState: () => apiFetch<any>("/api/state"),
  getDiagnostics: () => apiFetch<Diagnostics>("/api/diagnostics"),
  getAudioDevices: () => apiFetch<{ devices: AudioDevice[] }>("/api/audio-devices"),

  search: (query: string, refresh = false, options?: Record<string, unknown>) =>
    apiFetch<{
      generation?: number;
      query: string;
      results: Track[];
      detected_playlist?: { platform: string; kind: string; url: string };
    }>("/api/search", {
      method: "POST",
      body: JSON.stringify({ query, refresh, options }),
    }),
  getSuggestions: (q: string) =>
    apiFetch<{ suggestions: string[] }>(`/api/suggestions?q=${encodeURIComponent(q)}`),
  clearRecentSearches: () =>
    apiFetch<{ recent_searches: string[] }>("/api/recent-searches", { method: "DELETE" }),

  playTrack: (track: Track, queue?: Track[], index = 0) =>
    apiFetch("/api/playback/play", {
      method: "POST",
      body: JSON.stringify({ track, queue, index }),
    }),
  togglePause: () => apiFetch("/api/playback/toggle", { method: "POST" }),
  pause: () => apiFetch("/api/playback/pause", { method: "POST" }),
  stop: () => apiFetch("/api/playback/stop", { method: "POST" }),
  next: () => apiFetch("/api/playback/next", { method: "POST" }),
  prev: () => apiFetch("/api/playback/prev", { method: "POST" }),
  seek: (position: number) =>
    apiFetch("/api/playback/seek", { method: "POST", body: JSON.stringify({ position }) }),
  setVolume: (volume: number) =>
    apiFetch("/api/playback/volume", { method: "POST", body: JSON.stringify({ volume }) }),
  toggleMute: () => apiFetch("/api/playback/mute", { method: "POST" }),
  toggleShuffle: () => apiFetch("/api/playback/shuffle", { method: "POST" }),
  cycleRepeat: () => apiFetch("/api/playback/repeat", { method: "POST" }),
  setSpeed: (speed: number) =>
    apiFetch("/api/playback/speed", { method: "POST", body: JSON.stringify({ speed }) }),
  setSleepTimer: (payload: { minutes?: number; end_of_track?: boolean; cancel?: boolean }) =>
    apiFetch("/api/playback/sleep-timer", { method: "POST", body: JSON.stringify(payload) }),

  queueAdd: (track: Track) =>
    apiFetch("/api/queue/add", { method: "POST", body: JSON.stringify({ track }) }),
  queuePlayNext: (track: Track) =>
    apiFetch("/api/queue/play-next", { method: "POST", body: JSON.stringify({ track }) }),
  queueRemove: (index: number) =>
    apiFetch("/api/queue/remove", { method: "POST", body: JSON.stringify({ index }) }),
  queueReorder: (from_index: number, to_index: number) =>
    apiFetch("/api/queue/reorder", { method: "POST", body: JSON.stringify({ from_index, to_index }) }),
  queueJump: (index: number) =>
    apiFetch("/api/queue/jump", { method: "POST", body: JSON.stringify({ index }) }),
  queueClear: () => apiFetch("/api/queue/clear", { method: "POST" }),
  saveQueueAsPlaylist: (name: string) =>
    apiFetch<{ playlist: PlaylistSummary }>("/api/queue/save-as-playlist", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  createPlaylist: (name: string, description = "") =>
    apiFetch<{ playlist: PlaylistSummary }>("/api/playlists", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  getPlaylistDetail: (id: string) =>
    apiFetch<{ playlist: PlaylistSummary; tracks: Track[] }>(`/api/playlists/${encodeURIComponent(id)}`),
  updatePlaylist: (id: string, patch: Partial<PlaylistSummary>) =>
    apiFetch<{ playlist: PlaylistSummary }>(`/api/playlists/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deletePlaylist: (id: string) =>
    apiFetch(`/api/playlists/${encodeURIComponent(id)}`, { method: "DELETE" }),
  addTracksToPlaylist: (id: string, tracks: Track[]) =>
    apiFetch<{ added: number }>(`/api/playlists/${encodeURIComponent(id)}/tracks`, {
      method: "POST",
      body: JSON.stringify({ tracks }),
    }),
  removePlaylistTrack: (id: string, position: number) =>
    apiFetch(`/api/playlists/${encodeURIComponent(id)}/tracks/${position}`, { method: "DELETE" }),
  reorderPlaylist: (id: string, from_index: number, to_index: number) =>
    apiFetch(`/api/playlists/${encodeURIComponent(id)}/reorder`, {
      method: "POST",
      body: JSON.stringify({ from_index, to_index }),
    }),
  syncPlaylist: (id: string) =>
    apiFetch<{ playlist: PlaylistSummary; tracks: Track[] }>(`/api/playlists/${encodeURIComponent(id)}/sync`, {
      method: "POST",
    }),
  importPlaylistUrl: (url: string) =>
    apiFetch<{ playlist: PlaylistSummary; tracks: Track[]; truncated?: boolean }>("/api/playlists/import", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  importPlaylistFile: (content: string, filename: string) =>
    apiFetch<{ playlist: PlaylistSummary; tracks: Track[] }>("/api/playlists/import", {
      method: "POST",
      body: JSON.stringify({ content, filename }),
    }),
  exportPlaylistUrl: (id: string, fmt: "m3u8" | "json") =>
    `/api/playlists/${encodeURIComponent(id)}/export?format=${fmt}&token=${encodeURIComponent(AUTH_TOKEN)}`,

  getRematchCandidates: (track: Track) =>
    apiFetch<{ candidates: Track[] }>("/api/tracks/rematch-candidates", {
      method: "POST",
      body: JSON.stringify({ track }),
    }),
  selectRematch: (source_key: string, track: Track) =>
    apiFetch<{ track: Track }>("/api/tracks/rematch-select", {
      method: "POST",
      body: JSON.stringify({ source_key, track }),
    }),

  toggleFavorite: (track: Track) =>
    apiFetch<{ is_favorite: boolean }>("/api/favorites/toggle", {
      method: "POST",
      body: JSON.stringify({ track }),
    }),

  getDownloads: () => apiFetch<DownloadsState>("/api/downloads"),
  startDownload: (track: Track) =>
    apiFetch("/api/downloads/start", { method: "POST", body: JSON.stringify({ track }) }),
  startBatchDownload: (tracks: Track[]) =>
    apiFetch("/api/downloads/batch", { method: "POST", body: JSON.stringify({ tracks }) }),
  cancelDownload: (track_id: string) =>
    apiFetch("/api/downloads/cancel", { method: "POST", body: JSON.stringify({ track_id }) }),
  retryDownload: (track_id: string) =>
    apiFetch("/api/downloads/retry", { method: "POST", body: JSON.stringify({ track_id }) }),
  clearDownloads: () =>
    apiFetch<{ ok: boolean; downloads?: DownloadsState }>("/api/downloads/clear", { method: "POST" }),
  openDownloadFolder: () => apiFetch("/api/downloads/open-folder", { method: "POST" }),
  showDownloadFile: (path: string) =>
    apiFetch("/api/downloads/show-file", { method: "POST", body: JSON.stringify({ path }) }),
  deleteDownloadFile: (path: string) =>
    apiFetch("/api/downloads/delete-file", { method: "POST", body: JSON.stringify({ path }) }),

  getCurrentLyrics: () => apiFetch<LyricsPayload>("/api/lyrics/current"),

  getLocalFiles: () => apiFetch<{ folders: any[]; tracks: Track[] }>("/api/local-files"),
  addLocalFolder: (path: string) =>
    apiFetch<{ folders: any[]; tracks: Track[] }>("/api/local-files/add-folder", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  removeLocalFolder: (path: string) =>
    apiFetch<{ folders: any[]; tracks: Track[] }>("/api/local-files/remove-folder", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  scanLocalFiles: () =>
    apiFetch<{ folders: any[]; tracks: Track[] }>("/api/local-files/scan", { method: "POST" }),

  updateSettings: (patch: Partial<AppSettings>) =>
    apiFetch<{ settings: AppSettings }>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  resetSettings: () =>
    apiFetch<{ settings: AppSettings }>("/api/settings/reset", { method: "POST" }),
  importSettingsJson: (jsonText: string) =>
    apiFetch<{ settings: AppSettings }>("/api/settings/import", {
      method: "POST",
      body: JSON.stringify({ json: jsonText }),
    }),

  setEq: (payload: { enabled?: boolean; preset?: string; gains?: number[] }) =>
    apiFetch<EqState>("/api/eq", { method: "POST", body: JSON.stringify(payload) }),
  saveEqPreset: (name: string, gains: number[]) =>
    apiFetch<EqState>("/api/eq/presets", { method: "POST", body: JSON.stringify({ name, gains }) }),
  deleteEqPreset: (name: string) =>
    apiFetch<EqState>(`/api/eq/presets/${encodeURIComponent(name)}`, { method: "DELETE" }),

  clearCache: (target: "audio" | "thumbs" | "search" | "all") =>
    apiFetch<{ diagnostics: Diagnostics }>("/api/cache/clear", {
      method: "POST",
      body: JSON.stringify({ target }),
    }),

  pickFolder: (initial?: string) =>
    apiFetch<{ path: string | null }>("/api/desktop/pick-folder", {
      method: "POST",
      body: JSON.stringify({ initial }),
    }),
  pickFile: () =>
    apiFetch<{ path: string | null; filename?: string; content?: string }>("/api/desktop/pick-file", {
      method: "POST",
    }),
  openConfigDir: () => apiFetch("/api/desktop/open-config-dir", { method: "POST" }),
  toggleMiniPlayer: (enabled?: boolean) =>
    apiFetch<{ mini_player: boolean }>("/api/desktop/mini-player", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  setAlwaysOnTop: (enabled: boolean) =>
    apiFetch<{ always_on_top: boolean }>("/api/desktop/always-on-top", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  openExternalUrl: (url: string) =>
    apiFetch<{ ok: boolean }>("/api/desktop/open-url", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  quitApp: () => apiFetch<{ ok: boolean }>("/api/desktop/quit", { method: "POST" }),

  checkUpdates: (force = false) =>
    apiFetch<UpdateInfo>(`/api/updates/check${force ? "?force=1" : ""}`),
  dismissUpdate: (version: string) =>
    apiFetch<{ ok: boolean; dismissed_update_version: string }>("/api/updates/dismiss", {
      method: "POST",
      body: JSON.stringify({ version }),
    }),
};
