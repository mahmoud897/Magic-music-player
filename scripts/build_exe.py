import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mmp import __version__ as APP_VERSION  # noqa: E402

FRONTEND_DIR = ROOT / "frontend"
WEB_DIST_DIR = ROOT / "src" / "mmp" / "web_dist"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
APP_NAME = "Voltra"
PACKAGE_DIR = DIST_DIR / APP_NAME
ZIP_NAME = "Voltra-Windows-x64.zip"
VERSIONED_ZIP_NAME = f"Voltra-v{APP_VERSION}-Windows-x64.zip"


def clean():
    print(">>> Cleaning previous builds...")
    for p in [BUILD_DIR, DIST_DIR]:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)


def build_frontend():
    print(">>> Building React + Tailwind frontend...")
    npm_cmd = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_cmd:
        raise RuntimeError("npm was not found on PATH. Install Node.js or pass --skip-frontend.")
    if not (FRONTEND_DIR / "node_modules").exists():
        res = subprocess.run([npm_cmd, "install"], cwd=str(FRONTEND_DIR))
        if res.returncode != 0:
            raise RuntimeError(f"npm install failed with exit code {res.returncode}")
    res = subprocess.run([npm_cmd, "run", "build"], cwd=str(FRONTEND_DIR))
    if res.returncode != 0:
        raise RuntimeError(f"Frontend build failed with exit code {res.returncode}")


def build_pyinstaller():
    print(">>> Running PyInstaller...")
    if not (WEB_DIST_DIR / "index.html").exists():
        raise RuntimeError(f"Missing built frontend at {WEB_DIST_DIR}. Run npm run build first.")

    python_exe = sys.executable
    icon_path = ROOT / "assets" / "icon.ico"
    logo_path = ROOT / "assets" / "voltra-logo.png"

    cmd = [
        python_exe,
        "-m",
        "PyInstaller",
        "--noconsole",
        "--onedir",
        f"--name={APP_NAME}",
        f"--icon={icon_path}",
        "--paths=src",
        f"--add-data={icon_path};assets",
        f"--add-data={logo_path};assets",
        f"--add-data={WEB_DIST_DIR};web_dist",
        "--collect-all=webview",
        "--collect-all=pythonnet",
        "--collect-all=clr_loader",
        "--collect-submodules=yt_dlp",
        "--collect-data=yt_dlp",
        "--hidden-import=PIL",
        "--hidden-import=PIL.Image",
        "--hidden-import=pystray",
        "--hidden-import=tornado",
        "--hidden-import=psutil",
        "--hidden-import=mpv",
        "--hidden-import=sqlite3",
        "--exclude-module=customtkinter",
        "--exclude-module=tkinter",
        "--exclude-module=arabic_reshaper",
        "--exclude-module=bidi",
        "--exclude-module=PIL._avif",
        "--exclude-module=pytest",
        "--exclude-module=_pytest",
        "--exclude-module=pygments",
        "--exclude-module=setuptools",
        "--exclude-module=pip",
        "--exclude-module=PyInstaller",
        "--exclude-module=pydoc",
        "--exclude-module=doctest",
        "--clean",
        "-y",
        str(ROOT / "run.py"),
    ]

    print("Running command:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller failed with exit code {res.returncode}")


def bundle_tools_and_assets():
    print(">>> Bundling tools and dependencies into package...")
    target_ffmpeg = PACKAGE_DIR / "tools" / "ffmpeg"
    target_ffmpeg.mkdir(parents=True, exist_ok=True)
    src_ffmpeg = ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    if src_ffmpeg.exists():
        print(f"Copying FFmpeg from {src_ffmpeg}...")
        shutil.copy2(src_ffmpeg, target_ffmpeg / "ffmpeg.exe")

    target_mpv = PACKAGE_DIR / "tools" / "mpv"
    target_mpv.mkdir(parents=True, exist_ok=True)
    src_mpv_dir = ROOT / "tools" / "mpv"
    for dll_name in ["libmpv-2.dll", "d3dcompiler_43.dll"]:
        src_dll = src_mpv_dir / dll_name
        if src_dll.exists():
            print(f"Copying {dll_name}...")
            shutil.copy2(src_dll, target_mpv / dll_name)

    (PACKAGE_DIR / "downloads").mkdir(parents=True, exist_ok=True)
    license_src = ROOT / "LICENSE"
    if license_src.exists():
        shutil.copy2(license_src, PACKAGE_DIR / "LICENSE")

    readme_content = f"""=================================================
  Voltra v{APP_VERSION} — by Voltra
=================================================

HOW TO RUN:
1. Double-click "Voltra.exe" to launch.
2. No Python, no Node, no FFmpeg, and no extra setup is required.

WHAT'S NEW IN v{APP_VERSION}:
- Voltra identity & refreshed UI powered by lightweight Edge WebView2 + libmpv.
- Automatic GitHub Releases update checker (Settings -> Diagnostics -> Check for Updates).
- Multi-source search (YouTube Music, YouTube, SoundCloud) with Arabic/English normalization.
- Import playlists from Spotify, YouTube, YouTube Music, SoundCloud, Deezer, Apple Music & M3U8.
- Offline downloads (MP3/M4A/Opus/FLAC/WAV) with ID3 tags, embedded cover art, and .lrc lyrics.
- Local Music Library with ID3/FLAC/MP4 tag parsing, incremental scanning, and SQLite indexing.
- 10-band parametric EQ, Crossfade, ReplayGain, Sleep Timer, Boss Key, System Tray & Mini-Player.

Repository: https://github.com/mahmoud897/Magic-music-player
License: MIT (see LICENSE)
"""
    (PACKAGE_DIR / "README.txt").write_text(readme_content, encoding="utf-8")


def create_zip_archive():
    print(f">>> Creating ZIP archive: {ZIP_NAME}...")
    zip_path = DIST_DIR / ZIP_NAME
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in PACKAGE_DIR.rglob("*"):
            if file_path.is_file():
                arcname = file_path.relative_to(DIST_DIR)
                zf.write(file_path, arcname)

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"Package created successfully: {zip_path} ({size_mb:.2f} MB)")

    versioned_zip = DIST_DIR / VERSIONED_ZIP_NAME
    shutil.copy2(zip_path, versioned_zip)
    print(f"Created versioned copy: {versioned_zip}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-frontend", action="store_true", help="Reuse existing src/mmp/web_dist build.")
    args = parser.parse_args()

    clean()
    if not args.skip_frontend:
        build_frontend()
    build_pyinstaller()
    bundle_tools_and_assets()
    create_zip_archive()
    print("\n==========================================")
    print(" BUILD & PACKAGING COMPLETE!")
    print(f" Folder: {PACKAGE_DIR}")
    print(f" ZIP:    {DIST_DIR / ZIP_NAME}")
    print("==========================================\n")


if __name__ == "__main__":
    main()
