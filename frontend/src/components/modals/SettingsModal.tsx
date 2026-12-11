import {
  Activity,
  Download,
  FolderOpen,
  Globe,
  HardDrive,
  Headphones,
  ListMusic,
  Mic2,
  Monitor,
  Palette,
  RotateCcw,
  Save,
  Search,
  Sliders,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAppStore } from "../../store/useAppStore";
import type { AppSettings, AudioDevice } from "../../types/mmp";

const EQ_LABELS = ["31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"];

const SECTIONS = [
  { id: "appearance", label: "Appearance", icon: Palette, keywords: "theme dark light oled blurple accent density scale rtl" },
  { id: "audio", label: "Audio & Playback", icon: Headphones, keywords: "device output volume boost normalization speed crossfade quality buffer radio" },
  { id: "eq", label: "10-Band Equalizer", icon: Sliders, keywords: "eq bass treble vocal rock preset custom" },
  { id: "search", label: "Search & Sources", icon: Search, keywords: "youtube music soundcloud deduplicate shorts live suggestions" },
  { id: "playlists", label: "Playlists & Imports", icon: ListMusic, keywords: "spotify deezer apple match studio sync client id secret" },
  { id: "downloads", label: "Downloads & Cache", icon: HardDrive, keywords: "folder mp3 m4a flac opus wav bitrate template lyrics cache" },
  { id: "desktop", label: "Desktop & Work Mode", icon: Monitor, keywords: "tray minimize boss key media keys low power always on top" },
  { id: "lyrics", label: "Lyrics", icon: Mic2, keywords: "karaoke scroll font size timestamps offset" },
  { id: "network", label: "Network & Advanced", icon: Globe, keywords: "proxy timeout retries cookies browser" },
  { id: "diagnostics", label: "Diagnostics & Backup", icon: Activity, keywords: "ram memory export import reset config" },
];

function Toggle({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (val: boolean) => void;
}) {
  return (
    <label className="flex items-center justify-between gap-4 rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 cursor-pointer hover:bg-[var(--bg-hover)] transition-colors">
      <div className="min-w-0">
        <div className="text-sm font-medium text-[var(--text-primary)]">{label}</div>
        {hint ? <div className="text-xs text-[var(--text-muted)]">{hint}</div> : null}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer ${
          checked ? "bg-[var(--success)]" : "bg-[var(--text-muted)]/40"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </button>
    </label>
  );
}

function SelectRow<T extends string | number>({
  label,
  hint,
  value,
  options,
  onChange,
}: {
  label: string;
  hint?: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (val: T) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-xl bg-[var(--bg-sidebar)] px-4 py-3">
      <div className="min-w-0">
        <div className="text-sm font-medium text-[var(--text-primary)]">{label}</div>
        {hint ? <div className="text-xs text-[var(--text-muted)]">{hint}</div> : null}
      </div>
      <select
        value={String(value)}
        onChange={(e) => {
          const found = options.find((o) => String(o.value) === e.target.value);
          if (found) onChange(found.value);
        }}
        className="rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)] focus:ring-[var(--accent)]"
      >
        {options.map((o) => (
          <option key={String(o.value)} value={String(o.value)}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

export function SettingsModal() {
  const open = useAppStore((s) => s.settingsOpen);
  const section = useAppStore((s) => s.settingsSection);
  const setOpen = useAppStore((s) => s.setSettingsOpen);
  const settings = useAppStore((s) => s.settings);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const eq = useAppStore((s) => s.eq);
  const diagnostics = useAppStore((s) => s.diagnostics);
  const refreshDiagnostics = useAppStore((s) => s.refreshDiagnostics);
  const addToast = useAppStore((s) => s.addToast);

  const [filter, setFilter] = useState("");
  const [devices, setDevices] = useState<AudioDevice[]>([]);
  const [newPresetName, setNewPresetName] = useState("");
  const [localGains, setLocalGains] = useState<number[]>([0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);

  useEffect(() => {
    if (!open) return;
    refreshDiagnostics();
    api.getAudioDevices().then((res) => setDevices(res.devices || [])).catch(() => {});
  }, [open, refreshDiagnostics]);

  useEffect(() => {
    if (eq?.gains) setLocalGains(eq.gains);
  }, [eq]);

  if (!open || !settings) return null;

  const set = (patch: Partial<AppSettings>) => updateSettings(patch).catch(() => {});

  const visibleSections = filter.trim()
    ? SECTIONS.filter(
        (s) =>
          s.label.toLowerCase().includes(filter.toLowerCase()) ||
          s.keywords.toLowerCase().includes(filter.toLowerCase())
      )
    : SECTIONS;

  return (
    <div className="fixed inset-0 z-50 flex bg-[var(--bg-stage)] select-none">
      {/* Left Navigation */}
      <div className="flex w-64 shrink-0 flex-col bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] p-4">
        <div className="mb-3 flex items-center gap-2 rounded-lg bg-[var(--bg-input)] px-2.5 py-1.5 ring-1 ring-[var(--border-subtle)]">
          <Search className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search settings..."
            className="w-full bg-transparent text-xs text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
        </div>

        <div className="px-2 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
          App Settings
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto">
          {visibleSections.map((sec) => {
            const Icon = sec.icon;
            const active = section === sec.id;
            return (
              <button
                key={sec.id}
                type="button"
                onClick={() => setOpen(true, sec.id)}
                className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors cursor-pointer ${
                  active
                    ? "bg-[var(--bg-active)] text-[var(--text-primary)] font-semibold"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{sec.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="pt-3 border-t border-[var(--border-subtle)] text-[11px] text-[var(--text-muted)] px-2">
          Magic Music Player v{diagnostics?.version || "1.0.0"}
        </div>
      </div>

      {/* Right Content */}
      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex items-center justify-between px-8 py-4 border-b border-[var(--border-subtle)]">
          <h2 className="text-lg font-bold text-[var(--text-primary)]">
            {SECTIONS.find((s) => s.id === section)?.label || "Settings"}
          </h2>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="flex flex-col items-center gap-0.5 rounded-xl p-2 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-5 w-5" />
            <span className="text-[10px] font-bold">ESC</span>
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-8 py-6">
          <div className="mx-auto max-w-2xl space-y-3">
            {section === "appearance" ? (
              <>
                <SelectRow
                  label="Theme"
                  hint="Discord-inspired color palettes"
                  value={settings.theme}
                  options={[
                    { value: "discord_dark", label: "Discord Dark" },
                    { value: "midnight_oled", label: "Midnight OLED" },
                    { value: "graphite", label: "Graphite" },
                    { value: "light", label: "Light" },
                  ]}
                  onChange={(theme) => set({ theme })}
                />

                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 space-y-2.5">
                  <div className="text-sm font-medium text-[var(--text-primary)]">Accent Color</div>
                  <div className="flex flex-wrap items-center gap-2">
                    {[
                      { id: "blurple", color: "#5865f2", label: "Blurple" },
                      { id: "refined_blue", color: "#3a76ad", label: "Blue" },
                      { id: "violet", color: "#7557c9", label: "Violet" },
                      { id: "teal", color: "#258f7d", label: "Teal" },
                      { id: "emerald", color: "#23a559", label: "Emerald" },
                      { id: "rose", color: "#da3760", label: "Rose" },
                      { id: "amber", color: "#d99226", label: "Amber" },
                    ].map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => set({ accent_color: a.id })}
                        className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer ${
                          settings.accent_color === a.id
                            ? "ring-2 ring-white bg-[var(--bg-rail)] text-white"
                            : "bg-[var(--bg-rail)] text-[var(--text-secondary)]"
                        }`}
                      >
                        <span className="h-3 w-3 rounded-full" style={{ backgroundColor: a.color }} />
                        {a.label}
                      </button>
                    ))}
                    <label className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-rail)] px-2.5 py-1 text-xs cursor-pointer">
                      <span>Custom</span>
                      <input
                        type="color"
                        value={settings.accent_color.startsWith("#") ? settings.accent_color : "#5865f2"}
                        onChange={(e) => set({ accent_color: e.target.value })}
                        className="h-5 w-6 cursor-pointer border-0 bg-transparent"
                      />
                    </label>
                  </div>
                </div>

                <SelectRow
                  label="Row Density"
                  hint="Compact shows more songs on screen at once"
                  value={settings.ui_density}
                  options={[
                    { value: "cozy", label: "Cozy" },
                    { value: "compact", label: "Compact" },
                  ]}
                  onChange={(ui_density) => set({ ui_density })}
                />

                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">
                      UI Scale ({Math.round(settings.ui_scale * 100)}%)
                    </div>
                    <div className="text-xs text-[var(--text-muted)]">Zoom interface between 85% and 125%</div>
                  </div>
                  <input
                    type="range"
                    min={0.85}
                    max={1.25}
                    step={0.05}
                    value={settings.ui_scale}
                    onChange={(e) => set({ ui_scale: Number(e.target.value) })}
                    className="discord-range w-40"
                  />
                </div>

                <SelectRow
                  label="Text Direction (Arabic / English)"
                  value={settings.rtl_mode}
                  options={[
                    { value: "auto", label: "Auto (per track)" },
                    { value: "ltr", label: "Left-to-Right" },
                    { value: "rtl", label: "Right-to-Left" },
                  ]}
                  onChange={(rtl_mode) => set({ rtl_mode })}
                />

                <Toggle
                  label="Show Album Thumbnails"
                  hint="Disable for minimal RAM & zero image network usage"
                  checked={settings.show_thumbnails}
                  onChange={(show_thumbnails) => set({ show_thumbnails })}
                />
                <Toggle
                  label="Reduced Motion"
                  hint="Disable animations and smooth transitions"
                  checked={settings.reduced_motion}
                  onChange={(reduced_motion) => set({ reduced_motion })}
                />
              </>
            ) : null}

            {section === "audio" ? (
              <>
                <SelectRow
                  label="Audio Output Device"
                  hint="Route music to speakers, headphones, or DAC"
                  value={settings.audio_device}
                  options={
                    devices.length > 0
                      ? devices.map((d) => ({ value: d.name, label: d.description }))
                      : [{ value: "auto", label: "Default System Output" }]
                  }
                  onChange={(audio_device) => set({ audio_device })}
                />
                <SelectRow
                  label="Streaming Audio Quality"
                  hint="Lower bitrates save office bandwidth"
                  value={settings.stream_quality}
                  options={[
                    { value: "best", label: "Best Available (Opus / M4A)" },
                    { value: "high", label: "High (<=192 kbps)" },
                    { value: "medium", label: "Balanced (<=128 kbps)" },
                    { value: "saver", label: "Data Saver (<=96 kbps)" },
                  ]}
                  onChange={(stream_quality) => set({ stream_quality })}
                />
                <SelectRow
                  label="Max Volume Limit (Gain Boost)"
                  hint="Boost quiet videos up to 130%"
                  value={settings.max_volume}
                  options={[
                    { value: 100, label: "100% (Standard)" },
                    { value: 115, label: "115% (+Boost)" },
                    { value: 130, label: "130% (Max Boost)" },
                  ]}
                  onChange={(max_volume) => set({ max_volume })}
                />
                <SelectRow
                  label="Volume Keyboard Step"
                  value={settings.volume_step}
                  options={[
                    { value: 2, label: "2%" },
                    { value: 5, label: "5%" },
                    { value: 10, label: "10%" },
                  ]}
                  onChange={(volume_step) => set({ volume_step })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">
                      Soft Fade-In Transition ({settings.crossfade_seconds}s)
                    </div>
                    <div className="text-xs text-[var(--text-muted)]">Smooth volume ramp when starting new tracks</div>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={8}
                    step={0.5}
                    value={settings.crossfade_seconds}
                    onChange={(e) => set({ crossfade_seconds: Number(e.target.value) })}
                    className="discord-range w-36"
                  />
                </div>
                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">
                      Buffer Readahead ({settings.readahead_seconds}s)
                    </div>
                    <div className="text-xs text-[var(--text-muted)]">Pre-buffer audio ahead on unstable networks</div>
                  </div>
                  <input
                    type="range"
                    min={15}
                    max={120}
                    step={5}
                    value={settings.readahead_seconds}
                    onChange={(e) => set({ readahead_seconds: Number(e.target.value) })}
                    className="discord-range w-36"
                  />
                </div>
                <Toggle
                  label="Dynamic Volume Normalization"
                  hint="Keep loudness consistent across tracks"
                  checked={settings.volume_normalization}
                  onChange={(volume_normalization) => set({ volume_normalization })}
                />
                <Toggle
                  label="Preserve Pitch on Speed Change"
                  checked={settings.pitch_correction}
                  onChange={(pitch_correction) => set({ pitch_correction })}
                />
                <Toggle
                  label="Endless Auto-Radio"
                  hint="Automatically play similar songs when queue ends"
                  checked={settings.auto_radio}
                  onChange={(auto_radio) => set({ auto_radio })}
                />
                <Toggle
                  label="Restore Queue & Position on Launch"
                  checked={settings.restore_session}
                  onChange={(restore_session) => set({ restore_session })}
                />
              </>
            ) : null}

            {section === "eq" && eq ? (
              <div className="space-y-4">
                <Toggle
                  label="Enable 10-Band Equalizer"
                  checked={eq.enabled}
                  onChange={(enabled) => api.setEq({ enabled }).catch(() => {})}
                />

                <div className="rounded-xl bg-[var(--bg-sidebar)] p-4 space-y-4">
                  <div className="flex flex-wrap items-center gap-2">
                    {Object.keys(eq.builtin_presets).map((name) => (
                      <button
                        key={name}
                        type="button"
                        onClick={() => api.setEq({ preset: name }).catch(() => {})}
                        className={`rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer ${
                          eq.preset === name
                            ? "bg-[var(--accent)] text-white"
                            : "bg-[var(--bg-rail)] text-[var(--text-secondary)] hover:text-white"
                        }`}
                      >
                        {name}
                      </button>
                    ))}
                    {Object.keys(eq.custom_presets || {}).map((name) => (
                      <div key={name} className="flex items-center rounded-lg bg-[var(--bg-rail)] overflow-hidden">
                        <button
                          type="button"
                          onClick={() => api.setEq({ preset: name }).catch(() => {})}
                          className={`px-3 py-1.5 text-xs font-semibold cursor-pointer ${
                            eq.preset === name ? "bg-[var(--accent)] text-white" : "text-[var(--text-secondary)]"
                          }`}
                        >
                          {name}
                        </button>
                        <button
                          type="button"
                          title="Delete Preset"
                          onClick={() => api.deleteEqPreset(name).catch(() => {})}
                          className="px-1.5 py-1.5 text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    ))}
                  </div>

                  {/* 10 Sliders */}
                  <div className="grid grid-cols-10 gap-2 pt-2">
                    {EQ_LABELS.map((freq, idx) => {
                      const val = localGains[idx] ?? 0;
                      return (
                        <div key={freq} className="flex flex-col items-center gap-2">
                          <span className="text-[11px] tabular-nums text-[var(--text-secondary)]">
                            {val > 0 ? `+${val}` : val}
                          </span>
                          <input
                            type="range"
                            min={-12}
                            max={12}
                            step={0.5}
                            value={val}
                            onChange={(e) => {
                              const next = [...localGains];
                              next[idx] = Number(e.target.value);
                              setLocalGains(next);
                            }}
                            onMouseUp={() => api.setEq({ gains: localGains }).catch(() => {})}
                            onTouchEnd={() => api.setEq({ gains: localGains }).catch(() => {})}
                            style={{ writingMode: "vertical-lr", direction: "rtl" }}
                            className="h-32 w-4 accent-[var(--accent)] cursor-pointer"
                          />
                          <span className="text-[10px] font-semibold text-[var(--text-muted)]">{freq}</span>
                        </div>
                      );
                    })}
                  </div>

                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (!newPresetName.trim()) return;
                      await api.saveEqPreset(newPresetName.trim(), localGains);
                      setNewPresetName("");
                      addToast("Saved custom EQ preset", "success");
                    }}
                    className="flex items-center gap-2 pt-2 border-t border-[var(--border-subtle)]"
                  >
                    <input
                      type="text"
                      value={newPresetName}
                      onChange={(e) => setNewPresetName(e.target.value)}
                      placeholder="New custom preset name..."
                      className="flex-1 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                    />
                    <button
                      type="submit"
                      className="flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                    >
                      <Save className="h-3.5 w-3.5" /> Save Preset
                    </button>
                  </form>
                </div>
              </div>
            ) : null}

            {section === "search" ? (
              <>
                <Toggle
                  label="Search YouTube Music"
                  hint="Clean song results & square album art"
                  checked={settings.enable_yt_music}
                  onChange={(enable_yt_music) => set({ enable_yt_music })}
                />
                <Toggle
                  label="Search YouTube"
                  hint="Full catalog of videos, covers & mixes"
                  checked={settings.enable_youtube}
                  onChange={(enable_youtube) => set({ enable_youtube })}
                />
                <Toggle
                  label="Search SoundCloud"
                  hint="Independent tracks, remixes & DJ sets (Go+ previews filtered)"
                  checked={settings.enable_soundcloud}
                  onChange={(enable_soundcloud) => set({ enable_soundcloud })}
                />
                <SelectRow
                  label="Default Search Filter"
                  value={settings.default_search_source}
                  options={[
                    { value: "all", label: "All Sources" },
                    { value: "ytmusic", label: "YouTube Music Only" },
                    { value: "youtube", label: "YouTube Only" },
                    { value: "soundcloud", label: "SoundCloud Only" },
                  ]}
                  onChange={(default_search_source) => set({ default_search_source })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">
                      Results Per Source ({settings.search_results_per_source})
                    </div>
                  </div>
                  <input
                    type="range"
                    min={5}
                    max={25}
                    step={1}
                    value={settings.search_results_per_source}
                    onChange={(e) => set({ search_results_per_source: Number(e.target.value) })}
                    className="discord-range w-36"
                  />
                </div>
                <Toggle
                  label="Smart Deduplication"
                  hint="Merge duplicate copies across YT / YT Music / SoundCloud"
                  checked={settings.search_deduplicate}
                  onChange={(search_deduplicate) => set({ search_deduplicate })}
                />
                <Toggle
                  label="Exclude YouTube Shorts (< 62s)"
                  checked={settings.search_exclude_shorts}
                  onChange={(search_exclude_shorts) => set({ search_exclude_shorts })}
                />
                <Toggle
                  label="Exclude Livestreams"
                  checked={settings.search_exclude_live}
                  onChange={(search_exclude_live) => set({ search_exclude_live })}
                />
                <Toggle
                  label="Real-time Search Suggestions"
                  checked={settings.search_suggestions}
                  onChange={(search_suggestions) => set({ search_suggestions })}
                />
                <Toggle
                  label="Quick Play First Result on Enter"
                  checked={settings.quick_play_on_enter}
                  onChange={(quick_play_on_enter) => set({ quick_play_on_enter })}
                />
              </>
            ) : null}

            {section === "playlists" ? (
              <>
                <SelectRow
                  label="Ad-Free Match Strategy (Spotify / Deezer / Apple)"
                  hint="Preferred audio provider when playing imported playlists"
                  value={settings.playlist_match_strategy}
                  options={[
                    { value: "ytmusic_first", label: "YouTube Music First (Recommended)" },
                    { value: "youtube_first", label: "YouTube First" },
                    { value: "soundcloud_first", label: "SoundCloud First" },
                    { value: "best_match", label: "Best Duration & Title Score" },
                  ]}
                  onChange={(playlist_match_strategy) => set({ playlist_match_strategy })}
                />
                <Toggle
                  label="Prefer Studio Audio Versions"
                  hint="Penalize live recordings, karaoke, nightcore & slowed remixes"
                  checked={settings.playlist_prefer_studio}
                  onChange={(playlist_prefer_studio) => set({ playlist_prefer_studio })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] p-4 space-y-3">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">
                      Optional Spotify API Credentials (for 100+ track playlists)
                    </div>
                    <div className="text-xs text-[var(--text-muted)]">
                      Public Spotify links work automatically with zero login. Add a free Spotify Developer App Client ID & Secret only if you import huge playlists over 100 tracks.
                    </div>
                  </div>
                  <input
                    type="text"
                    value={settings.spotify_client_id}
                    onChange={(e) => set({ spotify_client_id: e.target.value })}
                    placeholder="Spotify Client ID (optional)"
                    className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-2 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                  />
                  <input
                    type="password"
                    value={settings.spotify_client_secret}
                    onChange={(e) => set({ spotify_client_secret: e.target.value })}
                    placeholder="Spotify Client Secret (optional)"
                    className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-2 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                  />
                </div>
              </>
            ) : null}

            {section === "downloads" ? (
              <>
                <div className="rounded-xl bg-[var(--bg-sidebar)] p-4 space-y-2">
                  <div className="text-sm font-medium text-[var(--text-primary)]">Download Folder</div>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={settings.download_dir}
                      onChange={(e) => set({ download_dir: e.target.value })}
                      className="flex-1 rounded-lg bg-[var(--bg-input)] px-3 py-2 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        const res = await api.pickFolder(settings.download_dir);
                        if (res.path) set({ download_dir: res.path });
                      }}
                      className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-rail)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--accent)] cursor-pointer"
                    >
                      <FolderOpen className="h-3.5 w-3.5" /> Browse
                    </button>
                  </div>
                </div>
                <SelectRow
                  label="Audio Format"
                  value={settings.audio_format}
                  options={[
                    { value: "mp3", label: "MP3 (Universal)" },
                    { value: "m4a", label: "M4A / AAC" },
                    { value: "opus", label: "Opus (Compact)" },
                    { value: "flac", label: "FLAC (Lossless Container)" },
                    { value: "wav", label: "WAV (Uncompressed)" },
                  ]}
                  onChange={(audio_format) => set({ audio_format })}
                />
                <SelectRow
                  label="Audio Bitrate"
                  value={settings.audio_quality_kbps}
                  options={[
                    { value: 128, label: "128 kbps" },
                    { value: 192, label: "192 kbps" },
                    { value: 256, label: "256 kbps" },
                    { value: 320, label: "320 kbps" },
                  ]}
                  onChange={(audio_quality_kbps) => set({ audio_quality_kbps })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[var(--text-primary)]">Filename Template</div>
                    <div className="text-xs text-[var(--text-muted)]">Tokens: {"{artist}"}, {"{title}"}, {"{source}"}, {"{id}"}</div>
                  </div>
                  <input
                    type="text"
                    value={settings.download_filename_template}
                    onChange={(e) => set({ download_filename_template: e.target.value })}
                    className="w-48 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                  />
                </div>
                <SelectRow
                  label="Concurrent Downloads"
                  value={settings.max_concurrent_downloads}
                  options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: `${n} simultaneous` }))}
                  onChange={(max_concurrent_downloads) => set({ max_concurrent_downloads })}
                />
                <Toggle
                  label="Embed ID3 Metadata & Album Art"
                  checked={settings.embed_metadata && settings.embed_thumbnail}
                  onChange={(v) => set({ embed_metadata: v, embed_thumbnail: v })}
                />
                <Toggle
                  label="Save Synced .LRC Lyrics Alongside Downloads"
                  checked={settings.download_lrc_lyrics}
                  onChange={(download_lrc_lyrics) => set({ download_lrc_lyrics })}
                />
                <Toggle
                  label="Cache Streamed Tracks on Disk"
                  hint="Instant 0ms replay & offline playback"
                  checked={settings.enable_stream_cache}
                  onChange={(enable_stream_cache) => set({ enable_stream_cache })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm font-medium text-[var(--text-primary)]">
                        Cache Limit ({settings.cache_max_mb} MB)
                      </div>
                      <div className="text-xs text-[var(--text-muted)]">
                        Used: {diagnostics?.audio_cache_mb ?? 0} MB audio · {diagnostics?.thumb_cache_mb ?? 0} MB thumbnails
                      </div>
                    </div>
                    <input
                      type="range"
                      min={128}
                      max={10240}
                      step={128}
                      value={settings.cache_max_mb}
                      onChange={(e) => set({ cache_max_mb: Number(e.target.value) })}
                      className="discord-range w-36"
                    />
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {(["audio", "thumbs", "search", "all"] as const).map((target) => (
                      <button
                        key={target}
                        type="button"
                        onClick={async () => {
                          await api.clearCache(target);
                          await refreshDiagnostics();
                        }}
                        className="rounded-lg bg-[var(--bg-rail)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                      >
                        Clear {target} cache
                      </button>
                    ))}
                  </div>
                </div>
              </>
            ) : null}

            {section === "desktop" ? (
              <>
                <Toggle
                  label="Close Window to System Tray"
                  hint="Keep music playing in background when clicking X"
                  checked={settings.close_to_tray}
                  onChange={(close_to_tray) => set({ close_to_tray })}
                />
                <Toggle
                  label="Minimize to System Tray"
                  checked={settings.minimize_to_tray}
                  onChange={(minimize_to_tray) => set({ minimize_to_tray })}
                />
                <Toggle
                  label="Always on Top"
                  checked={settings.always_on_top}
                  onChange={(always_on_top) => set({ always_on_top })}
                />
                <Toggle
                  label="Global Hardware Media Keys"
                  hint="Play/Pause, Next, Previous, Stop keys work while using other apps"
                  checked={settings.global_media_keys}
                  onChange={(global_media_keys) => set({ global_media_keys })}
                />
                <Toggle
                  label="Work Mode Boss Key (Instant Hide & Pause)"
                  hint={`Press ${settings.boss_key_shortcut} anywhere to pause and hide to tray`}
                  checked={settings.boss_key_enabled}
                  onChange={(boss_key_enabled) => set({ boss_key_enabled })}
                />
                <div className="rounded-xl bg-[var(--bg-sidebar)] px-4 py-3 flex items-center justify-between gap-4">
                  <div className="text-sm font-medium text-[var(--text-primary)]">Boss Key Shortcut</div>
                  <input
                    type="text"
                    value={settings.boss_key_shortcut}
                    onChange={(e) => set({ boss_key_shortcut: e.target.value })}
                    className="w-40 rounded-lg bg-[var(--bg-input)] px-3 py-1.5 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                  />
                </div>
                <Toggle
                  label="Low-Power Mode (Work Laptop)"
                  hint="Reduces UI refresh rate and disables animations for minimal CPU & battery"
                  checked={settings.low_power_mode}
                  onChange={(low_power_mode) => set({ low_power_mode })}
                />
              </>
            ) : null}

            {section === "lyrics" ? (
              <>
                <Toggle
                  label="Auto-Scroll Synced Lyrics"
                  checked={settings.auto_karaoke_scroll}
                  onChange={(auto_karaoke_scroll) => set({ auto_karaoke_scroll })}
                />
                <Toggle
                  label="Show Lyric Timestamps"
                  checked={settings.lyrics_show_timestamps}
                  onChange={(lyrics_show_timestamps) => set({ lyrics_show_timestamps })}
                />
                <SelectRow
                  label="Lyrics Font Size"
                  value={settings.lyrics_font_size}
                  options={[
                    { value: "sm", label: "Small" },
                    { value: "md", label: "Medium" },
                    { value: "lg", label: "Large" },
                    { value: "xl", label: "Extra Large" },
                  ]}
                  onChange={(lyrics_font_size) => set({ lyrics_font_size })}
                />
              </>
            ) : null}

            {section === "network" ? (
              <>
                <div className="rounded-xl bg-[var(--bg-sidebar)] p-4 space-y-2">
                  <div className="text-sm font-medium text-[var(--text-primary)]">HTTP / SOCKS5 Proxy URL</div>
                  <div className="text-xs text-[var(--text-muted)]">
                    Useful on corporate networks (e.g. http://127.0.0.1:8080 or socks5://127.0.0.1:1080)
                  </div>
                  <input
                    type="text"
                    value={settings.proxy_url}
                    onChange={(e) => set({ proxy_url: e.target.value })}
                    placeholder="Leave empty for direct connection"
                    className="w-full rounded-lg bg-[var(--bg-input)] px-3 py-2 text-xs text-[var(--text-primary)] outline-none ring-1 ring-[var(--border-subtle)]"
                  />
                </div>
                <SelectRow
                  label="Network Request Timeout"
                  value={settings.request_timeout_sec}
                  options={[8, 12, 18, 25, 30].map((s) => ({ value: s, label: `${s} seconds` }))}
                  onChange={(request_timeout_sec) => set({ request_timeout_sec })}
                />
                <SelectRow
                  label="Stream Drop Auto-Retries"
                  value={settings.stream_retries}
                  options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: `${n} retries` }))}
                  onChange={(stream_retries) => set({ stream_retries })}
                />
                <SelectRow
                  label="Browser Cookies (for age-restricted streams)"
                  value={settings.cookies_from_browser}
                  options={[
                    { value: "none", label: "Disabled" },
                    { value: "edge", label: "Microsoft Edge" },
                    { value: "chrome", label: "Google Chrome" },
                    { value: "brave", label: "Brave" },
                    { value: "firefox", label: "Firefox" },
                  ]}
                  onChange={(cookies_from_browser) => set({ cookies_from_browser })}
                />
              </>
            ) : null}

            {section === "diagnostics" ? (
              <div className="space-y-4">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  <div className="rounded-xl bg-[var(--bg-sidebar)] p-3">
                    <div className="text-xs text-[var(--text-muted)]">Backend RAM</div>
                    <div className="text-lg font-bold text-[var(--text-primary)]">
                      {diagnostics?.ram_mb ?? "--"} MB
                    </div>
                  </div>
                  <div className="rounded-xl bg-[var(--bg-sidebar)] p-3">
                    <div className="text-xs text-[var(--text-muted)]">Audio Cache</div>
                    <div className="text-lg font-bold text-[var(--text-primary)]">
                      {diagnostics?.audio_cache_mb ?? 0} MB
                    </div>
                  </div>
                  <div className="rounded-xl bg-[var(--bg-sidebar)] p-3">
                    <div className="text-xs text-[var(--text-muted)]">Saved Library</div>
                    <div className="text-lg font-bold text-[var(--text-primary)]">
                      {diagnostics?.library?.tracks ?? 0} tracks · {diagnostics?.library?.playlists ?? 0} playlists
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => api.openConfigDir().catch(() => {})}
                    className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <FolderOpen className="h-3.5 w-3.5" /> Open Data Folder
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      const blob = new Blob([JSON.stringify(settings, null, 2)], { type: "application/json" });
                      const a = document.createElement("a");
                      a.href = URL.createObjectURL(blob);
                      a.download = "mmp-settings.json";
                      a.click();
                    }}
                    className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <Download className="h-3.5 w-3.5" /> Export Settings JSON
                  </button>

                  <button
                    type="button"
                    onClick={async () => {
                      const res = await api.pickFile();
                      if (res?.content) {
                        await api.importSettingsJson(res.content);
                        addToast("Imported settings successfully", "success");
                      }
                    }}
                    className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-sidebar)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <Upload className="h-3.5 w-3.5" /> Import Settings JSON
                  </button>

                  <button
                    type="button"
                    onClick={async () => {
                      await api.resetSettings();
                      addToast("Settings reset to defaults", "info");
                    }}
                    className="flex items-center gap-1.5 rounded-lg bg-[var(--danger)]/15 px-3 py-2 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                  >
                    <RotateCcw className="h-3.5 w-3.5" /> Reset to Defaults
                  </button>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
