# Magic Music Player MMP v1.0.0

Lightweight Discord-inspired desktop music search, streaming, playlist, and download app built with React + TypeScript + Tailwind inside Windows Edge WebView2 (`pywebview`), powered by `libmpv`, `yt-dlp`, Tornado, and SQLite.

## Key Features

- **Discord-Style UX & Themes**: 4-region layout (Icon Rail, Channel/Playlist Sidebar, Virtualized Main Stage, Queue/Lyrics Drawer) with Discord Dark, Midnight OLED, Graphite, and Light themes, custom accent colors, Cozy/Compact density, UI zoom, and native English/Arabic RTL support.
- **Ad-Free Multi-Platform Playlists**: Paste public playlist or album links from **Spotify, YouTube, YouTube Music, SoundCloud, Deezer, or Apple Music** (or `.m3u8`/`.json` files) and listen ad-free via smart stream matching and a 1-click "Change Audio Match" picker.
- **Upgraded Fast Search**: Direct YouTube Music InnerTube, YouTube InnerTube, and SoundCloud API v2 search with instant autocomplete, recent history, source/duration/type filters, Go+ preview filtering, smart deduplication, and `yt-dlp` fallback.
- **Work-Ready Controls & 50+ Settings**: System tray minimize/close, hardware Media Keys, Boss Key (`Ctrl+Shift+M`), Low-Power Mode, Audio Output Device switcher, 10-Band EQ with custom user presets, playback speed, proxy support, local music folder scanner, and `Ctrl+K` Quick Switcher.

## Setup & Development

Requirements:
- Python 3.10+ (or local `tools/python`)
- Node.js 18+ (for building `frontend/`)
- `ffmpeg` and `libmpv` (bundled in `tools/ffmpeg` and `tools/mpv`)

Build frontend:

```powershell
Push-Location frontend
npm install
npm run build
Pop-Location
```

Run desktop app:

```powershell
.\tools\python\python.exe run.py
```

Run in headless web mode (browser dev/testing):

```powershell
.\tools\python\python.exe run.py --web
```

Run tests:

```powershell
.\tools\python\python.exe -m pytest -p no:cacheprovider -q
```

Build standalone Windows `.exe` package:

```powershell
.\tools\python\python.exe .\scripts\build_exe.py
```
