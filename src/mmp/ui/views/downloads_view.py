from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk

from ...downloader import DownloadStatus, DownloadTask
from ...formatting import table_text
from ...models import Track
from .list_renderer import RenderedTrack, TrackListRenderer

if TYPE_CHECKING:
    from ...app import MagicMusicPlayerApp

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".opus", ".flac", ".wav"}


class DownloadsView:
    """Manages the offline downloaded files view and active download statuses."""

    def __init__(self, app: MagicMusicPlayerApp, parent: ctk.CTkFrame) -> None:
        self.app = app
        self.parent = parent
        self._dirty = True
        self._count_text: str = ""
        self._renderer: TrackListRenderer | None = None
        self._task_rows: dict[str, tuple[DownloadStatus, ctk.CTkLabel]] = {}
        self._task_signature: list[tuple[str, DownloadStatus]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(self.parent, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 6))
        title_label = ctk.CTkLabel(
            head,
            text="Downloads",
            font=self.app._font(20, weight="bold"),
            text_color=self.app.palette.text,
        )
        title_label.pack(side="left")
        self.app._themed(title_label, text_color="text")

        self.downloads_count_label = ctk.CTkLabel(
            head,
            text="",
            font=self.app._font(12),
            text_color=self.app.palette.muted,
        )
        self.app._themed(self.downloads_count_label, text_color="muted")
        self.downloads_count_label.pack(side="left", padx=(12, 0))

        refresh_btn = ctk.CTkButton(
            head,
            text="Refresh",
            width=72,
            height=32,
            corner_radius=16,
            fg_color=self.app.palette.idle,
            hover_color=self.app.palette.idle_hover,
            text_color=self.app.palette.text,
            font=self.app._font(12),
            command=self.refresh,
        )
        refresh_btn.pack(side="right", padx=(8, 0))
        self.app._themed(refresh_btn, fg_color="idle", hover_color="idle_hover", text_color="text")

        open_btn = ctk.CTkButton(
            head,
            text="Open Folder" if not self.app.icons.available() else "  " + self.app.icons.glyph("folder") + "  ",
            width=44 if self.app.icons.available() else 110,
            height=32,
            corner_radius=16,
            fg_color=self.app.palette.idle,
            hover_color=self.app.palette.idle_hover,
            text_color=self.app.palette.text,
            font=self.app.icons.font(13) if self.app.icons.available() else self.app._font(12),
            command=self.app._open_downloads_folder,
        )
        open_btn.pack(side="right", padx=(8, 0))
        self.app._themed(open_btn, fg_color="idle", hover_color="idle_hover", text_color="text")

        self.filter_entry = ctk.CTkEntry(
            head,
            placeholder_text="Filter downloads...",
            width=170,
            height=30,
            corner_radius=15,
            fg_color=self.app.palette.surface_alt,
            text_color=self.app.palette.text,
            border_color=self.app.palette.idle,
        )
        self.app._themed(
            self.filter_entry,
            fg_color="surface_alt",
            text_color="text",
            border_color="idle",
        )
        self.filter_entry.pack(side="right")
        self.filter_entry.bind("<KeyRelease>", lambda _e: self.render())

        self.tasks_frame = ctk.CTkFrame(self.parent, fg_color="transparent")
        self.tasks_frame.grid(row=1, column=0, sticky="ew", padx=22, pady=(0, 4))
        self.tasks_frame.grid_columnconfigure(0, weight=1)
        self.tasks_frame.grid_remove()

        self.downloads_frame = ctk.CTkScrollableFrame(self.parent, fg_color=self.app.palette.bg)
        self.downloads_frame.grid(row=2, column=0, sticky="nsew", padx=14, pady=(4, 10))
        self.app._themed(self.downloads_frame, fg_color="bg")
        self._renderer = TrackListRenderer(
            self.app,
            self.downloads_frame,
            "downloads",
            on_loading=self._set_loading_status,
        )

    def invalidate(self) -> None:
        self._dirty = True

    def refresh(self) -> None:
        self.invalidate()
        self.render()

    def render_if_dirty(self) -> None:
        if self._dirty:
            self.render()

    def _list_downloaded_files(self) -> list[Path]:
        directory = self.app.config_model.ensure_download_dir()
        try:
            return [p for p in directory.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS]
        except OSError:
            return []

    def render(self) -> None:
        self._dirty = False
        self.refresh_tasks()
        files_with_stats = []
        for path in self._list_downloaded_files():
            try:
                files_with_stats.append((path, path.stat()))
            except OSError:
                continue
        files_with_stats.sort(key=lambda item: item[1].st_mtime, reverse=True)
        query = self.filter_entry.get().strip().casefold() if hasattr(self, "filter_entry") else ""
        if query:
            files_with_stats = [
                item for item in files_with_stats
                if query in item[0].stem.casefold()
            ]

        total_mb = sum(stat.st_size for _path, stat in files_with_stats) / (1024 * 1024)
        self._count_text = f"{len(files_with_stats)} tracks \u00b7 {total_mb:.0f} MB"
        self.downloads_count_label.configure(text=self._count_text)
        items: list[RenderedTrack] = []
        for path, stat in files_with_stats:
            size_mb = stat.st_size / (1024 * 1024)
            fake_track = Track(
                id=f"local:{path.name}",
                title=path.stem,
                artist="",
                duration=None,
                source="Local",
                webpage_url=str(path),
                thumbnail_url=None,
            )
            items.append(
                RenderedTrack(
                    key=str(path),
                    track=fake_track,
                    trailing=f"{size_mb:.1f} MB  \u00b7  {path.suffix.lstrip('.').upper()}",
                )
            )
        if self._renderer is not None:
            empty = (
                f"No downloaded files matching '{self.filter_entry.get().strip()}'"
                if query
                else "No downloaded music yet.\nHit the \u2193 button on a search result."
            )
            try:
                self._renderer.render(items, empty, scroll_key=f"downloads:{query}")
            except TypeError:
                self._renderer.render(items, empty)

    def _format_task_text(self, task: DownloadTask) -> str:
        status_text = task.status.value.capitalize()
        if task.status == DownloadStatus.DOWNLOADING:
            parts = [f"{task.progress.percent:.0f}%"]
            if task.progress.speed_label:
                parts.append(task.progress.speed_label)
            if task.progress.eta_label:
                parts.append(f"ETA {task.progress.eta_label}")
            detail = " · ".join(parts)
        elif task.status == DownloadStatus.PROCESSING:
            detail = "Converting audio..."
        elif task.status == DownloadStatus.FAILED:
            detail = f"Failed: {(task.error or 'error')[:48]}"
        else:
            detail = status_text
        return f"{table_text(task.track.title, 44)}  —  {detail}"

    def refresh_tasks(self) -> None:
        """Render active, queued, and failed/cancelled download tasks above completed files."""
        tasks_frame = getattr(self, "tasks_frame", None)
        manager = getattr(self.app, "download_manager", None)
        if tasks_frame is None or manager is None:
            return

        visible_tasks: list[DownloadTask] = [
            task
            for task in manager.all_tasks()
            if task.status != DownloadStatus.COMPLETED
        ][:6]
        if not visible_tasks:
            self._task_rows.clear()
            self._task_signature = []
            for child in tasks_frame.winfo_children():
                child.destroy()
            tasks_frame.grid_remove()
            return

        signature = [(task.track.id, task.status) for task in visible_tasks]
        if signature == self._task_signature and all(
            task.track.id in self._task_rows for task in visible_tasks
        ):
            for task in visible_tasks:
                _, lbl = self._task_rows[task.track.id]
                try:
                    if lbl.winfo_exists():
                        lbl.configure(text=self._format_task_text(task))
                except Exception:
                    pass
            return

        for child in tasks_frame.winfo_children():
            child.destroy()
        self._task_rows.clear()
        self._task_signature = signature

        tasks_frame.grid()
        font_fn = getattr(self.app, "_font", None)
        lbl_font = font_fn(12) if callable(font_fn) else ctk.CTkFont(size=12)
        btn_font = font_fn(11) if callable(font_fn) else ctk.CTkFont(size=11)

        for row_idx, task in enumerate(visible_tasks):
            card = ctk.CTkFrame(tasks_frame, corner_radius=8, fg_color=self.app.palette.surface_alt)
            card.grid(row=row_idx, column=0, sticky="ew", pady=(0, 4))
            card.grid_columnconfigure(0, weight=1)

            lbl = ctk.CTkLabel(
                card,
                text=self._format_task_text(task),
                anchor="w",
                font=lbl_font,
                text_color=self.app.palette.text,
            )
            lbl.grid(row=0, column=0, sticky="ew", padx=12, pady=6)
            self._task_rows[task.track.id] = (task.status, lbl)

            if task.status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING):
                btn = ctk.CTkButton(
                    card,
                    text="Cancel",
                    width=64,
                    height=24,
                    corner_radius=12,
                    font=btn_font,
                    fg_color=self.app.palette.idle,
                    hover_color=self.app.palette.idle_hover,
                    text_color=self.app.palette.text,
                    command=lambda tid=task.track.id: self._cancel_task(tid),
                )
                btn.grid(row=0, column=1, padx=(4, 10), pady=4)
            elif task.status in (DownloadStatus.FAILED, DownloadStatus.CANCELLED):
                btn = ctk.CTkButton(
                    card,
                    text="Retry",
                    width=64,
                    height=24,
                    corner_radius=12,
                    font=btn_font,
                    fg_color=self.app.palette.accent,
                    hover_color=self.app.palette.accent_hover,
                    text_color="#ffffff",
                    command=lambda tid=task.track.id: self._retry_task(tid),
                )
                btn.grid(row=0, column=1, padx=(4, 10), pady=4)

    def _cancel_task(self, track_id: str) -> None:
        manager = getattr(self.app, "download_manager", None)
        if manager is not None and manager.cancel(track_id):
            self.refresh_tasks()

    def _retry_task(self, track_id: str) -> None:
        manager = getattr(self.app, "download_manager", None)
        if manager is not None:
            manager.retry(track_id)
            self.refresh_tasks()

    def _set_loading_status(self, loading: bool) -> None:
        text = self._count_text + (" · Updating…" if loading else "")
        if self.downloads_count_label.cget("text") != text:
            self.downloads_count_label.configure(text=text)
