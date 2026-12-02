from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

import customtkinter as ctk

from ...search_entry import SearchEntryController
from ..components.track_row import TrackRow

if TYPE_CHECKING:
    from ...app import MagicMusicPlayerApp
    from ...models import Track


class SearchView:
    """Manages the music search interface and results list."""

    def __init__(self, app: MagicMusicPlayerApp, parent: ctk.CTkFrame) -> None:
        self.app = app
        self.parent = parent
        self._build_ui()

    def _build_ui(self) -> None:
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self.parent, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 6))
        top.grid_columnconfigure(0, weight=1)

        entry_wrap = ctk.CTkFrame(top, fg_color="transparent")
        entry_wrap.grid(row=0, column=0, padx=(0, 10), sticky="ew")
        entry_wrap.grid_columnconfigure(0, weight=1)

        self.search_var = tk.StringVar()
        small_pill_font = self.app._font(11)
        self.search_entry = ctk.CTkEntry(
            entry_wrap,
            textvariable=self.search_var,
            height=42,
            corner_radius=21,
            placeholder_text="Search music  \u00b7  Arabic supported",
            font=self.app._font(14),
            fg_color=self.app.palette.surface,
            text_color=self.app.palette.text,
            border_color=self.app.palette.idle,
            placeholder_text_color=self.app.palette.muted,
        )
        self.search_entry.grid(row=0, column=0, sticky="ew")
        self.app._themed(
            self.search_entry,
            fg_color="surface",
            text_color="text",
            border_color="idle",
            placeholder_text_color="muted",
        )

        self.clear_search_button = ctk.CTkButton(
            entry_wrap,
            text="\u2715",
            width=28,
            height=28,
            corner_radius=14,
            fg_color="transparent",
            hover_color=self.app.palette.hover,
            text_color=self.app.palette.muted,
            font=self.app._font(12, weight="bold"),
            command=self._on_clear_search,
        )
        self.clear_search_button.grid(row=0, column=1, padx=(6, 0))
        self.app._themed(self.clear_search_button, hover_color="hover", text_color="muted")

        self.search_controller = SearchEntryController(self.search_entry, self.search_var, on_change=self._on_search_text_changed)
        self.search_entry.bind("<Return>", lambda _event: self.app._on_search_return())
        self.search_entry.bind("<Shift-Return>", lambda _event: self.app._on_search_return(quick_play=True))

        self.search_button = ctk.CTkButton(
            top,
            text="Search",
            width=110,
            height=42,
            corner_radius=21,
            font=self.app._font(13, weight="bold"),
            fg_color=self.app.palette.accent,
            hover_color=self.app.palette.accent_hover,
            text_color="#ffffff",
            command=self.app._start_search,
        )
        self.search_button.grid(row=0, column=1)
        self.app._themed(self.search_button, fg_color="accent", hover_color="accent_hover")

        self.recent_frame = ctk.CTkFrame(top, fg_color="transparent")
        self.recent_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._recent_label = ctk.CTkLabel(
            self.recent_frame,
            text="Recent",
            font=small_pill_font,
            text_color=self.app.palette.muted,
        )
        self.app._themed(self._recent_label, text_color="muted")
        self._recent_buttons: list[ctk.CTkButton] = []
        self._clear_recent_button = ctk.CTkButton(
            self.recent_frame,
            text="Clear",
            width=44,
            height=26,
            corner_radius=13,
            font=small_pill_font,
            fg_color="transparent",
            hover_color=self.app.palette.hover,
            text_color=self.app.palette.muted,
            command=self.app._clear_recent_searches,
        )
        self.app._themed(self._clear_recent_button, hover_color="hover", text_color="muted")
        self._render_recent_searches()

        self.suggestions_frame = ctk.CTkFrame(top, fg_color="transparent")
        self.suggestions_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.suggestions_frame.grid_remove()

        self._suggest_label = ctk.CTkLabel(
            self.suggestions_frame,
            text="Suggestions",
            font=small_pill_font,
            text_color=self.app.palette.muted,
        )
        self.app._themed(self._suggest_label, text_color="muted")
        self._suggest_label.pack(side="left", padx=(2, 7))

        self._suggest_buttons: list[ctk.CTkButton] = []

        self.provider_progress_frame = ctk.CTkFrame(top, fg_color="transparent")
        self.provider_progress_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self._provider_labels: dict[str, ctk.CTkLabel] = {}
        for provider in ("YouTube", "YouTube Music", "SoundCloud"):
            label = ctk.CTkLabel(
                self.provider_progress_frame,
                text=provider,
                font=small_pill_font,
                text_color=self.app.palette.muted,
            )
            self.app._themed(label, text_color="muted")
            label.pack(side="left", padx=(2, 12))
            self._provider_labels[provider] = label
        self._provider_status: dict[str, tuple[str, int, float | None]] = {}

        self.results_frame = ctk.CTkScrollableFrame(self.parent, fg_color=self.app.palette.bg)
        self.results_frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=(4, 10))
        self.app._themed(self.results_frame, fg_color="bg")
        self._rows: dict[str, ctk.CTkFrame] = {}
        self._empty_label: ctk.CTkLabel | None = None
        self._empty_message: str | None = None
        self._chunk_gen: int = 0
        self._pending_chunk_after_id: str | None = None
        self._suggest_after_id: str | None = None

    def _render_recent_searches(self) -> None:
        if not hasattr(self, "recent_frame"):
            return
        queries = getattr(self.app, "recent_searches", [])[:5]
        if not queries:
            self.recent_frame.grid_remove()
            return
        self.recent_frame.grid()
        self._recent_label.pack(side="left", padx=(2, 7))
        self._clear_recent_button.pack(side="right", padx=(4, 0))
        while len(self._recent_buttons) < len(queries):
            button = ctk.CTkButton(
                self.recent_frame,
                text="",
                width=80,
                height=26,
                corner_radius=13,
                font=self.app._font(11),
                fg_color=self.app.palette.idle,
                hover_color=self.app.palette.idle_hover,
                text_color=self.app.palette.text,
            )
            self.app._themed(button, fg_color="idle", hover_color="idle_hover", text_color="text")
            self._recent_buttons.append(button)
        for index, button in enumerate(self._recent_buttons):
            if index < len(queries):
                query = queries[index]
                label = query if len(query) <= 22 else query[:19] + "…"
                button.configure(
                    text=label,
                    width=min(160, max(76, len(label) * 7 + 22)),
                    command=lambda value=query: self._use_recent_search(value),
                )
                button.pack(side="left", padx=(0, 5))
            else:
                button.pack_forget()

    def refresh_recent_searches(self) -> None:
        self._render_recent_searches()

    def _use_recent_search(self, query: str) -> None:
        self.search_controller.set_text(query)
        self.app._start_search()

    def _on_clear_search(self) -> None:
        if getattr(self.app, "search_future", None) and not self.app.search_future.done():
            self.app.search_future.cancel()
        if hasattr(self.app, "_cancel_pending_search_partial"):
            self.app._cancel_pending_search_partial()
        if hasattr(self, "reset_provider_status"):
            self.reset_provider_status()
        if hasattr(self, "search_button"):
            self.search_button.configure(state="normal", text="Search")

        if getattr(self, "_suggest_after_id", None) is not None:
            try:
                self.app.after_cancel(self._suggest_after_id)
            except Exception:
                pass
            self._suggest_after_id = None
        if hasattr(self, "suggestions_frame"):
            self.suggestions_frame.grid_remove()
        self.search_controller.clear()
        self.search_entry.focus_set()
        if hasattr(self, "_render_recent_searches"):
            self._render_recent_searches()

    def _on_search_text_changed(self, text: str) -> None:
        clean = text.strip()
        if getattr(self, "_suggest_after_id", None) is not None:
            try:
                self.app.after_cancel(self._suggest_after_id)
            except Exception:
                pass
            self._suggest_after_id = None

        if len(clean) < 2 or not getattr(self.app.config_model, "search_suggestions", True):
            if hasattr(self, "suggestions_frame"):
                self.suggestions_frame.grid_remove()
            if hasattr(self, "_render_recent_searches"):
                self._render_recent_searches()
            return

        self._suggest_after_id = self.app.after(220, lambda q=clean: self._request_suggestions(q))

    def _request_suggestions(self, query: str) -> None:
        self._suggest_after_id = None
        current_text = self.search_controller.text.strip()
        if current_text != query or len(query) < 2:
            return

        self.app.worker.submit(
            self.app.suggestion_service.get_suggestions(query, max_results=5),
            lambda future, q=query: self.app.dispatch(lambda: self._apply_suggestions(q, future)),
        )

    def _apply_suggestions(self, query: str, future) -> None:
        if self.search_controller.text.strip() != query:
            return
        try:
            suggestions = future.result()
        except Exception:
            suggestions = []

        if not suggestions:
            self.suggestions_frame.grid_remove()
            self._render_recent_searches()
            return

        self.recent_frame.grid_remove()
        self.suggestions_frame.grid()

        while len(self._suggest_buttons) < len(suggestions):
            button = ctk.CTkButton(
                self.suggestions_frame,
                text="",
                width=80,
                height=26,
                corner_radius=13,
                font=self.app._font(11),
                fg_color=self.app.palette.surface_alt,
                hover_color=self.app.palette.hover,
                text_color=self.app.palette.text,
            )
            self.app._themed(button, fg_color="surface_alt", hover_color="hover", text_color="text")
            self._suggest_buttons.append(button)

        for idx, btn in enumerate(self._suggest_buttons):
            if idx < len(suggestions):
                sug = suggestions[idx]
                label = sug if len(sug) <= 24 else sug[:21] + "…"
                btn.configure(
                    text=label,
                    width=min(180, max(76, len(label) * 7 + 22)),
                    command=lambda val=sug: self._use_recent_search(val),
                )
                btn.pack(side="left", padx=(0, 5))
            else:
                btn.pack_forget()

    def set_provider_status(self, provider: str, state: str, result_count: int = 0, duration: float | None = None) -> None:
        self._provider_status[provider] = (state, result_count, duration)
        label = self._provider_labels.get(provider)
        if label is None:
            return
        color = self.app.palette.muted
        if state == "searching":
            text = f"{provider} · searching"
            color = self.app.palette.accent
        elif state == "done" and result_count:
            text = f"{provider} · {result_count}"
            color = self.app.palette.text
        elif state == "done":
            text = f"{provider} · no matches"
        elif state == "failed":
            text = f"{provider} · unavailable"
        else:
            text = provider
        if label.cget("text") != text:
            label.configure(text=text, text_color=color)

    def reset_provider_status(self) -> None:
        for provider in self._provider_labels:
            self.set_provider_status(provider, "searching")

    def _cancel_pending_chunk(self) -> None:
        self._chunk_gen = getattr(self, "_chunk_gen", 0) + 1
        after_id = getattr(self, "_pending_chunk_after_id", None)
        if after_id is not None:
            try:
                self.app.after_cancel(after_id)
            except Exception:
                pass
            self._pending_chunk_after_id = None

    def render_results(self, tracks: list[Track], message: str | None = None) -> None:
        self._cancel_pending_chunk()
        hooks_by_context = getattr(self.app, "_row_repaint_hooks_by_context", None)
        if hooks_by_context is not None:
            hooks = hooks_by_context.setdefault("search", [])
            hooks.clear()
        else:
            self.app._row_repaint_hooks = []
        if message:
            self._discard_rows()
            self._empty_state(message)
            return
        if not tracks:
            self._discard_rows()
            self._empty_state("Search for a track to begin.\nResults appear here.")
            return
        self._clear_empty()
        target_keys = [track.webpage_url or track.id for track in tracks]
        target_keys_set = set(target_keys)

        retained: dict[str, ctk.CTkFrame] = {}
        pool: list[ctk.CTkFrame] = []
        for key, row in self._rows.items():
            if key in target_keys_set and key not in retained:
                retained[key] = row
            else:
                pool.append(row)

        new_rows: dict[str, ctk.CTkFrame] = {}
        for track in tracks:
            key = track.webpage_url or track.id
            if key in retained and key not in new_rows:
                new_rows[key] = retained[key]
        for track in tracks:
            key = track.webpage_url or track.id
            if key not in new_rows and pool:
                new_rows[key] = pool.pop()
        while pool:
            pool.pop().destroy()

        self._rows = new_rows

        gen = self._chunk_gen
        chunk_size = 20

        def render_slice(start_idx: int) -> None:
            if gen != self._chunk_gen:
                return
            end_idx = min(start_idx + chunk_size, len(tracks))
            for row_index in range(start_idx, end_idx):
                track = tracks[row_index]
                key = track.webpage_url or track.id
                row = self._rows.get(key)
                if row is None:
                    row = TrackRow.create(self.app, self.results_frame, track, context="search", index=row_index)
                    self._rows[key] = row
                else:
                    TrackRow.update(self.app, row, track, "search", row_index)
                    entry = getattr(row, "_mmp_repaint_entry", None)
                    if hooks_by_context is not None and entry is not None:
                        hooks_by_context["search"].append(entry)

            if end_idx < len(tracks):
                if hasattr(self.app, "after"):
                    self._pending_chunk_after_id = self.app.after(1, lambda: render_slice(end_idx))
                else:
                    render_slice(end_idx)
            else:
                self._pending_chunk_after_id = None

        # Render first batch synchronously so top results paint immediately
        render_slice(0)

    def _empty_state(self, message: str) -> None:
        if self._empty_label is not None and self._empty_message == message:
            return
        self._clear_empty()
        self._empty_message = message
        font_fn = getattr(self.app, "_font", None)
        font = font_fn(13) if callable(font_fn) else ctk.CTkFont(size=13)
        self._empty_label = ctk.CTkLabel(
            self.results_frame,
            text=message,
            font=font,
            text_color=self.app.palette.muted,
            justify="center",
        )
        self.app._themed(self._empty_label, text_color="muted")
        self._empty_label.grid(row=0, column=0, sticky="nsew", pady=60)

    def _clear_empty(self) -> None:
        if self._empty_label is not None:
            self._empty_label.destroy()
        self._empty_label = None
        self._empty_message = None

    def _discard_rows(self) -> None:
        self._cancel_pending_chunk()
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
