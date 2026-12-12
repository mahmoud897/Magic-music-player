from __future__ import annotations

import asyncio
import re
import struct
import subprocess
import sys
import threading
import wave
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from .async_bridge import AsyncWorker
from .config import PROJECT_ROOT
from .logging_config import get_logger
from .models import Track

if TYPE_CHECKING:
    from .cache_manager import AudioCacheManager

logger = get_logger("downloader")

# Lazy-loaded so startup skips yt-dlp import; tests still patch `mmp.downloader.YoutubeDL`.
YoutubeDL: Any = None
_ydl_import_lock = threading.Lock()


def _get_ydl_class():
    if YoutubeDL is not None:
        return YoutubeDL
    with _ydl_import_lock:
        from yt_dlp.YoutubeDL import YoutubeDL as _YoutubeDL

        return _YoutubeDL

ProgressCallback = Callable[["DownloadProgress"], None]


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    status: str
    percent: float
    speed_label: str
    eta_label: str
    filename: str


@dataclass(slots=True)
class DownloadTask:
    track: Track
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: DownloadProgress = field(
        default_factory=lambda: DownloadProgress("queued", 0.0, "", "", "")
    )
    result_path: Path | None = None
    error: str | None = None


class DownloadCancelledError(Exception):
    """Raised internally when a download task is cancelled by the user."""


def build_track_stem(track: Track, template: str = "{artist} - {title}") -> str:
    """Build a deterministic, filesystem-safe filename stem for a Track."""
    safe_title = "".join(c for c in track.title if c.isalnum() or c in " ._- ()[]").strip() or "track"
    safe_artist = "".join(c for c in track.artist if c.isalnum() or c in " ._- ()[]").strip() or "artist"
    safe_source = "".join(c for c in track.source if c.isalnum() or c in " ._-").strip() or "source"
    safe_id = "".join(c for c in track.id if c.isalnum() or c in "._-").strip() or "id"
    try:
        rendered = (template or "{artist} - {title}").format(
            title=safe_title[:100],
            artist=safe_artist[:70],
            source=safe_source[:30],
            id=safe_id[:48],
        )
    except Exception:
        rendered = f"{safe_artist[:70]} - {safe_title[:100]}"
    rendered = "".join(c for c in rendered if c.isalnum() or c in " ._- ()[]").strip() or safe_title[:100]
    if safe_id not in rendered:
        return f"{rendered[:140]} [{safe_id[:48]}]"
    return rendered[:180]


def _probe_wav_duration(path: Path) -> float | None:
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            if rate > 0:
                return wf.getnframes() / float(rate)
    except Exception:
        pass
    return None


def _probe_flac_duration(path: Path) -> float | None:
    try:
        with open(path, "rb") as f:
            header = f.read(42)
        if len(header) >= 42 and header[:4] == b"fLaC" and (header[4] & 0x7F) == 0:
            # STREAMINFO bytes 10..17 contain 20-bit sample_rate, 3-bit channels-1, 5-bit bps-1, 36-bit total_samples
            packed = struct.unpack(">Q", header[18:26])[0]
            sample_rate = (packed >> 44) & 0xFFFFF
            total_samples = packed & 0xFFFFFFFFF
            if sample_rate > 0 and total_samples > 0:
                return total_samples / float(sample_rate)
    except Exception:
        pass
    return None


def _probe_mp4_duration(path: Path) -> float | None:
    try:
        file_size = path.stat().st_size
        with open(path, "rb") as f:
            pos = 0
            while pos + 8 <= file_size:
                f.seek(pos)
                hdr = f.read(8)
                if len(hdr) < 8:
                    break
                size, box = struct.unpack(">I4s", hdr)
                hdr_len = 8
                if size == 1:
                    ext = f.read(8)
                    if len(ext) < 8:
                        break
                    size = struct.unpack(">Q", ext)[0]
                    hdr_len = 16
                elif size == 0:
                    size = file_size - pos
                if size < hdr_len:
                    break
                if box == b"moov":
                    end_moov = min(file_size, pos + size)
                    cpos = pos + hdr_len
                    while cpos + 8 <= end_moov:
                        f.seek(cpos)
                        chdr = f.read(8)
                        if len(chdr) < 8:
                            break
                        csize, cbox = struct.unpack(">I4s", chdr)
                        chdr_len = 8
                        if csize == 1:
                            cext = f.read(8)
                            if len(cext) < 8:
                                break
                            csize = struct.unpack(">Q", cext)[0]
                            chdr_len = 16
                        elif csize == 0:
                            csize = end_moov - cpos
                        if csize < chdr_len:
                            break
                        if cbox == b"mvhd":
                            f.seek(cpos + chdr_len)
                            mvhd = f.read(32)
                            if len(mvhd) >= 20:
                                version = mvhd[0]
                                if version == 0:
                                    timescale, duration = struct.unpack(">II", mvhd[12:20])
                                    return duration / float(timescale) if timescale > 0 else None
                                elif version == 1 and len(mvhd) >= 32:
                                    timescale, duration = struct.unpack(">IQ", mvhd[20:32])
                                    return duration / float(timescale) if timescale > 0 else None
                            break
                        cpos += csize
                    break
                pos += size
    except Exception:
        pass
    return None


def probe_audio_duration(file_path: Path | str, ffmpeg_bin: Path | str | None = None) -> float | None:
    """Extract audio duration in seconds, using fast container headers before ffmpeg fallback."""
    path = Path(file_path)
    if not path.is_file():
        return None
    suffix = path.suffix.lower()
    if suffix == ".wav":
        dur = _probe_wav_duration(path)
        if dur is not None:
            return dur
    elif suffix == ".flac":
        dur = _probe_flac_duration(path)
        if dur is not None:
            return dur
    elif suffix in (".m4a", ".mp4", ".aac"):
        dur = _probe_mp4_duration(path)
        if dur is not None:
            return dur

    try:
        if ffmpeg_bin is None or ffmpeg_bin == "ffmpeg":
            bundled = PROJECT_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
            if not bundled.exists() and (PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe").exists():
                bundled = PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
            if bundled.exists():
                ffmpeg_bin = bundled
            else:
                ffmpeg_bin = "ffmpeg"
        extra_flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        res = subprocess.run(
            [str(ffmpeg_bin), "-i", str(path)],
            stderr=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            **extra_flags,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", res.stderr)
        if m:
            h, mm, s = m.groups()
            return int(h) * 3600 + int(mm) * 60 + float(s)
    except Exception:
        pass
    return None


class DownloadService:
    def __init__(
        self,
        output_dir: Path,
        audio_format: str = "mp3",
        quality_kbps: int = 192,
        cache_manager: AudioCacheManager | None = None,
        *,
        filename_template: str = "{artist} - {title}",
        embed_metadata: bool = True,
        embed_thumbnail: bool = True,
        download_lrc_lyrics: bool = False,
        proxy_url: str = "",
        cookies_from_browser: str = "none",
    ) -> None:
        self.output_dir = output_dir
        self.audio_format = audio_format
        self.quality_kbps = quality_kbps
        self.cache_manager = cache_manager
        self.filename_template = filename_template
        self.embed_metadata = embed_metadata
        self.embed_thumbnail = embed_thumbnail
        self.download_lrc_lyrics = download_lrc_lyrics
        self.proxy_url = proxy_url
        self.cookies_from_browser = cookies_from_browser

    async def download(
        self,
        webpage_url: str,
        progress_callback: ProgressCallback,
        track: Track | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            partial(self._download_sync, webpage_url, progress_callback, track, cancel_event),
        )

    def _download_sync(
        self,
        webpage_url: str,
        progress_callback: ProgressCallback,
        track: Track | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelledError("Download cancelled.")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        final_path: Path | None = None
        bundled_ffmpeg = PROJECT_ROOT / "tools" / "ffmpeg"
        if not bundled_ffmpeg.exists() and hasattr(sys, "_MEIPASS"):
            bundled_ffmpeg = Path(sys._MEIPASS) / "tools" / "ffmpeg"
        if (bundled_ffmpeg / "bin" / "ffmpeg.exe").exists():
            bundled_ffmpeg = bundled_ffmpeg / "bin"

        ffmpeg_bin = bundled_ffmpeg / "ffmpeg.exe"
        ffmpeg_cmd = str(ffmpeg_bin) if ffmpeg_bin.exists() else "ffmpeg"

        outtmpl = str(self.output_dir / "%(title).180B [%(id)s].%(ext)s")
        if track:
            stem = build_track_stem(track, self.filename_template)
            out_filename = f"{stem}.{self.audio_format}"
            out_path = self.output_dir / out_filename
            outtmpl = str(self.output_dir / f"{stem}.%(ext)s")
            expected_dur = float(track.duration) if track.duration else 0.0

            # If already downloaded, verify the file isn't truncated
            if out_path.is_file() and out_path.stat().st_size > 4096:
                is_valid = True
                if expected_dur > 10.0:
                    actual_dur = probe_audio_duration(out_path, ffmpeg_cmd)
                    if actual_dur is None or actual_dur < (expected_dur * 0.85):
                        logger.warning(
                            "Existing download for %s is truncated (%.1fs < %.1fs); deleting to re-download",
                            track.id,
                            actual_dur or 0.0,
                            expected_dur,
                        )
                        is_valid = False
                        try:
                            out_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                if is_valid:
                    progress_callback(DownloadProgress("completed", 100.0, "Instant", "", out_filename))
                    return out_path

            # Fast path: convert directly from audio cache ONLY if duration is known (>10s) and verified complete
            if self.cache_manager and not track.id.startswith("local:") and expected_dur > 10.0:
                cached_file = self.cache_manager.get_cached_audio(track.id, expected_duration=expected_dur)
                if cached_file and cached_file.is_file():
                    cached_dur = probe_audio_duration(cached_file, ffmpeg_cmd)
                    if cached_dur is not None and cached_dur >= (expected_dur * 0.85):
                        progress_callback(DownloadProgress("processing", 50.0, "Cache Instant", "converting", out_filename))
                        try:
                            cmd = [
                                ffmpeg_cmd,
                                "-y",
                                "-i",
                                str(cached_file),
                                "-vn",
                            ]
                            if self.audio_format not in ("flac", "wav"):
                                cmd.extend(["-b:a", f"{self.quality_kbps}k"])
                            if self.embed_metadata:
                                if track.title:
                                    cmd.extend(["-metadata", f"title={track.title}"])
                                if track.artist:
                                    cmd.extend(["-metadata", f"artist={track.artist}"])
                                if track.album:
                                    cmd.extend(["-metadata", f"album={track.album}"])
                            cmd.append(str(out_path))
                            extra_flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
                            subprocess.run(
                                cmd,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                check=True,
                                **extra_flags,
                            )
                            if cancel_event is not None and cancel_event.is_set():
                                try:
                                    out_path.unlink(missing_ok=True)
                                except OSError:
                                    pass
                                raise DownloadCancelledError("Download cancelled.")
                            if out_path.is_file():
                                out_dur = probe_audio_duration(out_path, ffmpeg_cmd)
                                if out_dur is not None and out_dur >= (expected_dur * 0.85):
                                    if self.download_lrc_lyrics:
                                        self._write_lrc_sidecar(track, out_path)
                                    progress_callback(DownloadProgress("completed", 100.0, "Instant", "", out_filename))
                                    return out_path
                                else:
                                    logger.warning(
                                        "Cache-converted file truncated (%.1fs < %.1fs), falling back to network: %s",
                                        out_dur or 0.0,
                                        expected_dur,
                                        out_filename,
                                    )
                                    try:
                                        out_path.unlink(missing_ok=True)
                                    except OSError:
                                        pass
                        except DownloadCancelledError:
                            raise
                        except Exception as exc:
                            try:
                                out_path.unlink(missing_ok=True)
                            except OSError:
                                pass
                            logger.warning("Cache fast-path conversion failed, falling back to network: %s", exc)
                    else:
                        logger.warning(
                            "Cached audio for %s failed duration verification (%.1fs < %.1fs); bypassing cache",
                            track.id,
                            cached_dur or 0.0,
                            expected_dur,
                        )
                        self.cache_manager.remove_cached_audio(track.id)

        def hook(data: dict) -> None:
            nonlocal final_path
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled.")
            filename = data.get("filename") or ""
            if data.get("status") == "finished":
                final_path = Path(filename)
                progress_callback(DownloadProgress("processing", 100.0, "", "finalizing", filename))
                return

            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            percent = (downloaded / total * 100) if total else 0.0
            eta = data.get("eta")
            speed = data.get("speed")
            progress_callback(
                DownloadProgress(
                    status=str(data.get("status") or "downloading"),
                    percent=percent,
                    speed_label=self._format_speed(speed),
                    eta_label=self._format_eta(eta),
                    filename=filename,
                )
            )

        postprocessors: list[dict[str, Any]] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": self.audio_format,
                "preferredquality": str(self.quality_kbps) if self.audio_format not in ("flac", "wav") else "0",
            },
        ]
        if self.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata"})
        if self.embed_thumbnail and self.audio_format in ("mp3", "m4a", "opus", "flac"):
            postprocessors.append({"key": "EmbedThumbnail"})

        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio[ext=m4a]/bestaudio[acodec^=opus]/bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "retries": 10,
            "fragment_retries": 10,
            "writethumbnail": bool(self.embed_thumbnail and self.audio_format in ("mp3", "m4a", "opus", "flac")),
            "progress_hooks": [hook],
            "postprocessors": postprocessors,
        }
        if self.proxy_url:
            options["proxy"] = self.proxy_url
        if self.cookies_from_browser and self.cookies_from_browser != "none":
            options["cookiesfrombrowser"] = (self.cookies_from_browser,)
        if (bundled_ffmpeg / "ffmpeg.exe").exists():
            options["ffmpeg_location"] = str(bundled_ffmpeg)

        ydl_cls = _get_ydl_class()
        with ydl_cls(options) as ydl:
            info = ydl.extract_info(webpage_url, download=True) or {}

        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelledError("Download cancelled.")

        extracted_dur = info.get("duration")
        if extracted_dur and float(extracted_dur) > 0:
            expected_dur = float(extracted_dur)
        elif track and track.duration and float(track.duration) > 0:
            expected_dur = float(track.duration)
        else:
            expected_dur = 0.0

        requested = info.get("requested_downloads") or []
        res_file: Path | None = None
        if requested and requested[0].get("filepath"):
            res_file = Path(requested[0]["filepath"]).with_suffix(f".{self.audio_format}")
        elif final_path is not None:
            res_file = final_path.with_suffix(f".{self.audio_format}")

        if not (res_file and res_file.is_file()) and track:
            fallback_candidate = self.output_dir / f"{build_track_stem(track, self.filename_template)}.{self.audio_format}"
            if fallback_candidate.is_file():
                res_file = fallback_candidate

        if res_file and res_file.is_file():
            if expected_dur > 10.0:
                final_dur = probe_audio_duration(res_file, ffmpeg_cmd)
                if final_dur is not None and final_dur < (expected_dur * 0.85):
                    logger.warning(
                        "Downloaded file for %s is truncated (%.1fs < %.1fs)",
                        getattr(track, "id", webpage_url),
                        final_dur,
                        expected_dur,
                    )
                    try:
                        res_file.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise RuntimeError(
                        f"Downloaded audio file appears truncated ({final_dur:.1f}s < expected {expected_dur:.1f}s)"
                    )
            if track and self.cache_manager and not track.id.startswith("local:"):
                try:
                    self.cache_manager.put_file(track.id, res_file)
                except Exception:
                    pass
            if track and self.download_lrc_lyrics:
                self._write_lrc_sidecar(track, res_file)
            return res_file
        if requested or final_path is not None:
            raise RuntimeError("Download finished but converted audio file could not be located.")
        return self.output_dir

    def _write_lrc_sidecar(self, track: Track, audio_file: Path) -> None:
        try:
            from .lyrics import LyricsService

            data = LyricsService(proxy_url=self.proxy_url)._fetch_sync(track)
            if data.synced:
                lines = []
                for line in data.synced:
                    mins, secs = divmod(max(0.0, line.timestamp), 60.0)
                    lines.append(f"[{int(mins):02d}:{secs:05.2f}]{line.text}")
                audio_file.with_suffix(".lrc").write_text("\n".join(lines), encoding="utf-8")
            elif data.plain:
                audio_file.with_suffix(".txt").write_text(data.plain, encoding="utf-8")
        except Exception as exc:
            logger.debug("Optional lyrics sidecar skipped for %s: %s", track.title, exc)

    @staticmethod
    def _format_eta(seconds: float | int | None) -> str:
        if seconds is None:
            return "--"
        minutes, seconds = divmod(int(seconds), 60)
        return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"

    @staticmethod
    def _format_speed(bytes_per_second: float | int | None) -> str:
        if not bytes_per_second:
            return "--"
        value = float(bytes_per_second)
        for unit in ("B/s", "KB/s", "MB/s"):
            if value < 1024 or unit == "MB/s":
                return f"{value:.1f} {unit}"
            value /= 1024
        return "--"


class DownloadManager:
    """Manages a queue of audio download tasks with concurrency limits."""

    def __init__(
        self,
        service_factory: Callable[[], DownloadService],
        worker: AsyncWorker,
        max_concurrent: int = 2,
    ) -> None:
        self._service_factory = service_factory
        self._worker = worker
        self._max_concurrent = max(1, max_concurrent)
        self._lock = threading.RLock()
        self._queue: list[DownloadTask] = []
        self._active: dict[str, DownloadTask] = {}
        self._completed: list[DownloadTask] = []
        self._cancel_events: dict[str, threading.Event] = {}
        self._listeners: list[Callable[[DownloadTask], None]] = []

    def add_listener(self, listener: Callable[[DownloadTask], None]) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[DownloadTask], None]) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _notify(self, task: DownloadTask) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(task)
            except Exception as exc:
                logger.warning("Error notifying download listener: %s", exc)

    def set_max_concurrent(self, max_concurrent: int) -> None:
        with self._lock:
            self._max_concurrent = max(1, min(5, int(max_concurrent)))
        self._process_queue()

    def enqueue_many(self, tracks: list[Track]) -> list[DownloadTask]:
        return [self.enqueue(track) for track in tracks]

    def enqueue(self, track: Track) -> DownloadTask:
        with self._lock:
            for task in self._queue:
                if task.track.id == track.id:
                    return task
            if track.id in self._active:
                return self._active[track.id]
            self._completed = [t for t in self._completed if t.track.id != track.id]

            task = DownloadTask(track=track, status=DownloadStatus.QUEUED)
            self._queue.append(task)
            logger.info("Enqueued download for track %s (%s)", track.id, track.title)
        self._notify(task)
        self._process_queue()
        return task

    def cancel(self, track_id: str) -> bool:
        """Cancel a queued or active download by track_id."""
        with self._lock:
            for idx, task in enumerate(self._queue):
                if task.track.id == track_id:
                    self._queue.pop(idx)
                    task.status = DownloadStatus.CANCELLED
                    task.error = "Cancelled by user"
                    self._completed.append(task)
                    target_task = task
                    break
            else:
                target_task = None
                if track_id in self._active:
                    ev = self._cancel_events.get(track_id)
                    if ev is not None:
                        ev.set()
                    return True
                return False
        self._notify(target_task)
        return True

    def retry(self, track_id: str) -> DownloadTask | None:
        """Retry a failed or cancelled download task."""
        with self._lock:
            for task in self._completed:
                if task.track.id == track_id and task.status in (
                    DownloadStatus.FAILED,
                    DownloadStatus.CANCELLED,
                ):
                    track = task.track
                    break
            else:
                return None
        return self.enqueue(track)

    def clear_finished(self) -> None:
        """Clear completed/failed/cancelled history from manager."""
        with self._lock:
            self._completed.clear()

    def get_task(self, track_id: str) -> DownloadTask | None:
        with self._lock:
            if track_id in self._active:
                return self._active[track_id]
            for task in self._queue:
                if task.track.id == track_id:
                    return task
            for task in self._completed:
                if task.track.id == track_id:
                    return task
            return None

    def all_tasks(self) -> list[DownloadTask]:
        with self._lock:
            return list(self._active.values()) + list(self._queue) + list(self._completed)

    def aggregate_stats(self) -> tuple[int, int, float]:
        """Return (active_count, queued_count, overall_percent)."""
        with self._lock:
            active_count = len(self._active)
            queued_count = len(self._queue)
            if not active_count:
                return 0, queued_count, 0.0
            total_percent = sum(t.progress.percent for t in self._active.values())
            avg_percent = total_percent / active_count
            return active_count, queued_count, avg_percent

    def _process_queue(self) -> None:
        to_start: list[DownloadTask] = []
        with self._lock:
            while len(self._active) < self._max_concurrent and self._queue:
                task = self._queue.pop(0)
                task.status = DownloadStatus.DOWNLOADING
                self._active[task.track.id] = task
                self._cancel_events[task.track.id] = threading.Event()
                to_start.append(task)
        for task in to_start:
            self._start_download(task)

    def _start_download(self, task: DownloadTask) -> None:
        logger.info("Starting download for track %s (%s)", task.track.id, task.track.title)
        service = self._service_factory()
        with self._lock:
            cancel_event = self._cancel_events.get(task.track.id)

        def on_progress(progress: DownloadProgress) -> None:
            with self._lock:
                task.progress = progress
                if progress.status == "processing":
                    task.status = DownloadStatus.PROCESSING
                else:
                    task.status = DownloadStatus.DOWNLOADING
            self._notify(task)

        def on_complete(future) -> None:
            try:
                path = future.result()
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelledError("Download cancelled.")
                if path is None or (path.exists() and path.is_dir()):
                    raise RuntimeError("Download finished without producing an audio file.")
                with self._lock:
                    task.status = DownloadStatus.COMPLETED
                    task.result_path = path
                    task.progress = DownloadProgress("completed", 100.0, "", "", path.name)
                logger.info("Download completed: %s", path)
            except DownloadCancelledError:
                with self._lock:
                    task.status = DownloadStatus.CANCELLED
                    task.error = "Cancelled by user"
                logger.info("Download cancelled: %s", task.track.title)
            except Exception as exc:
                with self._lock:
                    task.status = DownloadStatus.FAILED
                    task.error = str(exc)
                logger.error("Download failed for %s: %s", task.track.title, exc)

            with self._lock:
                self._active.pop(task.track.id, None)
                self._cancel_events.pop(task.track.id, None)
                self._completed.append(task)
            self._notify(task)
            self._process_queue()

        import inspect

        try:
            sig = inspect.signature(service.download)
            params = sig.parameters
            has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            kwargs = {}
            if "track" in params or has_varkw:
                kwargs["track"] = task.track
            if ("cancel_event" in params or has_varkw) and cancel_event is not None:
                kwargs["cancel_event"] = cancel_event
        except Exception:
            kwargs = {}

        coro = service.download(task.track.webpage_url, on_progress, **kwargs)
        self._worker.submit(coro, on_complete)
