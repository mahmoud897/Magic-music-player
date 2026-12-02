from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import TYPE_CHECKING

import customtkinter as ctk

from ...player import EQ_MIN_GAIN, EQ_PRESETS, normalize_eq_gains
from ...theme import accent_names

if TYPE_CHECKING:
    from ...app import MagicMusicPlayerApp

EQ_FREQ_LABELS = ("31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k")


class SettingsDialog:
    """Toplevel modal dialog for MMP configuration."""

    @classmethod
    def show(cls, app: MagicMusicPlayerApp) -> None:
        dialog = ctk.CTkToplevel(app)
        dialog.title("Settings")
        dialog.geometry("640x700")
        dialog.transient(app)
        dialog.grab_set()
        dialog.configure(fg_color=app.palette.surface)

        themed_elements: list[tuple[object, dict[str, str]]] = []

        def register_themed(widget: object, **mapping: str) -> object:
            themed_elements.append((widget, mapping))
            return widget

        def update_dialog_palette() -> None:
            pal = app.palette
            dialog.configure(fg_color=pal.surface)
            for widget, mapping in themed_elements:
                try:
                    if not getattr(widget, "winfo_exists", lambda: True)():
                        continue
                except Exception:
                    continue
                opts = {}
                for opt, token in mapping.items():
                    val = getattr(pal, token, None)
                    if val is not None:
                        opts[opt] = val
                if opts:
                    try:
                        widget.configure(**opts)
                    except Exception:
                        pass

        # Scrollable container for all settings sections
        body = ctk.CTkScrollableFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        body.grid_columnconfigure(1, weight=1)

        # Variables
        appearance_var = tk.StringVar(value=app.appearance.capitalize())
        accent_var = tk.StringVar(value=app.accent_name)
        download_dir_var = tk.StringVar(value=str(app.config_model.download_dir))
        format_var = tk.StringVar(value=app.config_model.audio_format)
        quality_var = tk.StringVar(value=str(app.config_model.audio_quality_kbps))
        norm_var = tk.BooleanVar(value=bool(getattr(app.config_model, "volume_normalization", False)))
        stream_cache_var = tk.BooleanVar(value=bool(getattr(app.config_model, "enable_stream_cache", True)))
        cache_limit_var = tk.StringVar(value=f"{int(getattr(app.config_model, 'cache_max_mb', 1024))} MB")
        quick_play_var = tk.BooleanVar(value=bool(getattr(app.config_model, "quick_play_on_enter", False)))
        suggestions_var = tk.BooleanVar(value=bool(getattr(app.config_model, "search_suggestions", True)))
        karaoke_var = tk.BooleanVar(value=bool(getattr(app.config_model, "auto_karaoke_scroll", True)))

        section_font = app._font(14, weight="bold")
        font_12 = app._font(12)
        font_11 = app._font(11)
        font_10 = app._font(10)
        font_13_bold = app._font(13, weight="bold")
        font_13 = app._font(13)

        # ---------------- 1. Appearance section ----------------
        lbl_app = register_themed(
            ctk.CTkLabel(body, text="Appearance", anchor="w", font=section_font, text_color=app.palette.text),
            text_color="text",
        )
        lbl_app.grid(row=0, column=0, padx=18, pady=(16, 4), sticky="w")

        appearance_menu = register_themed(
            ctk.CTkOptionMenu(
                body,
                values=["Dark", "Light"],
                variable=appearance_var,
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        appearance_menu.grid(row=1, column=1, padx=(0, 18), pady=4, sticky="w")

        lbl_acc = register_themed(
            ctk.CTkLabel(body, text="Accent color", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_acc.grid(row=2, column=0, padx=18, pady=4, sticky="w")

        accent_menu = register_themed(
            ctk.CTkOptionMenu(
                body,
                values=list(accent_names()),
                variable=accent_var,
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        accent_menu.grid(row=3, column=1, padx=(0, 18), pady=4, sticky="w")

        def preview_theme(*_args) -> None:
            app.appearance = appearance_var.get().lower()
            app.accent_name = accent_var.get()
            app.library.set_setting("appearance", app.appearance)
            app.library.set_setting("accent", app.accent_name)
            app._apply_theme()
            update_dialog_palette()

        appearance_menu.configure(command=preview_theme)
        accent_menu.configure(command=preview_theme)

        # ---------------- 2. Downloads section ----------------
        lbl_dl = register_themed(
            ctk.CTkLabel(body, text="Downloads", anchor="w", font=section_font, text_color=app.palette.text),
            text_color="text",
        )
        lbl_dl.grid(row=4, column=0, padx=18, pady=(16, 4), sticky="w")

        lbl_folder = register_themed(
            ctk.CTkLabel(body, text="Folder", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_folder.grid(row=5, column=0, padx=18, pady=4, sticky="w")
        entry_dl = register_themed(
            ctk.CTkEntry(
                body,
                textvariable=download_dir_var,
                fg_color=app.palette.surface_alt,
                text_color=app.palette.text,
                border_color=app.palette.idle,
            ),
            fg_color="surface_alt",
            text_color="text",
            border_color="idle",
        )
        entry_dl.grid(row=5, column=1, padx=(0, 8), pady=4, sticky="ew")

        def pick_dir() -> None:
            selected = filedialog.askdirectory(initialdir=download_dir_var.get())
            if selected:
                download_dir_var.set(selected)

        browse_button = register_themed(
            ctk.CTkButton(
                body,
                text="Browse",
                width=90,
                command=pick_dir,
                fg_color=app.palette.idle,
                hover_color=app.palette.idle_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            hover_color="idle_hover",
            text_color="text",
        )
        browse_button.grid(row=5, column=2, padx=(0, 18), pady=4)

        lbl_fmt = register_themed(
            ctk.CTkLabel(body, text="Format", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_fmt.grid(row=6, column=0, padx=18, pady=4, sticky="w")

        menu_fmt = register_themed(
            ctk.CTkOptionMenu(
                body,
                values=["mp3", "m4a"],
                variable=format_var,
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        menu_fmt.grid(row=6, column=1, padx=(0, 18), pady=4, sticky="w")

        lbl_bit = register_themed(
            ctk.CTkLabel(body, text="Bitrate", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_bit.grid(row=7, column=0, padx=18, pady=4, sticky="w")

        menu_bit = register_themed(
            ctk.CTkOptionMenu(
                body,
                values=["128", "192", "256"],
                variable=quality_var,
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        menu_bit.grid(row=7, column=1, padx=(0, 18), pady=4, sticky="w")

        # ---------------- 3. Playback & Behavior section ----------------
        lbl_behavior = register_themed(
            ctk.CTkLabel(body, text="Playback & Behavior", anchor="w", font=section_font, text_color=app.palette.text),
            text_color="text",
        )
        lbl_behavior.grid(row=8, column=0, padx=18, pady=(16, 4), sticky="w")

        cache_switch = register_themed(
            ctk.CTkSwitch(
                body,
                text="Cache streamed tracks (for instant replay & offline)",
                variable=stream_cache_var,
                progress_color=app.palette.accent,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            progress_color="accent",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        cache_switch.grid(row=9, column=0, columnspan=2, padx=18, pady=4, sticky="w")

        cache_action_frame = ctk.CTkFrame(body, fg_color="transparent")
        cache_action_frame.grid(row=10, column=0, columnspan=2, padx=18, pady=(2, 6), sticky="w")

        cache_size_mb = app.cache_manager.get_cache_size_mb()
        lbl_cache_size = register_themed(
            ctk.CTkLabel(
                cache_action_frame,
                text=f"Cache storage: {cache_size_mb:.1f} MB",
                font=font_12,
                text_color=app.palette.muted,
            ),
            text_color="muted",
        )
        lbl_cache_size.pack(side="left", padx=(0, 12))

        def on_clear_cache() -> None:
            app.cache_manager.clear_cache()
            lbl_cache_size.configure(text="Cache storage: 0.0 MB")
            app.toast("Cache cleared.")

        btn_clear_cache = register_themed(
            ctk.CTkButton(
                cache_action_frame,
                text="Clear Cache",
                width=86,
                height=26,
                corner_radius=13,
                font=font_11,
                fg_color=app.palette.idle,
                hover_color=app.palette.idle_hover,
                text_color=app.palette.text,
                command=on_clear_cache,
            ),
            fg_color="idle",
            hover_color="idle_hover",
            text_color="text",
        )
        btn_clear_cache.pack(side="left", padx=(0, 12))

        lbl_cache_limit = register_themed(
            ctk.CTkLabel(
                cache_action_frame,
                text="Limit:",
                font=font_12,
                text_color=app.palette.muted,
            ),
            text_color="muted",
        )
        lbl_cache_limit.pack(side="left", padx=(0, 6))

        cache_limit_menu = register_themed(
            ctk.CTkOptionMenu(
                cache_action_frame,
                values=["256 MB", "512 MB", "1024 MB", "2048 MB", "4096 MB"],
                variable=cache_limit_var,
                width=110,
                height=26,
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        cache_limit_menu.pack(side="left")

        quick_play_switch = register_themed(
            ctk.CTkSwitch(
                body,
                text="Quick-play first result on search Enter",
                variable=quick_play_var,
                progress_color=app.palette.accent,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            progress_color="accent",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        quick_play_switch.grid(row=11, column=0, columnspan=2, padx=18, pady=4, sticky="w")

        suggestions_switch = register_themed(
            ctk.CTkSwitch(
                body,
                text="Show search suggestions while typing",
                variable=suggestions_var,
                progress_color=app.palette.accent,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            progress_color="accent",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        suggestions_switch.grid(row=12, column=0, columnspan=2, padx=18, pady=4, sticky="w")

        karaoke_switch = register_themed(
            ctk.CTkSwitch(
                body,
                text="Auto-scroll & center karaoke lyrics",
                variable=karaoke_var,
                progress_color=app.palette.accent,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            progress_color="accent",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        karaoke_switch.grid(row=13, column=0, columnspan=2, padx=18, pady=4, sticky="w")

        # Audio Normalization
        lbl_norm = register_themed(
            ctk.CTkLabel(body, text="Volume Normalization", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_norm.grid(row=14, column=0, padx=18, pady=4, sticky="w")

        norm_switch = register_themed(
            ctk.CTkSwitch(
                body,
                text="Auto volume (dynaudnorm)",
                variable=norm_var,
                progress_color=app.palette.accent,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            progress_color="accent",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        norm_switch.grid(row=14, column=1, padx=(0, 18), pady=4, sticky="w")

        # ---------------- 4. Equalizer section ----------------
        lbl_eq = register_themed(
            ctk.CTkLabel(body, text="Equalizer", anchor="w", font=section_font, text_color=app.palette.text),
            text_color="text",
        )
        lbl_eq.grid(row=15, column=0, padx=18, pady=(16, 4), sticky="w")

        eq_preset_var = tk.StringVar(value=app.library.get_setting("eq_preset", "Flat"))
        preset_values = [*EQ_PRESETS.keys(), "Custom"]
        if eq_preset_var.get() not in preset_values:
            eq_preset_var.set("Custom")

        preset_row = ctk.CTkFrame(body, fg_color="transparent")
        preset_row.grid(row=16, column=0, columnspan=3, sticky="ew", padx=18, pady=(0, 8))
        lbl_preset = register_themed(
            ctk.CTkLabel(preset_row, text="Preset", anchor="w", text_color=app.palette.text),
            text_color="text",
        )
        lbl_preset.pack(side="left")
        eq_sliders: list[ctk.CTkSlider] = []

        def apply_preset(choice: str) -> None:
            gains = EQ_PRESETS.get(choice)
            if gains is None:
                return
            for slider, gain in zip(eq_sliders, gains):
                slider.set(gain)
            app.active_eq_gains = normalize_eq_gains(gains)
            app.player.set_equalizer(gains)

        def on_slider_changed(_value: float) -> None:
            gains = [float(slider.get()) for slider in eq_sliders]
            app.active_eq_gains = normalize_eq_gains(gains)
            app.player.set_equalizer(gains)
            if eq_preset_var.get() != "Custom":
                eq_preset_var.set("Custom")

        preset_menu = register_themed(
            ctk.CTkOptionMenu(
                preset_row,
                values=preset_values,
                variable=eq_preset_var,
                command=lambda choice: (eq_preset_var.set(choice), apply_preset(choice)),
                fg_color=app.palette.idle,
                button_color=app.palette.accent,
                button_hover_color=app.palette.accent_hover,
                text_color=app.palette.text,
            ),
            fg_color="idle",
            button_color="accent",
            button_hover_color="accent_hover",
            text_color="text",
        )
        preset_menu.pack(side="left", padx=(10, 0))

        bands_frame = ctk.CTkFrame(body, fg_color="transparent")
        bands_frame.grid(row=17, column=0, columnspan=3, sticky="ew", padx=18, pady=(0, 16))
        for band_index, freq_label in enumerate(EQ_FREQ_LABELS):
            band = ctk.CTkFrame(bands_frame, fg_color="transparent")
            band.grid(row=0, column=band_index, padx=4, sticky="n")
            slider = register_themed(
                ctk.CTkSlider(
                    band,
                    orientation="vertical",
                    height=120,
                    from_=EQ_MIN_GAIN,
                    to=12.0,
                    number_of_steps=48,
                    command=on_slider_changed,
                    progress_color=app.palette.accent,
                    button_color=app.palette.accent,
                    button_hover_color=app.palette.accent_hover,
                ),
                progress_color="accent",
                button_color="accent",
                button_hover_color="accent_hover",
            )
            slider.set(app.active_eq_gains[band_index] if band_index < len(app.active_eq_gains) else 0.0)
            slider.grid(row=0, column=0)
            lbl_f = register_themed(
                ctk.CTkLabel(band, text=freq_label, font=font_10, text_color=app.palette.muted),
                text_color="muted",
            )
            lbl_f.grid(row=1, column=0, pady=(4, 0))
            eq_sliders.append(slider)

        # ---------------- Footer (Pinned Save / Cancel) ----------------
        footer = ctk.CTkFrame(dialog, fg_color="transparent")
        footer.pack(fill="x", padx=18, pady=(8, 14))

        def save_and_close() -> None:
            app.config_model.download_dir = Path(download_dir_var.get()).expanduser()
            app.config_model.audio_format = format_var.get()
            app.config_model.audio_quality_kbps = int(quality_var.get())
            app.config_model.volume_normalization = bool(norm_var.get())
            app.config_model.enable_stream_cache = bool(stream_cache_var.get())
            try:
                app.config_model.cache_max_mb = int(cache_limit_var.get().split()[0])
            except (TypeError, ValueError):
                pass
            app.config_model.quick_play_on_enter = bool(quick_play_var.get())
            app.config_model.search_suggestions = bool(suggestions_var.get())
            app.config_model.auto_karaoke_scroll = bool(karaoke_var.get())
            app.config_model.save()
            app.config_model.ensure_download_dir()
            app.cache_manager.max_size_bytes = app.config_model.cache_max_mb * 1024 * 1024
            app.cache_manager.evict_if_needed()
            app.downloads_view.invalidate()
            app.player.set_volume_normalization(app.config_model.volume_normalization)

            gains = [float(slider.get()) for slider in eq_sliders]
            app.active_eq_gains = normalize_eq_gains(gains)
            app.library.set_setting("eq_preset", eq_preset_var.get())
            app.library.set_setting("eq_gains", ",".join(f"{gain:.1f}" for gain in app.active_eq_gains))

            app.toast("Settings saved.")
            dialog.destroy()

        save_button = register_themed(
            ctk.CTkButton(
                footer,
                text="Save",
                width=96,
                height=36,
                corner_radius=18,
                font=font_13_bold,
                fg_color=app.palette.accent,
                hover_color=app.palette.accent_hover,
                text_color="#ffffff",
                command=save_and_close,
            ),
            fg_color="accent",
            hover_color="accent_hover",
        )
        save_button.pack(side="right", padx=(8, 0))

        cancel_button = register_themed(
            ctk.CTkButton(
                footer,
                text="Cancel",
                width=96,
                height=36,
                corner_radius=18,
                font=font_13,
                fg_color=app.palette.idle,
                hover_color=app.palette.idle_hover,
                text_color=app.palette.text,
                command=dialog.destroy,
            ),
            fg_color="idle",
            hover_color="idle_hover",
            text_color="text",
        )
        cancel_button.pack(side="right")
