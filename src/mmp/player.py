from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .config import PROJECT_ROOT
from .logging_config import get_logger
from .stream_proxy import LocalStreamProxy, should_proxy_stream

logger = get_logger("player")

def _ensure_bundled_mpv_dll() -> None:
    """Preload bundled mpv DLL directory on Windows if present."""
    bundled_mpv = PROJECT_ROOT / "tools" / "mpv"
    if not bundled_mpv.exists() and hasattr(sys, "_MEIPASS"):
        bundled_mpv = Path(sys._MEIPASS) / "tools" / "mpv"
    if bundled_mpv.exists():
        mpv_str = str(bundled_mpv)
        path_val = os.environ.get("PATH", "")
        if mpv_str not in path_val.split(os.pathsep):
            os.environ["PATH"] = mpv_str + os.pathsep + path_val
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(mpv_str)
            except Exception:
                pass


_ensure_bundled_mpv_dll()


EQ_MIN_GAIN = -12.0
EQ_MAX_GAIN = 12.0
EQ_BAND_COUNT = 10
EQ_BAND_FREQUENCIES_HZ = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)

# Media hosts (e.g. YouTube) reject requests carrying libmpv's default agent.
FALLBACK_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

EQ_PRESETS: dict[str, tuple[float, ...]] = {
    "Flat": (0.0,) * EQ_BAND_COUNT,
    "Bass Boost": (6.0, 5.0, 3.5, 1.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    "Treble": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.5, 3.0, 4.5, 5.5),
    "Vocal": (-2.0, -1.5, 0.0, 2.5, 4.0, 4.0, 2.5, 0.0, -1.0, -2.0),
    "Rock": (4.5, 3.5, 1.5, -1.0, -2.0, 1.0, 3.0, 4.5, 4.5, 4.0),
    "Electronic": (5.0, 4.5, 1.5, 0.0, -1.5, 1.5, 1.0, 2.5, 4.0, 4.5),
}


def normalize_eq_gains(gains: Iterable[float]) -> list[float]:
    """Clamp to [-12, +12] dB, coerce bad values to 0, pad/truncate to 10 bands."""
    result: list[float] = []
    for gain in list(gains)[:EQ_BAND_COUNT]:
        try:
            value = float(gain)
        except (TypeError, ValueError):
            value = 0.0
        if value != value:  # NaN guard
            value = 0.0
        result.append(round(max(EQ_MIN_GAIN, min(EQ_MAX_GAIN, value)), 1))
    while len(result) < EQ_BAND_COUNT:
        result.append(0.0)
    return result


def build_equalizer_af(gains: Iterable[float]) -> str:
    """Build an mpv lavfi filter graph: one peaking EQ per band.

    Note: the legacy `equalizer=g0:g1:...` filter hangs first playback in the
    bundled libmpv when set while idle; the lavfi graph is reliable.
    """
    normalized = normalize_eq_gains(gains)
    graph = ",".join(
        f"equalizer=f={freq}:t=q:w=1:g={gain:g}"
        for freq, gain in zip(EQ_BAND_FREQUENCIES_HZ, normalized)
    )
    return f"lavfi=[{graph}]"


@dataclass(slots=True)
class PlaybackState:
    paused: bool = True
    position: float = 0.0
    duration: float = 0.0
    volume: int = 70
    loop_enabled: bool = False


class AudioPlayer:
    def __init__(
        self,
        on_track_end: Callable[[], None] | None = None,
        on_track_error: Callable[[str], None] | None = None,
    ) -> None:
        _ensure_bundled_mpv_dll()
        try:
            import mpv
        except ImportError as exc:
            raise RuntimeError(
                "python-mpv is not installed. Install dependencies with `pip install -r requirements.txt`."
            ) from exc

        self.on_track_end = on_track_end
        self.on_track_error = on_track_error
        self._mpv = mpv.MPV(
            ytdl=False,
            video=False,
            osc=False,
            input_default_bindings=False,
            input_vo_keyboard=False,
            demuxer_max_bytes=24 * 1024 * 1024,
            demuxer_readahead_secs=45,
            network_timeout=30,
            stream_buffer_size=4 * 1024 * 1024,
            stream_lavf_o="reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            demuxer_lavf_o="reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            force_seekable=True,
        )
        self._stream_proxy: LocalStreamProxy | None = None
        self._proxy_url: str = ""
        self._mpv.volume = 70
        self._max_volume = 100
        self._loop_enabled = False
        self._volume_normalization = False
        self._eq_gains: list[float] | None = None
        self._last_af: str = ""
        self._last_seek_at = 0.0
        self._lock = threading.RLock()
        self._last_position: float = 0.0
        self._last_duration: float = 0.0
        self._expected_duration: float = 0.0
        self._is_remote: bool = False
        self._shutting_down: bool = False

        self._mpv.event_callback("end-file")(self._on_mpv_end_file)

    def _on_mpv_end_file(self, event: object) -> None:
        """Runs on mpv's internal thread; fires for clean end-of-file or error."""
        lock = getattr(self, "_lock", None)
        if lock is not None:
            with lock:
                if getattr(self, "_shutting_down", False):
                    return
                dur = self._last_duration or self._expected_duration
                pos = self._last_position
                is_remote = self._is_remote
        else:
            if getattr(self, "_shutting_down", False):
                return
            dur = self._last_duration or self._expected_duration
            pos = self._last_position
            is_remote = self._is_remote
        reason_raw = None
        error_msg = ""
        try:
            data = getattr(event, "data", None)
            if data is not None:
                reason_raw = getattr(data, "reason", None)
                error_msg = getattr(data, "error", "")
            if reason_raw is None and hasattr(event, "as_dict"):
                d = event.as_dict()
                reason_raw = d.get("reason")
                error_msg = d.get("error", "")
        except Exception:
            reason_raw = None
            error_msg = ""

        # Normalize reason: could be integer 0 (EOF) or 4 (error), or bytes/string like b'eof'
        is_eof = False
        is_error = False
        if reason_raw is not None:
            if isinstance(reason_raw, (int, float)):
                is_eof = int(reason_raw) == 0
                is_error = int(reason_raw) == 4
            else:
                s = str(reason_raw).lower()
                is_eof = "eof" in s or s == "0"
                is_error = "error" in s or s == "4"

        if is_eof:
            # Guard: if duration is known (>10s) and REMOTE stream stopped significantly before the end (>4s early and <95%)
            if is_remote and dur > 10.0 and pos < max(0.0, dur - 4.0) and pos < (dur * 0.95):
                logger.warning(
                    "Stream ended prematurely at %.1fs of %.1fs; treating as stream drop/error, not normal EOF",
                    pos,
                    dur,
                )
                callback_err = self.on_track_error
                if callback_err is not None:
                    try:
                        callback_err("Stream connection dropped prematurely")
                    except Exception as exc:
                        logger.warning("Error in on_track_error callback: %s", exc)
                return

            callback = self.on_track_end
            if callback is not None:
                try:
                    callback()
                except Exception as exc:
                    logger.warning("Error in on_track_end callback: %s", exc)
        elif is_error:
            logger.warning("Playback ended with error: %s", error_msg)
            callback_err = self.on_track_error
            if callback_err is not None:
                try:
                    callback_err(str(error_msg or "Playback stream error"))
                except Exception as exc:
                    logger.warning("Error in on_track_error callback: %s", exc)

    def set_proxy_url(self, proxy_url: str) -> None:
        clean = str(proxy_url or "").strip()
        with self._lock:
            self._proxy_url = clean
            if self._stream_proxy is not None:
                self._stream_proxy.proxy_url = clean

    def _maybe_proxy_url(self, stream_url: str, http_headers: dict[str, str] | None) -> str:
        """Route direct HTTP(S) audio streams through bounded Range loopback proxy."""
        if not should_proxy_stream(stream_url):
            return stream_url
        with self._lock:
            if getattr(self, "_shutting_down", False):
                return stream_url
            if self._stream_proxy is None:
                self._stream_proxy = LocalStreamProxy(proxy_url=getattr(self, "_proxy_url", ""))
            else:
                self._stream_proxy.proxy_url = getattr(self, "_proxy_url", "")
            proxy = self._stream_proxy
        return proxy.register(stream_url, headers=http_headers)

    def play(
        self,
        stream_url: str,
        http_headers: dict[str, str] | None = None,
        start_pos: float = 0.0,
        expected_duration: float = 0.0,
        is_local_file: bool = False,
    ) -> None:
        with self._lock:
            self._is_local_file = is_local_file
            # A stream is guarded against premature EOF if it is a remote stream or cached stream (not a local user file)
            self._is_remote = not is_local_file if stream_url else False
            self._last_position = max(0.0, start_pos)
            self._expected_duration = max(0.0, expected_duration)
            if expected_duration > 0.0:
                self._last_duration = expected_duration
            else:
                self._last_duration = 0.0
        headers = {key.lower(): value for key, value in (http_headers or {}).items()}
        self._mpv.user_agent = headers.get("user-agent") or FALLBACK_USER_AGENT
        self._mpv.referrer = headers.get("referer", "")
        cookie = headers.get("cookie")
        self._mpv.http_header_fields = f"Cookie: {cookie}" if cookie else ""
        playback_url = stream_url if is_local_file else self._maybe_proxy_url(stream_url, http_headers)
        try:
            if playback_url != stream_url:
                self._mpv.http_proxy = ""
            else:
                env_proxy = getattr(self, "_proxy_url", "") or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or ""
                self._mpv.http_proxy = env_proxy
        except Exception:
            pass
        if start_pos > 0.0:
            try:
                self._mpv.loadfile(playback_url, "replace", start=f"{max(0.0, start_pos):.2f}")
            except Exception as exc:
                logger.warning("loadfile with start position failed (%s), using regular play", exc)
                self._mpv.play(playback_url)
        else:
            self._mpv.play(playback_url)
        self._mpv.pause = False

    def is_idle(self) -> bool:
        """Check if mpv player is currently idle / stopped."""
        try:
            return bool(getattr(self._mpv, "idle_active", True))
        except Exception:
            return True

    def toggle_pause(self) -> bool:
        self._mpv.pause = not bool(self._mpv.pause)
        return bool(self._mpv.pause)

    def stop(self) -> None:
        try:
            self._mpv.stop()
            if hasattr(self._mpv, "playlist_clear"):
                self._mpv.playlist_clear()
        except Exception as exc:
            logger.debug("mpv stop error: %s", exc)

    def seek_absolute(self, seconds: float, force: bool = False) -> None:
        with self._lock:
            self._last_position = max(0.0, float(seconds))
        now = time.monotonic()
        if not force and now - self._last_seek_at < 0.15:
            return
        self._last_seek_at = now
        try:
            self._mpv.seek(max(0.0, seconds), reference="absolute")
        except Exception as exc:
            logger.debug("mpv seek_absolute ignored (%s)", exc)

    def set_volume(self, volume: int) -> None:
        try:
            limit = max(100, min(150, getattr(self, "_max_volume", 100)))
            self._mpv.volume = max(0, min(limit, int(volume)))
        except Exception:
            pass

    def set_max_volume(self, max_volume: int) -> None:
        limit = max(100, min(150, int(max_volume)))
        self._max_volume = limit
        try:
            self._mpv.volume_max = limit
            if int(self._mpv.volume or 0) > limit:
                self._mpv.volume = limit
        except Exception:
            pass

    def set_speed(self, speed: float, pitch_correction: bool = True) -> None:
        try:
            self._mpv.speed = max(0.5, min(2.0, float(speed)))
            self._mpv.audio_pitch_correction = bool(pitch_correction)
        except Exception:
            pass

    def set_readahead(self, seconds: int) -> None:
        try:
            self._mpv.demuxer_readahead_secs = max(10, min(120, int(seconds)))
        except Exception:
            pass

    def list_audio_devices(self) -> list[dict[str, str]]:
        try:
            raw = getattr(self._mpv, "audio_device_list", None) or []
            devices: list[dict[str, str]] = []
            for item in raw:
                if isinstance(item, dict):
                    name = str(item.get("name") or "")
                    desc = str(item.get("description") or name)
                    if name:
                        devices.append({"name": name, "description": desc})
            return devices or [{"name": "auto", "description": "Default System Output"}]
        except Exception:
            return [{"name": "auto", "description": "Default System Output"}]

    def set_audio_device(self, device_name: str) -> None:
        try:
            self._mpv.audio_device = device_name or "auto"
        except Exception as exc:
            logger.debug("Could not set audio device %r: %s", device_name, exc)

    def fade_volume(
        self,
        start_vol: int,
        end_vol: int,
        duration_seconds: float,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        steps = max(2, min(20, int(duration_seconds / 0.05)))
        if duration_seconds <= 0.05:
            if cancel_check is None or not cancel_check():
                self.set_volume(end_vol)
            return
        step_sleep = duration_seconds / steps
        for i in range(1, steps + 1):
            if getattr(self, "_shutting_down", False) or (cancel_check is not None and cancel_check()):
                break
            vol = int(round(start_vol + (end_vol - start_vol) * (i / steps)))
            self.set_volume(vol)
            time.sleep(step_sleep)

    def set_loop(self, enabled: bool) -> None:
        self._loop_enabled = enabled
        # Keep mpv's internal loop_file at "no" so mpv cleanly fires EOF events,
        # allowing MMP's application-level queue lifecycle to handle repeats.
        try:
            self._mpv.loop_file = "no"
        except Exception:
            pass

    def _update_af(self) -> None:
        filters: list[str] = []
        if self._eq_gains is not None and any(gain != 0.0 for gain in self._eq_gains):
            filters.append(build_equalizer_af(self._eq_gains))
        if self._volume_normalization:
            filters.append("lavfi=[dynaudnorm]")
        new_af = ",".join(filters) if filters else ""
        if getattr(self, "_last_af", None) == new_af:
            return
        self._last_af = new_af
        try:
            self._mpv.af = new_af
        except Exception:
            pass

    def set_volume_normalization(self, enabled: bool) -> None:
        self._volume_normalization = bool(enabled)
        self._update_af()

    def set_equalizer(self, gains: Iterable[float]) -> None:
        self._eq_gains = normalize_eq_gains(gains)
        self._update_af()

    def clear_equalizer(self) -> None:
        self._eq_gains = None
        self._update_af()

    def state(self) -> PlaybackState:
        try:
            pos = float(self._mpv.time_pos or 0.0)
            dur = float(self._mpv.duration or 0.0)
            paused = bool(self._mpv.pause)
            vol = int(self._mpv.volume or 0)
        except Exception:
            pos = self._last_position
            dur = self._last_duration or self._expected_duration
            paused = True
            vol = 70
        with self._lock:
            if pos > 0.0:
                self._last_position = pos
            if dur > 0.0:
                self._last_duration = dur
        return PlaybackState(
            paused=paused,
            position=pos,
            duration=dur,
            volume=vol,
            loop_enabled=self._loop_enabled,
        )

    def shutdown(self) -> None:
        """Safely stop and terminate mpv instance."""
        with self._lock:
            self._shutting_down = True
            self.on_track_end = None
            self.on_track_error = None
            proxy = getattr(self, "_stream_proxy", None)
            self._stream_proxy = None
        if proxy is not None:
            try:
                proxy.shutdown()
            except Exception as exc:
                logger.debug("Error shutting down stream proxy: %s", exc)
        mpv_inst = getattr(self, "_mpv", None)
        if mpv_inst is None:
            return
        try:
            mpv_inst.terminate()
        except Exception as exc:
            logger.debug("Error terminating mpv: %s", exc)

