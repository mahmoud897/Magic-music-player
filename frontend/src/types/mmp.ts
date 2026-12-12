export interface Track {
  id: string;
  title: string;
  artist: string;
  duration: number | null;
  duration_label: string;
  source: string;
  webpage_url: string;
  thumbnail_url?: string | null;
  album?: string | null;
  views?: number | null;
  is_preview?: boolean;
  external_id?: string | null;
}

export interface PlaylistSummary {
  id: string;
  name: string;
  description: string;
  cover_url?: string | null;
  source_platform: string;
  source_url?: string | null;
  pinned: boolean;
  auto_sync: boolean;
  created_at: number;
  updated_at: number;
  last_synced_at?: number | null;
  track_count: number;
  total_duration: number;
}

export interface SleepTimerState {
  active: boolean;
  end_of_track: boolean;
  minutes: number | null;
  remaining_seconds: number;
}

export interface PlaybackState {
  track: Track | null;
  status: "idle" | "resolving" | "loading" | "playing" | "paused" | "error";
  paused: boolean;
  position: number;
  duration: number;
  volume: number;
  muted: boolean;
  repeat: "off" | "all" | "one";
  shuffle: boolean;
  speed: number;
  is_favorite: boolean;
  playing_offline?: boolean;
  sleep_timer: SleepTimerState;
}

export interface QueueState {
  tracks: Track[];
  current_index: number;
  repeat: "off" | "all" | "one";
  shuffle: boolean;
}

export interface DownloadTask {
  track: Track;
  status: "queued" | "downloading" | "processing" | "completed" | "failed" | "cancelled";
  percent: number;
  speed: string;
  eta: string;
  filename: string;
  result_path?: string | null;
  error?: string | null;
}

export interface DownloadedFile {
  name: string;
  stem: string;
  path: string;
  size_mb: number;
  modified_at: number;
  ext: string;
}

export interface DownloadsState {
  tasks: DownloadTask[];
  files: DownloadedFile[];
  download_dir: string;
  downloaded_ids?: string[];
}

export interface LyricLine {
  timestamp: number;
  text: string;
}

export interface LyricsPayload {
  track_id: string | null;
  synced: LyricLine[];
  plain: string | null;
}

export interface EqState {
  enabled: boolean;
  preset: string;
  gains: number[];
  builtin_presets: Record<string, number[]>;
  custom_presets: Record<string, number[]>;
}

export interface LocalFolder {
  path: string;
  enabled: boolean;
  last_scanned_at?: number | null;
}

export interface AppSettings {
  download_dir: string;
  theme: "discord_dark" | "midnight_oled" | "graphite" | "light";
  accent_color: string;
  ui_density: "cozy" | "compact";
  ui_scale: number;
  rtl_mode: "auto" | "ltr" | "rtl";
  reduced_motion: boolean;
  show_thumbnails: boolean;
  show_visualizer: boolean;
  sidebar_collapsed: boolean;

  audio_device: string;
  volume_normalization: boolean;
  max_volume: number;
  volume_step: number;
  playback_speed: number;
  pitch_correction: boolean;
  crossfade_seconds: number;
  stream_quality: "best" | "high" | "medium" | "saver";
  readahead_seconds: number;
  auto_radio: boolean;
  restore_session: boolean;
  autoplay_on_launch: boolean;
  eq_enabled: boolean;
  eq_preset: string;
  eq_gains: number[];

  enable_youtube: boolean;
  enable_yt_music: boolean;
  enable_soundcloud: boolean;
  search_results_per_source: number;
  default_search_source: "all" | "ytmusic" | "youtube" | "soundcloud";
  search_deduplicate: boolean;
  search_exclude_shorts: boolean;
  search_exclude_live: boolean;
  search_suggestions: boolean;
  quick_play_on_enter: boolean;
  max_recent_searches: number;

  playlist_match_strategy: "ytmusic_first" | "youtube_first" | "soundcloud_first" | "best_match";
  playlist_prefer_studio: boolean;
  playlist_auto_sync: "manual" | "on_launch";
  spotify_client_id: string;
  spotify_client_secret: string;

  audio_format: "mp3" | "m4a" | "opus" | "flac" | "wav";
  audio_quality_kbps: number;
  download_filename_template: string;
  embed_metadata: boolean;
  embed_thumbnail: boolean;
  download_lrc_lyrics: boolean;
  max_concurrent_downloads: number;
  enable_stream_cache: boolean;
  cache_max_mb: number;

  close_to_tray: boolean;
  minimize_to_tray: boolean;
  start_minimized: boolean;
  always_on_top: boolean;
  global_media_keys: boolean;
  boss_key_enabled: boolean;
  boss_key_shortcut: string;
  low_power_mode: boolean;
  confirm_clear_queue: boolean;
  notifications_enabled: boolean;

  auto_karaoke_scroll: boolean;
  lyrics_font_size: "sm" | "md" | "lg" | "xl";
  lyrics_show_timestamps: boolean;
  lyrics_offset_ms: number;

  proxy_url: string;
  request_timeout_sec: number;
  stream_retries: number;
  cookies_from_browser: "none" | "chrome" | "edge" | "firefox" | "brave";
  check_updates_on_launch: boolean;
  dismissed_update_version: string;
}

export interface UpdateInfo {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_name: string;
  release_notes: string;
  release_url: string;
  download_url: string;
  published_at: string;
  checked_at: number;
  error?: string | null;
}

export interface ProviderStatus {
  generation: number;
  provider: string;
  state: "done" | "failed" | "loading";
  duration_ms: number;
  count: number;
  error?: string | null;
}

export interface Diagnostics {
  version: string;
  ram_mb: number;
  audio_cache_mb: number;
  audio_cache_limit_mb: number;
  thumb_cache_mb: number;
  config_dir: string;
  download_dir: string;
  library: {
    tracks: number;
    favorites: number;
    playlists: number;
    history: number;
    resolved_sources: number;
  };
}

export interface AudioDevice {
  name: string;
  description: string;
}

export type ActiveRoute =
  | { view: "home" }
  | { view: "search" }
  | { view: "library"; tab?: "favorites" | "recent" | "most_played" }
  | { view: "downloads" }
  | { view: "local" }
  | { view: "playlist"; playlistId: string };
