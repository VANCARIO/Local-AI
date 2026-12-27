"""Dark matte/crimson corporate theme for LOCAL AI.

Contains:
  * palette constants and APP_* metadata (for the About dialog);
  * apply_theme() — patches CustomTkinter's ThemeManager palette;
  * GradientButton — canvas button with gradient body, glowing outline and
    three state-coded variants (primary red, secondary dark/white outline,
    cpsai dark/gold glow); compatible with the subset of the CTkButton API
    used by app.py (configure text/state, cget state/text, invoke, bind);
  * GlowFrame — CustomTkinter frame painted with a matte charcoal gradient
    and subtle dark-crimson radial corner glows.

No network access, no external assets: all gradients are generated locally
with Pillow and cached by size.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Tuple

import customtkinter as ctk
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageTk

# ---------------------------------------------------------------------------
# Application metadata (About dialog, docs)
# ---------------------------------------------------------------------------
APP_NAME = "LOCAL AI"
APP_VERSION = "1.0.0"
APP_RELEASE_DATE = "2026-12-27"
APP_AUTHOR = "VANCARIO"
APP_REPO_URL = "https://github.com/VANCARIO/Local-AI"
APP_LICENSE = "MIT License"

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BG_DEEP = "#141417"
BG_BASE = "#1B1B1F"
PANEL = "#1E1E24"
PANEL_TOP = "#22222A"
INPUT_BG = "#18181D"
BORDER = "#2C2C35"
BORDER_SOFT = "#3A3A46"
TEXT = "#F2F2F5"
TEXT_DIM = "#B4B4C0"
TEXT_MUTED = "#8C8C9A"
CRIMSON = "#D32F2F"
CRIMSON_DARK = "#B71C1C"
CRIMSON_DEEP = "#2D1216"
CRIMSON_BRIGHT = "#FF5252"
CRIMSON_HOVER = "#E53935"
GOLD = "#FFC107"
GOLD_SOFT = "#FFE08A"
WHITE = "#FFFFFF"

PALETTE = {
    "bg_deep": BG_DEEP,
    "bg_base": BG_BASE,
    "panel": PANEL,
    "panel_top": PANEL_TOP,
    "input": INPUT_BG,
    "border": BORDER,
    "border_soft": BORDER_SOFT,
    "text": TEXT,
    "text_dim": TEXT_DIM,
    "text_muted": TEXT_MUTED,
    "crimson": CRIMSON,
    "crimson_dark": CRIMSON_DARK,
    "crimson_deep": CRIMSON_DEEP,
    "crimson_bright": CRIMSON_BRIGHT,
    "crimson_hover": CRIMSON_HOVER,
    "gold": GOLD,
    "gold_soft": GOLD_SOFT,
    "white": WHITE,
}


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    color = color.strip().lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def _interp_stops(stops, t: float) -> Tuple[int, int, int]:
    if t <= stops[0][1]:
        return hex_to_rgb(stops[0][0])
    for i in range(1, len(stops)):
        c0, t0 = stops[i - 1]
        c1, t1 = stops[i]
        if t <= t1:
            local = (t - t0) / max(1e-9, t1 - t0)
            r0, g0, b0 = hex_to_rgb(c0)
            r1, g1, b1 = hex_to_rgb(c1)
            return (
                int(round(r0 + (r1 - r0) * local)),
                int(round(g0 + (g1 - g0) * local)),
                int(round(b0 + (b1 - b0) * local)),
            )
    return hex_to_rgb(stops[-1][0])


# ---------------------------------------------------------------------------
# CustomTkinter theme patching
# ---------------------------------------------------------------------------
_THEME_APPLIED = False


def apply_theme() -> None:
    """Switch CustomTkinter to the dark matte/crimson palette (idempotent)."""
    global _THEME_APPLIED
    ctk.set_appearance_mode("dark")
    if not _THEME_APPLIED:
        ctk.set_default_color_theme("dark-blue")
        _THEME_APPLIED = True

    theme = ctk.ThemeManager.theme

    def set_section(section: str, **values: Any) -> None:
        if section not in theme or not isinstance(theme[section], dict):
            theme[section] = {}
        theme[section].update(values)

    set_section("CTk", fg_color=BG_DEEP)
    set_section("CTkToplevel", fg_color=BG_DEEP)
    set_section("CTkFrame", fg_color=PANEL, top_fg_color=PANEL_TOP, border_color=BORDER)
    set_section("CTkLabel", text_color=TEXT)
    set_section(
        "CTkButton",
        fg_color=PANEL_TOP,
        hover_color="#2E2E38",
        border_color="#9A5A60",
        text_color=WHITE,
        text_color_disabled=TEXT_MUTED,
    )
    set_section(
        "CTkEntry",
        fg_color=INPUT_BG,
        border_color=BORDER_SOFT,
        text_color=TEXT,
        placeholder_text_color=TEXT_MUTED,
    )
    set_section(
        "CTkCheckBox",
        fg_color=CRIMSON,
        border_color="#9A5A60",
        hover_color=CRIMSON_HOVER,
        checkmark_color=WHITE,
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section(
        "CTkSwitch",
        fg_color=BORDER,
        progress_color=CRIMSON,
        button_color=TEXT,
        button_hover_color=WHITE,
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section(
        "CTkRadioButton",
        fg_color=CRIMSON,
        border_color="#9A5A60",
        hover_color=CRIMSON_HOVER,
        checkmark_color=WHITE,
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section("CTkProgressBar", fg_color=BORDER, progress_color=CRIMSON)
    set_section(
        "CTkSlider",
        fg_color=BORDER,
        progress_color=CRIMSON,
        button_color=CRIMSON_BRIGHT,
        button_hover_color="#FF7777",
    )
    set_section(
        "CTkOptionMenu",
        fg_color=INPUT_BG,
        button_color="#25252D",
        button_hover_color="#33333E",
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section(
        "CTkComboBox",
        fg_color=INPUT_BG,
        border_color=BORDER_SOFT,
        button_color="#25252D",
        button_hover_color="#33333E",
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section("CTkScrollbar", button_color="#4A4A58", button_hover_color="#6A6A7A")
    set_section(
        "CTkSegmentedButton",
        fg_color=PANEL,
        selected_color=CRIMSON_DARK,
        selected_hover_color=CRIMSON_HOVER,
        unselected_color=PANEL_TOP,
        unselected_hover_color="#2D2D37",
        text_color=TEXT,
        text_color_disabled=TEXT_MUTED,
    )
    set_section(
        "CTkTextbox",
        fg_color=INPUT_BG,
        border_color=BORDER,
        text_color=TEXT,
        scrollbar_button_color="#4A4A58",
        scrollbar_button_hover_color="#6A6A7A",
    )
    set_section("CTkScrollableFrame", label_fg_color="#1B1B20")
    set_section("DropdownMenu", fg_color=PANEL, hover_color="#3A1F24", text_color=TEXT)


# ---------------------------------------------------------------------------
# Background resolution for transparent-cornered canvas widgets
# ---------------------------------------------------------------------------
def _normalize_color(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (tuple, list)):
        if len(value) == 2:
            value = value[1]  # dark appearance mode
        elif value:
            value = value[-1]
        else:
            return None
    if not isinstance(value, str) or not value:
        return None
    if value.lower() == "transparent":
        return None
    return value


def resolve_bg(widget: Any) -> str:
    """Best-effort solid background colour behind a widget."""
    current = widget
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        try:
            if hasattr(current, "_apply_appearance_mode"):
                raw = current.cget("fg_color")
                try:
                    raw = current._apply_appearance_mode(raw)
                except Exception:
                    pass
                color = _normalize_color(raw)
                if color:
                    return color
                current = getattr(current, "master", None)
                continue
        except Exception:
            pass
        try:
            color = _normalize_color(current.cget("background"))
            if color:
                return color
        except Exception:
            pass
        try:
            color = _normalize_color(current.cget("bg"))
            if color:
                return color
        except Exception:
            pass
        current = getattr(current, "master", None)
    return BG_BASE


# ---------------------------------------------------------------------------
# Button rendering (Pillow -> ImageTk)
# ---------------------------------------------------------------------------
def _button_style(variant: str, state: str, hover: bool, pressed: bool):
    """Returns (stops, border, border_width, glow_color, glow_alpha, glow_radius,
    text_color, pad)."""
    if state == "disabled":
        if variant == "cpsai":
            return (
                [("#1D1A12", 0.0), ("#15130E", 1.0)],
                "#6B5A22",
                2.0,
                (255, 193, 7),
                35,
                2.5,
                "#9E9168",
                3,
            )
        if variant == "primary":
            return (
                [("#21161A", 0.0), ("#371A1E", 1.0)],
                "#5C3439",
                1.5,
                (211, 47, 47),
                25,
                2.0,
                "#C4A9AD",
                2,
            )
        return (
            [("#1A1A20", 0.0), ("#15151A", 1.0)],
            "#3E3E4A",
            1.4,
            (160, 160, 180),
            0,
            2.0,
            "#9A9AA8",
            2,
        )

    if variant == "primary":
        if pressed:
            stops = [("#2D1216", 0.0), ("#8E1418", 0.55), ("#B71C1C", 1.0)]
            border, glow_alpha, text = "#D32F2F", 60, WHITE
        elif hover:
            stops = [("#5E1216", 0.0), ("#C62828", 0.5), ("#E53935", 1.0)]
            border, glow_alpha, text = "#FF7A7A", 135, WHITE
        else:
            stops = [("#4A1014", 0.0), ("#B71C1C", 0.55), ("#D32F2F", 1.0)]
            border, glow_alpha, text = "#FF5252", 95, WHITE
        return (stops, border, 1.6, (255, 60, 60), glow_alpha, 3.0, text, 2)

    if variant == "cpsai":
        if pressed:
            stops = [("#221C0E", 0.0), ("#18150E", 1.0)]
            border, glow_alpha, text = "#E0A800", 150, GOLD_SOFT
        elif hover:
            stops = [("#352C14", 0.0), ("#1F1A0F", 1.0)]
            border, glow_alpha, text = "#FFD54F", 255, "#FFF0B8"
        else:
            stops = [("#2A2414", 0.0), ("#18150E", 1.0)]
            border, glow_alpha, text = "#FFC107", 195, "#FFE8A3"
        return (stops, border, 2.0, (255, 193, 7), glow_alpha, 4.0, text, 3)

    # secondary / inactive: dark body, white text, lit contour
    if pressed:
        stops = [("#15151A", 0.0), ("#22222B", 1.0)]
        border, glow_alpha, text = CRIMSON, 75, WHITE
    elif hover:
        stops = [("#343440", 0.0), ("#1F1F27", 1.0)]
        border, glow_alpha, text = "#FF6B6B", 130, WHITE
    else:
        stops = [("#2A2A34", 0.0), ("#19191F", 1.0)]
        border, glow_alpha, text = "#B56A70", 65, WHITE
    return (stops, border, 1.4, (255, 82, 82), glow_alpha, 2.8, text, 2)


@lru_cache(maxsize=512)
def _render_button_image(
    variant: str,
    state: str,
    hover: bool,
    pressed: bool,
    width: int,
    height: int,
    radius: int,
) -> Image.Image:
    width = max(4, int(width))
    height = max(4, int(height))
    stops, border, border_w, glow_rgb, glow_alpha, glow_radius, _text, pad = (
        _button_style(variant, state, hover, pressed)
    )
    if width < 2 * pad + 6 or height < 2 * pad + 6:
        pad = 0

    scale = 3
    W, H = width * scale, height * scale
    x0, y0 = pad * scale, pad * scale
    x1, y1 = W - pad * scale - 1, H - pad * scale - 1
    r = max(0, min(radius, (height - 2 * pad) // 2)) * scale

    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    if glow_alpha > 0 and pad > 0:
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rounded_rectangle(
            [x0, y0, x1, y1], radius=r, fill=glow_rgb + (glow_alpha,)
        )
        glow = glow.filter(ImageFilter.GaussianBlur(glow_radius * scale))
        image = Image.alpha_composite(image, glow)

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)

    gradient = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gradient)
    for yy in range(y0, y1 + 1):
        t = (yy - y0) / max(1, y1 - y0)
        rr, gg, bb = _interp_stops(stops, t)
        gd.line([(0, yy), (W, yy)], fill=(rr, gg, bb, 255))

    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    body.paste(gradient, (0, 0), mask)
    image = Image.alpha_composite(image, body)

    # Subtle top highlight to give the button a soft bevel.
    highlight = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(highlight)
    hd.rounded_rectangle(
        [x0 + scale, y0 + scale, x1 - scale, y1 - scale],
        radius=max(0, r - scale),
        outline=(255, 255, 255, 42),
        width=max(1, scale // 2),
    )
    highlight.putalpha(ImageChops.multiply(highlight.getchannel("A"), mask))
    highlight.putalpha(highlight.getchannel("A").point(lambda p: int(p * 0.55)))
    image = Image.alpha_composite(image, highlight)

    # Border / contour.
    border_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_layer)
    bd.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=r,
        outline=hex_to_rgb(border) + (255,),
        width=max(1, int(round(border_w * scale))),
    )
    image = Image.alpha_composite(image, border_layer)

    return image.resize((width, height), Image.Resampling.LANCZOS)


class GradientButton(tk.Canvas):
    """Canvas button with gradient/glow styling and a CTkButton-like API.

    Variants: ``primary`` (red gradient + red contour), ``secondary``
    (dark body, white text, lit contour), ``cpsai`` (dark body + gold glow).
    """

    def __init__(
        self,
        master: Any,
        width: int = 140,
        height: int = 28,
        text: str = "CTkButton",
        command: Any = None,
        variant: str = "secondary",
        state: str = "normal",
        font: Any = None,
        corner_radius: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        self._variant = variant if variant in ("primary", "secondary", "cpsai") else "secondary"
        self._text = str(text)
        self._command = command
        self._btn_state = "disabled" if str(state).lower() == "disabled" else "normal"
        self._font_spec = font or ("Segoe UI", 12, "bold")
        self._req_w = int(width)
        self._req_h = int(height)
        if corner_radius is None:
            corner_radius = min(9, max(4, int(height) // 3))
        self._radius = int(corner_radius)
        self._hover = False
        self._pressed = False
        self._draw_w = self._req_w
        self._draw_h = self._req_h
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._img_item = None
        self._text_shadow_item = None
        self._text_item = None

        # Colors and other CTkButton-only kwargs are accepted for drop-in
        # compatibility but ignored: variants own the visual language.
        for ignored in (
            "fg_color",
            "hover_color",
            "border_color",
            "text_color",
            "text_color_disabled",
            "bg_color",
            "border_width",
            "border_spacing",
            "background_corner_colors",
            "image",
            "compound",
            "anchor",
            "round_width_to_even_numbers",
            "round_height_to_even_numbers",
            "textvariable",
        ):
            kwargs.pop(ignored, None)

        super().__init__(
            master,
            width=self._req_w,
            height=self._req_h,
            highlightthickness=0,
            bd=0,
            bg=resolve_bg(master),
            cursor="hand2" if self._btn_state == "normal" else "arrow",
            takefocus=0,
            **kwargs,
        )

        self._img_item = self.create_image(0, 0, anchor="nw")
        self._text_shadow_item = self.create_text(
            0, 0, anchor="center", text=self._text, font=self._font_spec, fill="#0B0B0E"
        )
        self._text_item = self.create_text(
            0, 0, anchor="center", text=self._text, font=self._font_spec, fill=WHITE
        )

        self.bind("<Configure>", self._on_configure, add="+")
        self.bind("<Enter>", self._on_enter, add="+")
        self.bind("<Leave>", self._on_leave, add="+")
        self.bind("<ButtonPress-1>", self._on_press, add="+")
        self.bind("<ButtonRelease-1>", self._on_release, add="+")

        self._render()

    # -- rendering ---------------------------------------------------------
    def _render(self) -> None:
        if not self.winfo_exists():
            return
        w = max(4, int(self._draw_w))
        h = max(4, int(self._draw_h))
        state = self._btn_state
        hover = self._hover and state == "normal"
        pressed = self._pressed and hover
        try:
            img = _render_button_image(
                self._variant, state, hover, pressed, w, h, self._radius
            )
            self._photo = ImageTk.PhotoImage(img, master=self)
            self.itemconfigure(self._img_item, image=self._photo)
            self.coords(self._img_item, 0, 0)
            _stops, _b, _bw, _grgb, _ga, _grd, text_color, _pad = _button_style(
                self._variant, state, hover, pressed
            )
            try:
                self.configure(bg=resolve_bg(self.master))
            except Exception:
                pass
            for item, dy, color in (
                (self._text_shadow_item, 1, "#0B0B0E"),
                (self._text_item, 0, text_color),
            ):
                self.itemconfigure(
                    item,
                    text=self._text,
                    font=self._font_spec,
                    fill=color if item == self._text_item else "#0B0B0E",
                )
                self.coords(item, w / 2.0, h / 2.0 - 0.5 + dy)
            if state == "disabled":
                self.itemconfigure(self._text_shadow_item, state="hidden")
            else:
                self.itemconfigure(self._text_shadow_item, state="normal")
        except Exception:
            pass

    def _on_configure(self, event: Any) -> None:
        w, h = int(event.width), int(event.height)
        if w > 1 and h > 1 and (w, h) != (self._draw_w, self._draw_h):
            self._draw_w, self._draw_h = w, h
            self._render()

    def _inside(self, event: Any) -> bool:
        try:
            return 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        except Exception:
            return False

    def _on_enter(self, _event: Any = None) -> None:
        self._hover = True
        self._render()

    def _on_leave(self, _event: Any = None) -> None:
        self._hover = False
        self._pressed = False
        self._render()

    def _on_press(self, event: Any) -> None:
        if self._btn_state != "normal":
            return
        self._pressed = True
        self._hover = self._inside(event)
        self._render()

    def _on_release(self, event: Any) -> None:
        if self._btn_state != "normal":
            return
        was_pressed = self._pressed
        self._pressed = False
        self._hover = self._inside(event)
        self._render()
        if was_pressed and self._hover and callable(self._command):
            self._command()

    # -- compatibility API -------------------------------------------------
    def configure(self, require_redraw: bool = False, **kwargs: Any) -> Any:  # type: ignore[override]
        # Tk itself calls configure(cnf=...) internally; pass only real Tk
        # options through to Canvas.
        draw = False
        redraw_only = False
        variant = kwargs.pop("variant", None)
        if variant is not None and variant != self._variant:
            self._variant = variant if variant in ("primary", "secondary", "cpsai") else "secondary"
            draw = True
        if "state" in kwargs:
            raw = str(kwargs.pop("state")).lower()
            new_state = "disabled" if raw == "disabled" else "normal"
            if new_state != self._btn_state:
                self._btn_state = new_state
                self._pressed = False
                try:
                    super().configure(cursor="hand2" if new_state == "normal" else "arrow")
                except Exception:
                    pass
                draw = True
        if "text" in kwargs:
            text = kwargs.pop("text")
            if text is not None:
                self._text = str(text)
                draw = True
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "font" in kwargs:
            self._font_spec = kwargs.pop("font") or self._font_spec
            draw = True
        if "variant" in kwargs:
            kwargs.pop("variant")
        if "corner_radius" in kwargs:
            radius = kwargs.pop("corner_radius")
            if radius is not None:
                self._radius = int(radius)
                draw = True
        resized = False
        if "width" in kwargs:
            try:
                nw = int(kwargs["width"])
                if nw > 0:
                    self._req_w = nw
                    self._draw_w = nw
                    kwargs["width"] = nw
                    resized = True
            except Exception:
                pass
        if "height" in kwargs:
            try:
                nh = int(kwargs["height"])
                if nh > 0:
                    self._req_h = nh
                    self._draw_h = nh
                    kwargs["height"] = nh
                    resized = True
            except Exception:
                pass
        for ignored in (
            "fg_color",
            "hover_color",
            "border_color",
            "text_color",
            "text_color_disabled",
            "bg_color",
            "border_width",
            "border_spacing",
            "background_corner_colors",
            "image",
            "compound",
            "anchor",
        ):
            kwargs.pop(ignored, None)
        if kwargs:
            # Real Tk options (cnf, cursor, ...).
            result = super().configure(**kwargs)
        else:
            result = None
        if draw or resized:
            self._render()
        return result

    config = configure  # type: ignore[assignment]

    def cget(self, key: str) -> Any:  # type: ignore[override]
        if key == "state":
            return self._btn_state
        if key == "text":
            return self._text
        if key == "variant":
            return self._variant
        if key == "width":
            return self._req_w
        if key == "height":
            return self._req_h
        return super().cget(key)

    def invoke(self) -> Any:
        if self._btn_state == "normal" and callable(self._command):
            return self._command()
        return None


# ---------------------------------------------------------------------------
# Gradient + radial glow frame
# ---------------------------------------------------------------------------
@lru_cache(maxsize=32)
def _render_glow_background(
    width: int,
    height: int,
    radius: int,
    top_color: str,
    bottom_color: str,
    glow_rgb: Tuple[int, int, int],
    glow_alpha: int,
    corners: Tuple[str, ...],
    border_color: Optional[str] = None,
    border_width: int = 0,
) -> Image.Image:
    width = max(1, int(width))
    height = max(1, int(height))
    base = Image.new("RGB", (width, height), hex_to_rgb(top_color))
    draw = ImageDraw.Draw(base)
    top_rgb = hex_to_rgb(top_color)
    bottom_rgb = hex_to_rgb(bottom_color)
    for y in range(height):
        t = y / max(1, height - 1)
        draw.line(
            [(0, y), (width, y)],
            fill=(
                int(round(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t)),
                int(round(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t)),
                int(round(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t)),
            ),
        )
    base_rgba = base.convert("RGBA")

    if glow_alpha > 0 and corners:
        # Radial falloff: white at centre -> black at rim (inverted radial).
        radial = ImageOps.invert(Image.radial_gradient("L"))
        gw = max(96, int(width * 0.62))
        gh = max(96, int(height * 0.62))
        tw, th = gw * 2, gh * 2
        tile = radial.resize((tw, th), Image.Resampling.BILINEAR)
        tile = tile.point(lambda p: int((p / 255.0) ** 2.4 * glow_alpha))
        crops = {
            "tl": ((tw // 2, th // 2, tw, th), (0, 0)),
            "tr": ((0, th // 2, tw // 2, th), (width - gw, 0)),
            "bl": ((tw // 2, 0, tw, th // 2), (0, height - gh)),
            "br": ((0, 0, tw // 2, th // 2), (width - gw, height - gh)),
        }
        for corner in corners:
            if corner not in crops:
                continue
            box, pos = crops[corner]
            alpha = tile.crop(box)
            layer = Image.new("RGBA", (gw, gh), glow_rgb + (0,))
            layer.putalpha(alpha)
            base_rgba.paste(layer, pos, layer)

    if border_width > 0 and border_color:
        ImageDraw.Draw(base_rgba).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=min(radius, width // 2, height // 2),
            outline=hex_to_rgb(border_color) + (255,),
            width=border_width,
        )

    if radius > 0:
        mask = Image.new("L", (width, height), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=min(radius, width // 2, height // 2),
            fill=255,
        )
        alpha = ImageChops.multiply(base_rgba.getchannel("A"), mask)
        base_rgba.putalpha(alpha)
    return base_rgba


class GlowFrame(ctk.CTkFrame):
    """CTkFrame with charcoal gradient and subtle dark-crimson corner glows."""

    def __init__(
        self,
        master: Any,
        *,
        top_color: str = "#151518",
        bottom_color: str = BG_BASE,
        glow_color: str = CRIMSON,
        glow_alpha: int = 40,
        glow_corners: Tuple[str, ...] = ("tl", "tr", "bl", "br"),
        corner_radius: int = 0,
        border_width: int = 0,
        border_color: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        kwargs.pop("fg_color", None)
        kwargs.pop("bg_color", None)
        super().__init__(
            master,
            corner_radius=corner_radius,
            border_width=0,
            fg_color=top_color,
            **kwargs,
        )
        self._glow_top = top_color
        self._glow_bottom = bottom_color
        self._glow_rgb = hex_to_rgb(glow_color)
        self._glow_alpha = int(glow_alpha)
        self._glow_corners = tuple(glow_corners)
        self._glow_radius = int(corner_radius)
        self._glow_border_width = int(border_width)
        self._glow_border_color = border_color
        self._glow_photo: Optional[ImageTk.PhotoImage] = None
        self._glow_last_size: Tuple[int, int] = (0, 0)
        self._glow_after_id: Optional[str] = None
        self.bind("<Configure>", self._on_glow_configure, add="+")

    def _draw(self, no_color_updates: bool = False) -> None:  # type: ignore[override]
        super()._draw(no_color_updates)
        try:
            w = int(getattr(self, "_current_width", 0) or 0)
            h = int(getattr(self, "_current_height", 0) or 0)
        except Exception:
            w = h = 0
        if w > 1 and h > 1:
            self._paint_glow(w, h)

    def _on_glow_configure(self, event: Any) -> None:
        w, h = int(event.width), int(event.height)
        if w <= 1 or h <= 1:
            return
        if (w, h) == self._glow_last_size:
            return
        if self._glow_after_id is not None:
            try:
                self.after_cancel(self._glow_after_id)
            except Exception:
                pass
        self._glow_after_id = self.after_idle(lambda ww=w, hh=h: self._paint_glow(ww, hh))

    def _paint_glow(self, width: int, height: int) -> None:
        if not self.winfo_exists():
            return
        width, height = max(2, int(width)), max(2, int(height))
        self._glow_after_id = None
        try:
            img = _render_glow_background(
                width,
                height,
                self._glow_radius,
                self._glow_top,
                self._glow_bottom,
                self._glow_rgb,
                self._glow_alpha,
                self._glow_corners,
                self._glow_border_color,
                self._glow_border_width,
            )
            self._glow_photo = ImageTk.PhotoImage(img, master=self)
            self._canvas.delete("theme_glow")
            self._canvas.create_image(
                0, 0, anchor="nw", image=self._glow_photo, tags="theme_glow"
            )
            self._canvas.tag_raise("theme_glow")
            self._glow_last_size = (width, height)
        except Exception:
            pass


__all__ = [
    "APP_NAME",
    "APP_VERSION",
    "APP_RELEASE_DATE",
    "APP_AUTHOR",
    "APP_REPO_URL",
    "APP_LICENSE",
    "PALETTE",
    "BG_DEEP",
    "BG_BASE",
    "PANEL",
    "PANEL_TOP",
    "INPUT_BG",
    "BORDER",
    "BORDER_SOFT",
    "TEXT",
    "TEXT_DIM",
    "TEXT_MUTED",
    "CRIMSON",
    "CRIMSON_DARK",
    "CRIMSON_DEEP",
    "CRIMSON_BRIGHT",
    "CRIMSON_HOVER",
    "GOLD",
    "GOLD_SOFT",
    "WHITE",
    "hex_to_rgb",
    "apply_theme",
    "resolve_bg",
    "GradientButton",
    "GlowFrame",
]
