import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"
WEB_DIST_DIR = ROOT / "src" / "mmp" / "web_dist"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
APP_NAME = "Magic Music Player"
PACKAGE_DIR = DIST_DIR / APP_NAME
ZIP_NAME = "Magic-Music-Player-Windows-x64.zip"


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

    readme_content = """=================================================
  Magic Music Player (MMP) v1.0.0
=================================================

HOW TO RUN:
1. Double-click "Magic Music Player.exe" to launch.
2. No Python, no Node, no FFmpeg, and no additional software is required.

NEW IN v1.0.0:
- Discord-inspired React + Tailwind UI powered by lightweight Edge WebView2.
- Spotify, YouTube, YouTube Music, SoundCloud, Deezer & Apple Music playlist import (ad-free playback).
- Fast InnerTube + SoundCloud v2 search with Arabic/English normalization, filters & deduplication.
- 50+ Settings across Appearance, Audio Output, 10-Band EQ, Downloads, Work Mode (Tray/Boss Key), and Network Proxy.
- Local Music folder scanner, Ctrl+K Quick Switcher, drag-and-drop playlists & queue, and Mini-Player.

Enjoy listening!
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

    versioned_zip = DIST_DIR / "Magic-Music-Player-v1.0.0-Windows-x64.zip"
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
