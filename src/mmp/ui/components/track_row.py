from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING, Callable

import customtkinter as ctk

from ...formatting import table_text
from ...thumbnails import THUMB_DISPLAY_SIZE

if TYPE_CHECKING:
    from ...app import MagicMusicPlayerApp
    from ...models import Track


def _get_tk_font(app: MagicMusicPlayerApp, widget: tk.Misc, size: int, weight: str = "normal"):
    tk_font_fn = getattr(app, "_tk_font", None)
    if callable(tk_font_fn):
        return tk_font_fn(size, weight, widget)
    font_fn = getattr(app, "_font", None)
    if callable(font_fn):
        return font_fn(size, weight)
    return ("Segoe UI", -abs(int(size)), weight)


def _get_icon_tk_font(app: MagicMusicPlayerApp, widget: tk.Misc, size: int):
    icon_tk_fn = getattr(app, "_icon_tk_font", None)
    if callable(icon_tk_fn):
        return icon_tk_fn(size, widget)
    if hasattr(app, "icons") and app.icons.available():
        return app.icons.font(size)
    return _get_tk_font(app, widget, size)


class _FlatIconButton(tk.Label):
    """Lightweight native Tk icon button without CTkCanvas/DrawEngine overhead."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        text: str,
        fg_color: str,
        hover_color: str,
        text_color: str,
        font,
        command: Callable[[], object] | None = None,
    ) -> None:
        self._base_bg = fg_color
        self._hover_bg = hover_color
        self._text_color = text_color
        self._command = command
        self._hovered = False
        super().__init__(
            parent,
            text=text,
            font=font,
            bg=fg_color,
            fg=text_color,
            bd=0,
            highlightthickness=0,
            padx=6,
            pady=3,
            cursor="hand2",
            anchor="center",
        )
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        super().configure(bg=self._hover_bg)

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        super().configure(bg=self._base_bg)

    def _on_click(self, _event=None) -> str:
        if self._command is not None:
            self._command()
        return "break"

    def invoke(self) -> None:
        if self._command is not None:
            self._command()

    def set_base_bg(self, color: str) -> None:
        if self._base_bg != color:
            self._base_bg = color
            if not self._hovered:
                super().configure(bg=color)

    def configure(self, cnf=None, **kwargs):
        tk_kwargs = dict(cnf or {})
        if "text_color" in kwargs:
            self._text_color = kwargs.pop("text_color")
            tk_kwargs["fg"] = self._text_color
        if "hover_color" in kwargs:
            self._hover_bg = kwargs.pop("hover_color")
            if self._hovered:
                tk_kwargs["bg"] = self._hover_bg
        if "fg_color" in kwargs:
            fg = kwargs.pop("fg_color")
            if fg != "transparent":
                self._base_bg = fg
                if not self._hovered:
                    tk_kwargs["bg"] = fg
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        tk_kwargs.update(kwargs)
        if tk_kwargs:
            return super().configure(**tk_kwargs)
        return None

    config = configure

    def cget(self, key: str):
        if key == "text_color":
            return self._text_color
        if key == "hover_color":
            return self._hover_bg
        if key == "fg_color":
            return self._base_bg
        return super().cget(key)


class TrackThumbLabel(tk.Label):
    """Lightweight thumbnail label supporting CTkImage and pixel-exact placeholders."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        placeholder_image: tk.PhotoImage | None,
        text: str,
        font,
        bg: str,
        fg: str,
        scaling: float = 1.0,
        appearance: str = "dark",
    ) -> None:
        self._placeholder_image = placeholder_image
        self._ctk_image = None
        self._scaling = scaling
        self._appearance = appearance
        self._bg = bg
        self._fg = fg
        super().__init__(
            parent,
            text=text,
            font=font,
            image=placeholder_image if placeholder_image is not None else "",
            compound="center" if placeholder_image is not None else "none",
            bg=bg,
            fg=fg,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            anchor="center",
        )

    def set_appearance(self, appearance: str, bg: str, fg: str) -> None:
        self._appearance = appearance
        updates = {}
        if self._bg != bg:
            self._bg = bg
            updates["bg"] = bg
        if self._fg != fg:
            self._fg = fg
            updates["fg"] = fg
        if self._ctk_image is not None:
            try:
                updates["image"] = self._ctk_image.create_scaled_photo_image(self._scaling, appearance)
            except Exception:
                pass
        if updates:
            super().configure(**updates)

    def configure(self, cnf=None, **kwargs):
        tk_kwargs = dict(cnf or {})
        if "fg_color" in kwargs:
            self._bg = kwargs.pop("fg_color")
            tk_kwargs["bg"] = self._bg
        if "text_color" in kwargs:
            self._fg = kwargs.pop("text_color")
            tk_kwargs["fg"] = self._fg
        if "image" in kwargs:
            img = kwargs.pop("image")
            if img is None:
                self._ctk_image = None
                if self._placeholder_image is not None:
                    tk_kwargs["image"] = self._placeholder_image
                    tk_kwargs["compound"] = "center"
                else:
                    tk_kwargs["image"] = ""
                    tk_kwargs["compound"] = "none"
            elif isinstance(img, ctk.CTkImage):
                self._ctk_image = img
                tk_kwargs["image"] = img.create_scaled_photo_image(self._scaling, self._appearance)
                tk_kwargs["compound"] = "none"
            else:
                self._ctk_image = None
                tk_kwargs["image"] = img
                tk_kwargs["compound"] = "none"
        tk_kwargs.update(kwargs)
        if tk_kwargs:
            return super().configure(**tk_kwargs)
        return None

    config = configure

    def cget(self, key: str):
        if key == "fg_color":
            return self._bg
        if key == "text_color":
            return self._fg
        if key == "image":
            return self._ctk_image
        return super().cget(key)


class TrackRow:
    """Component for a single interactive track row."""

    @staticmethod
    def create(
        app: MagicMusicPlayerApp,
        parent: ctk.CTkFrame,
        track: Track,
        context: str,
        index: int = 0,
        trailing: str | None = None,
    ) -> ctk.CTkFrame:
        pal = app.palette
        playing = app.current_track is not None and app.current_track.id == track.id
        initial_color = pal.accent_subtle if playing else pal.surface_alt
        state = {
            "hover": False,
            "heart_button": None,
            "track": track,
            "index": index,
            "trailing": trailing,
            "title_label": None,
            "artist_label": None,
            "duration_label": None,
            "actions_frame": None,
            "art_label": None,
            "art_url": track.thumbnail_url,
            "favorite": None,
            "favorite_color": None,
            "painted_color": initial_color,
            "palette_bg": pal.bg,
            "palette_surface_alt": pal.surface_alt,
            "palette_text": pal.text,
            "palette_muted": pal.muted,
            "palette_hover": pal.hover,
            "action_buttons": [],
        }

        row = ctk.CTkFrame(
            parent,
            corner_radius=8,
            border_width=0,
            bg_color=pal.bg,
            fg_color=initial_color,
        )
        row.grid(row=index, column=0, sticky="ew", pady=(0, 6), padx=(6, 10))
        row.grid_columnconfigure(1, weight=1)
        row.configure(cursor="hand2")

        def sync_surface_bg(bg_hex: str) -> None:
            for lbl_key in ("title_label", "artist_label", "duration_label"):
                lbl = state[lbl_key]
                if lbl is not None:
                    lbl.configure(bg=bg_hex)
            af = state["actions_frame"]
            if af is not None:
                af.configure(bg=bg_hex)
            for button in state["action_buttons"]:
                if hasattr(button, "set_base_bg"):
                    button.set_base_bg(bg_hex)

        def repaint() -> None:
            cur_pal = app.palette
            current = state["track"]
            is_playing = app.current_track is not None and app.current_track.id == current.id
            if is_playing:
                color = cur_pal.accent_subtle
            elif state["hover"]:
                color = cur_pal.hover
            else:
                color = cur_pal.surface_alt

            row_opts = {}
            if state["palette_bg"] != cur_pal.bg:
                row_opts["bg_color"] = cur_pal.bg
                state["palette_bg"] = cur_pal.bg
            if state["painted_color"] != color:
                row_opts["fg_color"] = color
                state["painted_color"] = color
                sync_surface_bg(color)
            if row_opts:
                row.configure(**row_opts)

            art_label = state["art_label"]
            if art_label is not None and (
                state["palette_surface_alt"] != cur_pal.surface_alt
                or state["palette_muted"] != cur_pal.muted
            ):
                if hasattr(art_label, "set_appearance"):
                    art_label.set_appearance(
                        getattr(app, "appearance", "dark"),
                        cur_pal.surface_alt,
                        cur_pal.muted,
                    )
                else:
                    art_label.configure(fg_color=cur_pal.surface_alt, text_color=cur_pal.muted)
                state["palette_surface_alt"] = cur_pal.surface_alt

            if state["palette_text"] != cur_pal.text:
                title_label = state["title_label"]
                if title_label is not None:
                    title_label.configure(fg=cur_pal.text)
                state["palette_text"] = cur_pal.text

            if state["palette_muted"] != cur_pal.muted:
                for label_key in ("artist_label", "duration_label"):
                    label = state[label_key]
                    if label is not None:
                        label.configure(fg=cur_pal.muted)
                state["palette_muted"] = cur_pal.muted

            if state["palette_hover"] != cur_pal.hover:
                for button in state["action_buttons"]:
                    button.configure(hover_color=cur_pal.hover)
                state["palette_hover"] = cur_pal.hover

            for button in state["action_buttons"]:
                if button is not state["heart_button"] and getattr(button, "_mmp_text_color", None) != cur_pal.muted:
                    button.configure(text_color=cur_pal.muted)
                    button._mmp_text_color = cur_pal.muted

            heart_button = state["heart_button"]
            if heart_button is not None:
                favorite = app.library.is_favorite(current.id)
                favorite_color = cur_pal.accent if favorite else cur_pal.muted
                if state["favorite"] != favorite or state["favorite_color"] != favorite_color:
                    options = {"text_color": favorite_color}
                    if state["favorite"] != favorite:
                        options["text"] = (
                            app.icons.glyph("heart_filled" if favorite else "heart")
                            if app.icons.available()
                            else app._glyph_or("heart_filled" if favorite else "heart")
                        )
                    heart_button.configure(**options)
                    state["favorite"] = favorite
                    state["favorite_color"] = favorite_color

        def on_play(_event=None) -> None:
            current = state["track"]
            if context == "downloads":
                app._play_local_file(current.webpage_url)
            elif context == "queue":
                app._jump_queue(state["index"])
            else:
                app._play_track(current)

        def on_hover_enter(_e=None) -> None:
            if state["hover"]:
                return
            state["hover"] = True
            cur_pal = app.palette
            is_playing = app.current_track is not None and app.current_track.id == state["track"].id
            target = cur_pal.accent_subtle if is_playing else cur_pal.hover
            if state["painted_color"] != target:
                row.configure(fg_color=target)
                state["painted_color"] = target
                sync_surface_bg(target)

        def on_hover_leave(event=None) -> None:
            if event is not None:
                try:
                    x, y = event.x_root, event.y_root
                    rx, ry = row.winfo_rootx(), row.winfo_rooty()
                    if rx <= x < rx + row.winfo_width() and ry <= y < ry + row.winfo_height():
                        return
                except Exception:
                    pass
            if not state["hover"]:
                return
            state["hover"] = False
            cur_pal = app.palette
            is_playing = app.current_track is not None and app.current_track.id == state["track"].id
            target = cur_pal.accent_subtle if is_playing else cur_pal.surface_alt
            if state["painted_color"] != target:
                row.configure(fg_color=target)
                state["painted_color"] = target
                sync_surface_bg(target)

        def on_context_menu(event=None) -> tk.Menu:
            if getattr(app, "_active_track_menu", None) is not None:
                try:
                    app._active_track_menu.destroy()
                except Exception:
                    pass
            menu = tk.Menu(
                app,
                tearoff=0,
                bg=app.palette.surface,
                fg=app.palette.text,
                activebackground=app.palette.accent,
                activeforeground="#ffffff",
                relief="flat",
                bd=1,
            )
            app._active_track_menu = menu
            current = state["track"]

            menu.add_command(
                label="Play Next",
                command=lambda: app._play_next(current),
            )
            menu.add_command(
                label="Add to Queue",
                command=lambda: app._enqueue_row(current),
            )
            menu.add_separator()

            menu.add_command(
                label="Copy Link",
                command=lambda: app._copy_link(current),
            )
            if current.webpage_url and current.webpage_url.startswith("http"):
                menu.add_command(
                    label="Open in Browser",
                    command=lambda: app._open_in_browser(current),
                )

            if context != "downloads" and current.artist and current.artist.strip():
                menu.add_command(
                    label="Search Artist",
                    command=lambda: app._search_artist(current.artist),
                )

            menu.add_separator()
            if context != "downloads":
                menu.add_command(
                    label="Download",
                    command=lambda: app._download_track(current),
                )
            else:
                menu.add_command(
                    label="Show in Explorer",
                    command=lambda: app._show_in_explorer(current.webpage_url),
                )
                menu.add_command(
                    label="Delete File",
                    command=lambda: app._delete_downloaded_file(current.webpage_url),
                )

            if context == "queue":
                menu.add_separator()
                menu.add_command(
                    label="Remove from Queue",
                    command=lambda: app._remove_queue_item(state["index"]),
                )

            if event is not None and hasattr(event, "x_root") and hasattr(event, "y_root"):
                menu.post(event.x_root, event.y_root)
            return menu

        def on_more_click(btn) -> None:
            m = on_context_menu(None)
            try:
                x = btn.winfo_rootx()
                y = btn.winfo_rooty() + btn.winfo_height() + 2
                m.post(x, y)
            except Exception:
                pass

        row.bind("<Enter>", on_hover_enter)
        row.bind("<Leave>", on_hover_leave)
        row.bind("<Button-1>", on_play)
        row.bind("<Button-3>", on_context_menu)

        # Art label
        make_track_art = getattr(app, "_make_track_art_label", None)
        if callable(make_track_art):
            art = make_track_art(row, track, THUMB_DISPLAY_SIZE)
        else:
            art = app._make_art_label(row, track, THUMB_DISPLAY_SIZE)
        art.grid(row=0, column=0, rowspan=2, padx=(10, 12), pady=8, sticky="ns")
        art.bind("<Button-1>", on_play)
        art.bind("<Button-3>", on_context_menu)
        state["art_label"] = art

        # Title
        title_label = tk.Label(
            row,
            text=table_text(track.title, 64),
            anchor="w",
            justify="left",
            font=_get_tk_font(app, row, 14, weight="bold"),
            bg=initial_color,
            fg=pal.text,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
        )
        title_label.grid(row=0, column=1, sticky="ew", pady=(9, 0))
        title_label.bind("<Button-1>", on_play)
        title_label.bind("<Button-3>", on_context_menu)
        state["title_label"] = title_label

        # Artist / subtitle
        if context == "downloads":
            subtitle_text = ""
        elif context == "search":
            subtitle_text = table_text(f"{track.artist}  ·  {track.source}", 52)
        else:
            subtitle_text = table_text(track.artist, 46)
        artist_label = tk.Label(
            row,
            text=subtitle_text,
            anchor="w",
            justify="left",
            font=_get_tk_font(app, row, 12),
            bg=initial_color,
            fg=pal.muted,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
        )
        artist_label.grid(row=1, column=1, sticky="ew", pady=(0, 9))
        artist_label.bind("<Button-1>", on_play)
        artist_label.bind("<Button-3>", on_context_menu)
        state["artist_label"] = artist_label

        # Duration / Trailing text
        side_text = (trailing or "") if context == "downloads" else track.duration_label
        duration_label = tk.Label(
            row,
            text=side_text,
            anchor="e",
            width=8 if context == "downloads" else 6,
            font=_get_tk_font(app, row, 11),
            bg=initial_color,
            fg=pal.muted,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
        )
        duration_label.grid(row=0, column=2, rowspan=2, padx=(4, 8))
        duration_label.bind("<Button-3>", on_context_menu)
        state["duration_label"] = duration_label

        # Actions
        actions = tk.Frame(row, bg=initial_color, bd=0, highlightthickness=0)
        actions.grid(row=0, column=3, rowspan=2, padx=(0, 10), pady=6)
        actions.bind("<Button-3>", on_context_menu)
        state["actions_frame"] = actions

        if context in ("search", "library"):
            favorite = app.library.is_favorite(track.id)
            heart = TrackRow._icon_button(
                app,
                actions,
                "heart_filled" if favorite else "heart",
                pal.accent if favorite else pal.muted,
                lambda: app._toggle_favorite(state["track"]),
                bg_color=initial_color,
            )
            state["heart_button"] = heart
            state["favorite"] = favorite
            state["favorite_color"] = pal.accent if favorite else pal.muted
            heart.pack(side="left", padx=2)
            state["action_buttons"].append(heart)

            more_btn = TrackRow._icon_button(
                app, actions, "more", pal.muted, lambda: on_more_click(more_btn), bg_color=initial_color
            )
            more_btn.pack(side="left", padx=2)
            state["action_buttons"].append(more_btn)

        elif context == "queue":
            more_btn = TrackRow._icon_button(
                app, actions, "more", pal.muted, lambda: on_more_click(more_btn), bg_color=initial_color
            )
            more_btn.pack(side="left", padx=2)
            state["action_buttons"].append(more_btn)

            remove_button = TrackRow._icon_button(
                app, actions, "close", pal.muted, lambda: app._remove_queue_item(state["index"]), bg_color=initial_color
            )
            remove_button.pack(side="left", padx=2)
            state["action_buttons"].append(remove_button)

        elif context == "downloads":
            more_btn = TrackRow._icon_button(
                app, actions, "more", pal.muted, lambda: on_more_click(more_btn), bg_color=initial_color
            )
            more_btn.pack(side="left", padx=2)
            state["action_buttons"].append(more_btn)

        hooks_by_context = getattr(app, "_row_repaint_hooks_by_context", None)
        row._mmp_state = state
        row._mmp_hidden = False
        row._mmp_repaint = repaint
        row._mmp_show_context_menu = on_context_menu
        row._mmp_track_id = track.id
        row._mmp_repaint_entry = (track.id, repaint)
        row._mmp_update = lambda new_track, new_index, new_trailing=None: TrackRow.update(
            app, row, new_track, context, new_index, new_trailing
        )
        if hooks_by_context is None:
            app._row_repaint_hooks.append(repaint)
        else:
            hooks_by_context.setdefault(context, []).append((track.id, repaint))
        return row

    @staticmethod
    def update(
        app: MagicMusicPlayerApp,
        row: ctk.CTkFrame,
        track: Track,
        context: str,
        index: int,
        trailing: str | None = None,
    ) -> None:
        """Update a retained row in place when its track or position changes."""
        state = row._mmp_state
        old_track = state["track"]
        old_index = state["index"]
        old_trailing = state["trailing"]
        if old_index != index or getattr(row, "_mmp_hidden", False):
            row.grid(row=index)
            row._mmp_hidden = False
        state["index"] = index
        if old_track == track and old_trailing == trailing:
            return

        state["track"] = track
        state["trailing"] = trailing
        row._mmp_track_id = track.id
        row._mmp_repaint_entry = (track.id, row._mmp_repaint)

        title_label = state["title_label"]
        artist_label = state["artist_label"]
        duration_label = state["duration_label"]
        if title_label is not None:
            title_label.configure(text=table_text(track.title, 64))
        if artist_label is not None:
            if context == "downloads":
                subtitle = ""
            elif context == "search":
                subtitle = table_text(f"{track.artist}  ·  {track.source}", 52)
            else:
                subtitle = table_text(track.artist, 46)
            artist_label.configure(text=subtitle)
        if duration_label is not None:
            side_text = (trailing or "") if context == "downloads" else track.duration_label
            duration_label.configure(text=side_text)

        if old_track.thumbnail_url != track.thumbnail_url:
            art = state["art_label"]
            if art is not None:
                art.configure(image=None, text=app.icons.glyph("music_note"))
                if track.thumbnail_url:
                    app._request_art(track, art, THUMB_DISPLAY_SIZE)
            state["art_url"] = track.thumbnail_url
        heart_button = state["heart_button"]
        if heart_button is not None:
            state["favorite"] = None
        row._mmp_repaint()

    @staticmethod
    def _icon_button(
        app: MagicMusicPlayerApp,
        parent: tk.Misc,
        glyph_name: str,
        color_val: str,
        command: Callable,
        *,
        bg_color: str | None = None,
    ) -> _FlatIconButton:
        text = app.icons.glyph(glyph_name) if app.icons.available() else app._glyph_or(glyph_name)
        button = _FlatIconButton(
            parent,
            text=text if text else "\u2022",
            fg_color=bg_color or app.palette.surface_alt,
            hover_color=app.palette.hover,
            text_color=color_val,
            font=_get_icon_tk_font(app, parent, 13),
            command=command,
        )
        button._mmp_text_color = color_val
        return button
