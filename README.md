<div align="center">

<img src="assets/voltra-logo.png" alt="Voltra Logo" width="128" height="128" />

# Voltra

**High-voltage, ad-free desktop music player for Windows.**  
Stream from YouTube Music, YouTube & SoundCloud, import playlists from Spotify, Deezer & Apple Music, manage local audio libraries, and download offline tracks — all in one fast, lightweight desktop app.

[![Release](https://img.shields.io/badge/version-v2.0.0-38bdf8?style=flat-square)](https://github.com/mahmoud897/Magic-music-player/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-5865f2?style=flat-square)](https://github.com/mahmoud897/Magic-music-player/releases)
[![License](https://img.shields.io/badge/license-MIT-23a559?style=flat-square)](LICENSE)
[![Built by Voltra](https://img.shields.io/badge/by-Voltra%20(%40mahmoud897)-1e1f22?style=flat-square)](https://github.com/mahmoud897)

[Download Latest Release](https://github.com/mahmoud897/Magic-music-player/releases/latest) · [Features](#-features) · [Shortcuts](#-keyboard-shortcuts) · [Architecture](#-architecture) · [Development](#-setup--development)

</div>

---

## Why Voltra?

Browser tabs eat gigabytes of RAM, inject ads mid-track, and scatter your playlists across five platforms. **Voltra** replaces all of that with a focused, native-feeling desktop workspace built on **libmpv**, **Edge WebView2**, **React 19**, and **SQLite** — designed for heavy daily listeners who want speed, reliability, and full control over their music.

---

## ✨ Features

### 🔍 Multi-Source Search & Discovery
- **Parallel Search Engine**: Queries **YouTube Music (InnerTube)**, **YouTube (InnerTube)**, and **SoundCloud API v2** concurrently with `yt-dlp` fallback and real-time autocomplete.
- **Arabic & English Normalization**: Handles Arabic diacritics/letter variants alongside English queries, with smart deduplication, duration/source/type filters, and Go+ preview filtering.
- **Zero-Wait Streaming**: Local byte-range HTTP caching proxy (`StreamProxyServer` + `DiskAudioCache`) gives instant 0 ms replays and resilient buffering.

### 🎧 Ad-Free Multi-Platform Playlists
- **1-Click Import**: Paste public playlist or album links from **Spotify**, **YouTube**, **YouTube Music**, **SoundCloud**, **Deezer**, or **Apple Music** — or import/export `.m3u8` and `.json` files.
- **Smart Audio Matching**: Automatically matches imported tracks to ad-free streams (studio-preferred scoring) with a **Change Audio Match** picker whenever you want a different recording.
- **Full Management**: Drag-and-drop track reordering, pinning to the left rail, background sync, and saving the active queue as a new playlist.

### 🎛️ Studio-Grade Audio Engine (`libmpv`)
- **10-Band Parametric Equalizer** (`31 Hz` – `16 kHz`) with built-in and custom saved presets.
- **Playback Controls**: Soft fade-in transitions, Dynamic Volume Normalization, playback speed with pitch preservation, gain boost up to 130%, Sleep / Focus Timer, Endless Auto-Radio, and Audio Output Device switching.
- **Synchronized Lyrics**: Live karaoke-style synced lyrics panel (`LRCLIB`) with auto-scroll, timestamps, and `.lrc` sidecar export.

### 💾 Offline Downloads & Local Music Library
- **Flexible Downloads**: Download single tracks or entire playlists to **MP3, M4A, Opus, FLAC, or WAV** with automatic ID3 metadata, embedded album art, custom filename templates, and optional `.lrc` lyrics.
- **Local Library Scanner**: Index local folders incrementally into SQLite with native **ID3v2 / ID3v1 / FLAC / MP4** tag parsing (Title, Artist, Album, Duration).

### 🖥️ Work-Ready Desktop UX & Auto Update Checks
- **4-Region Desktop Layout**: Icon Rail, Playlist Sidebar, Virtualized Track Lists (smooth at 1,000+ songs), and Queue/Lyrics Side Panel.
- **Built for Focus**: System Tray close/minimize, Global Hardware Media Keys, **Boss Key (`Ctrl+Shift+M`)** to pause and hide instantly, Always-on-Top Mini-Player, Low-Power Mode, and 4 themes (`Discord Dark`, `Midnight OLED`, `Graphite`, `Light`) with custom accents.
- **GitHub Releases Update Checker**: Automatically checks GitHub Releases on launch (toggleable) and lets you manually check, preview release notes, skip a version, or jump straight to the download from **Settings → About, Updates & Backup**.
- **Full Proxy Support**: Configure an HTTP/SOCKS5 proxy once and it applies uniformly to search, streaming, caching, downloads, lyrics, and update checks while keeping localhost traffic direct.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Space` | Play / Pause |
| `Ctrl + K` | Open Quick Switcher (Command Palette) |
| `Ctrl + F` | Jump to Search |
| `Ctrl + ,` | Open Settings |
| `Ctrl + Shift + M` | Work Mode Boss Key (Pause & Hide to Tray — customizable) |
| `Left` / `Right` | Seek backward / forward |
| `Up` / `Down` | Volume up / down |
| `Media Keys` | Global Play/Pause, Next, Previous, Stop (works in background) |

---

## 🏗️ Architecture

| Layer | Technology | Responsibility |
| :--- | :--- | :--- |
| **Frontend UI** | React 19, TypeScript, Tailwind CSS v4, Zustand, `@tanstack/react-virtual` | Reactive desktop UI, virtualized lists, real-time WebSocket state sync |
| **Desktop Shell** | `pywebview` (Edge WebView2), `pystray`, Win32 Hotkeys | Native Windows window, tray controls, mini-player, single-instance guard |
| **Local API** | Tornado HTTP + WebSocket Server (`127.0.0.1`) | Authenticated REST API (`/api/*`), live WS events (`/ws`), thumbnail & stream proxies |
| **Audio & Media** | `libmpv` (`python-mpv`), `yt-dlp`, `ffmpeg` | Gapless decoding, 10-band EQ, device routing, multi-format downloads |
| **Persistence** | SQLite (`library.db`) + JSON Config (`settings.json`) | Playlists, favorites, history, local music index, resolved match cache |

---

## 📦 Installation

### Option 1 — Portable Windows Release (Recommended)
1. Download the latest **`Voltra-v2.0.0-Windows-x64.zip`** from [GitHub Releases](https://github.com/mahmoud897/Magic-music-player/releases/latest).
2. Extract the archive anywhere on your PC.
3. Double-click **`Voltra.exe`** — `libmpv`, `ffmpeg`, and all runtime dependencies are bundled. No Python or Node.js required.

### Option 2 — Setup & Development from Source

**Requirements**
- Python 3.10+ (or bundled `tools/python`)
- Node.js 18+ (for building `frontend/`)
- `ffmpeg` and `libmpv-2.dll` inside `tools/ffmpeg/` and `tools/mpv/`

**Build the frontend**
```powershell
Push-Location frontend
npm install
npm run build
Pop-Location
```

**Run the desktop application**
```powershell
.\tools\python\python.exe run.py
```

**Run in browser/headless web mode**
```powershell
.\tools\python\python.exe run.py --web
```

**Run the test suite**
```powershell
.\tools\python\python.exe -m pytest -p no:cacheprovider -q
```

**Build a standalone Windows release package**
```powershell
.\tools\python\python.exe .\scripts\build_exe.py
```

---

## 👤 Author & License

Designed and engineered by **Mahmoud ([@mahmoud897](https://github.com/mahmoud897))** under **Voltra**.

Distributed under the **MIT License**. See [LICENSE](LICENSE) for full terms.
