"""The 1920x1080 frame: the background, the window the app sits in, the labels.

The application is never shown edge to edge. It sits in a plain window on a
calm background, with a band left clear at the bottom for the subtitles, so a
line of text never covers the thing it is describing.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent

CANVAS = (1920, 1080)
APP_W, APP_H = 1600, 900            # the recorded viewport, laid in at 1:1
BAR_H = 40                          # the window's own top bar
WIN_X, WIN_Y = 160, 14
WIN_W, WIN_H = APP_W, BAR_H + APP_H
APP_X, APP_Y = WIN_X, WIN_Y + BAR_H
BAND_TOP = WIN_Y + WIN_H            # 954: everything below is the subtitle band
RADIUS = 14

BG = (247, 248, 250)
INK = (26, 26, 26)
MUTED = (107, 107, 107)
LINE = (228, 230, 234)
BRAND = (196, 31, 50)
WHITE = (255, 255, 255)

ADDRESS = "eduforge-aurak.vercel.app"

FONTS = [
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
FONTS_BOLD = [
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


@lru_cache(maxsize=32)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for path in (FONTS_BOLD if bold else FONTS):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


@lru_cache(maxsize=4)
def background() -> Image.Image:
    """The page colour with a very faint crimson wash across one corner."""
    base = Image.new("RGB", CANVAS, BG)
    wash = Image.new("RGB", CANVAS, BG)
    draw = ImageDraw.Draw(wash)
    w, h = CANVAS
    for i in range(0, w + h, 6):
        k = i / (w + h)
        strength = max(0.0, 0.055 * (1.0 - k * 2.1))
        if strength <= 0:
            continue
        colour = tuple(round(BG[c] + (BRAND[c] - BG[c]) * strength) for c in range(3))
        draw.line([(i, 0), (i - h, h)], fill=colour, width=7)
    return Image.blend(base, wash, 1.0)


@lru_cache(maxsize=8)
def chrome(address: str = ADDRESS) -> tuple[Image.Image, Image.Image]:
    """The window: a shadow and bar to paint under the app, and the rounded mask."""
    pad = 70
    size = (WIN_W + pad * 2, WIN_H + pad * 2)
    shadow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [pad, pad + 6, pad + WIN_W, pad + WIN_H + 6], radius=RADIUS, fill=(16, 24, 40, 46))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))

    window = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(window)
    draw.rounded_rectangle([pad, pad, pad + WIN_W, pad + WIN_H], radius=RADIUS, fill=WHITE + (255,))
    draw.line([(pad, pad + BAR_H), (pad + WIN_W, pad + BAR_H)], fill=LINE + (255,), width=1)
    for i in range(3):                       # three neutral dots, no traffic lights
        cx = pad + 22 + i * 20
        cy = pad + BAR_H // 2
        draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(214, 216, 220, 255))
    f = font(17)
    text_w = draw.textlength(address, font=f)
    draw.text((pad + WIN_W / 2 - text_w / 2, pad + BAR_H / 2 - 11), address, font=f, fill=MUTED + (255,))

    base = Image.alpha_composite(shadow, window)

    mask = Image.new("L", (WIN_W, WIN_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, WIN_W, WIN_H], radius=RADIUS, fill=255)
    # Only the bottom corners of the app area need rounding; the top is the bar.
    app_mask = mask.crop((0, BAR_H, WIN_W, WIN_H))
    return base, app_mask


@lru_cache(maxsize=4)
def sped_up_pill() -> Image.Image:
    """The label that says a stretch of waiting has been shortened."""
    f = font(22, bold=True)
    text = "Sped up"
    pad_x, pad_y = 18, 9
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    w = int(tmp.textlength(text, font=f)) + pad_x * 2
    h = 22 + pad_y * 2
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(pill)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=INK + (215,))
    d.text((pad_x, pad_y - 2), text, font=f, fill=WHITE + (255,))
    return pill


def compose(app: Image.Image, address: str = ADDRESS) -> Image.Image:
    """Lay one recorded frame into the window, on the background."""
    base, app_mask = chrome(address)
    out = background().copy()
    out.paste(base.convert("RGB"), (WIN_X - 70, WIN_Y - 70), base)
    if app.size != (APP_W, APP_H):
        app = app.resize((APP_W, APP_H), Image.LANCZOS)
    out.paste(app.convert("RGB"), (APP_X, APP_Y), app_mask)
    return out


def subtitle(canvas: Image.Image, lines: list[str]) -> Image.Image:
    """Burn one cue into the band under the window."""
    if not lines or not any(lines):
        return canvas
    f = font(38)
    draw = ImageDraw.Draw(canvas)
    line_h = 46
    widths = [draw.textlength(ln, font=f) for ln in lines]
    box_w = int(max(widths)) + 56
    box_h = line_h * len(lines) + 26
    x = (CANVAS[0] - box_w) // 2
    y = BAND_TOP + (CANVAS[1] - BAND_TOP - box_h) // 2

    plate = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    ImageDraw.Draw(plate).rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=12,
                                            fill=INK + (217,))
    canvas.paste(plate.convert("RGB"), (x, y), plate)

    d = ImageDraw.Draw(canvas)
    for i, line in enumerate(lines):
        tw = widths[i]
        d.text((CANVAS[0] / 2 - tw / 2, y + 13 + i * line_h), line, font=f, fill=WHITE)
    return canvas


def mark_sped_up(canvas: Image.Image) -> Image.Image:
    pill = sped_up_pill()
    canvas.paste(pill.convert("RGB"), (APP_X + APP_W - pill.width - 24, APP_Y + 24), pill)
    return canvas
