"""Render official 1080p 30fps Hollywood cinema trailers for BREED (DE & EN).

Outputs:
  - BREED_Trailer_DE.mp4 (1920x1080, 30fps, H.264 High yuv420p, AAC 48kHz stereo 192kbps)
  - BREED_Trailer_EN.mp4 (1920x1080, 30fps, H.264 High yuv420p, AAC 48kHz stereo 192kbps)
  - preview_frames/de_*.png & preview_frames/en_*.png for visual verification

Pure Pillow + NumPy piped directly to imageio_ffmpeg rawvideo RGB24 pipe.
"""
import argparse
import math
import os
import subprocess
import sys
import time
import imageio_ffmpeg
import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H = 1920, 1080
FPS = 30
DURATION = 74.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 2220 frames
BAR_SCOPE = 132  # 2.39:1 anamorphic cinema bars (1920 x 816 active)
PLAY_URL = "https://play.google.com/store/apps/details?id=com.reeware.android.breed"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
PREVIEW_DIR = os.path.join(BASE_DIR, "preview_frames")
os.makedirs(PREVIEW_DIR, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

# Audio-synced event timestamps (must match build_audio.py!)
TRACKER_PINGS = [11.35, 12.55, 13.65, 14.55, 15.32, 15.98, 16.52, 16.98, 17.36, 17.68, 17.95, 18.18]
ACID_RIFLE_BURSTS = [(28.25, 6), (29.55, 5), (31.05, 7), (32.45, 5), (33.70, 6)]
COLOSSUS_STOMPS = [36.85, 38.95, 40.95]
TANK_BOOMS = [44.50, 48.10]
HANGAR_RIFLES = [(42.95, 6), (45.35, 8), (46.55, 5), (47.45, 7)]
HANGAR_ARCS = [43.75, 46.85]
MONTAGE_SEGMENTS = [
    (57.50, 58.35, "corridor_stalkers",    (0.73, 0.56), (0.76, 0.55), 1.32, 1.56, (170, 90, 255)),
    (58.35, 59.05, "acid_ambush",          (0.72, 0.53), (0.76, 0.52), 1.28, 1.54, (110, 255, 80)),
    (59.05, 59.65, "pyro_vs_colossus",     (0.38, 0.42), (0.37, 0.39), 1.36, 1.66, (255, 135, 40)),
    (59.65, 60.15, "siege_battle_wide",    (0.65, 0.48), (0.68, 0.46), 1.32, 1.62, (255, 180, 70)),
    (60.15, 60.60, "thumbnail_keyart",     (0.46, 0.48), (0.42, 0.46), 1.22, 1.48, (140, 255, 120)),
    (60.60, 61.05, "marine_last_stand",    (0.41, 0.39), (0.40, 0.37), 1.52, 1.88, (255, 55, 55)),
    (61.05, 61.45, "acid_ambush",          (0.34, 0.53), (0.37, 0.52), 1.42, 1.74, (255, 220, 120)),
    (61.45, 62.90, "blade_reaper_closeup", (0.49, 0.41), (0.46, 0.36), 1.06, 1.72, (70, 175, 255)),
]


# ---------------------------------------------------------------------------
# Easing & math helpers
# ---------------------------------------------------------------------------

def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def smoothstep(x: float) -> float:
    u = clamp01(x)
    return u * u * (3.0 - 2.0 * u)


def ease_out_cubic(x: float) -> float:
    u = clamp01(x)
    return 1.0 - (1.0 - u) ** 3


def ease_in_out(x: float) -> float:
    u = clamp01(x)
    return 0.5 - 0.5 * math.cos(math.pi * u)


def load_bahn(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype("C:/Windows/Fonts/bahnschrift.ttf", size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def load_mono(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    fn = "consolab.ttf" if bold else "consola.ttf"
    return ImageFont.truetype(f"C:/Windows/Fonts/{fn}", size)


# ---------------------------------------------------------------------------
# Color Grading, Glow Sprites, Film Grain & Fast Compositing
# ---------------------------------------------------------------------------

def grade_teal_amber(img_rgb: Image.Image, target_w: int = 2112) -> Image.Image:
    """One-time Hollywood cold teal-and-amber horror DI grade + crisp upscale."""
    sw, sh = img_rgb.size
    th = int(round(sh * (target_w / sw)))
    im = img_rgb.resize((target_w, th), Image.Resampling.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=1.1, percent=68, threshold=3))
    arr = np.array(im, dtype=np.float32) / 255.0

    # Gentle S-curve contrast crushing deep blacks slightly
    arr = np.clip((arr - 0.022) / 0.968, 0.0, 1.0)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # Split toning: cool steel-teal shadows, subtle warm amber highlights (preserving neon acid/violet accents!)
    sh_w = np.clip((0.42 - lum) / 0.42, 0.0, 1.0) ** 1.4 * 0.065
    hi_w = np.clip((lum - 0.58) / 0.42, 0.0, 1.0) ** 1.3 * 0.055
    arr[:, :, 0] = arr[:, :, 0] - sh_w * 0.65 + hi_w * 0.85
    arr[:, :, 1] = arr[:, :, 1] + sh_w * 0.18 + hi_w * 0.22
    arr[:, :, 2] = arr[:, :, 2] + sh_w * 0.62 - hi_w * 0.35

    # Slight saturation punch
    lum2 = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2])[:, :, None]
    arr = lum2 + (arr - lum2) * 1.09
    return Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8))


def make_glow_sprite(size: int, power: float = 2.4, aspect_x: float = 1.0) -> np.ndarray:
    """Return float32 [H_s, W_s] radial glow mask in [0..1]."""
    hw = int(size * aspect_x)
    hh = size
    y = np.linspace(-1.0, 1.0, hh, dtype=np.float32)[:, None]
    x = np.linspace(-1.0, 1.0, hw, dtype=np.float32)[None, :]
    r = np.sqrt(x * x + y * y)
    m = np.clip(1.0 - r, 0.0, 1.0) ** power
    return m


def stamp_glow_add(frame: np.ndarray, sprite: np.ndarray, cx: float, cy: float,
                   rgb: tuple[float, float, float], intensity: float):
    """Fast additive stamp of precomputed radial glow mask onto uint8 [H, W, 3] frame."""
    if intensity <= 0.004:
        return
    sh, sw = sprite.shape
    x0 = int(round(cx - sw * 0.5))
    y0 = int(round(cy - sh * 0.5))
    x1 = x0 + sw
    y1 = y0 + sh
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = min(W, x1), min(H, y1)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    sx0, sy0 = fx0 - x0, fy0 - y0
    sx1, sy1 = sx0 + (fx1 - fx0), sy0 + (fy1 - fy0)
    m = sprite[sy0:sy1, sx0:sx1]
    patch = frame[fy0:fy1, fx0:fx1].astype(np.uint16)
    for c in range(3):
        val = rgb[c] * intensity
        if val > 0.5:
            patch[:, :, c] += (m * val).astype(np.uint16)
    frame[fy0:fy1, fx0:fx1] = np.minimum(patch, 255).astype(np.uint8)


def resize_rgba_safe(im: Image.Image, scale: float, sx: float = 0.0, sy: float = 0.0) -> np.ndarray:
    """Safely zoom+shake a WxH RGBA image without ever producing out-of-bounds box coords."""
    iw, ih = im.size
    sc = max(1.0, float(scale))
    bw = min(float(iw), iw / sc)
    bh = min(float(ih), ih / sc)
    bx0 = max(0.0, min(iw - bw, (iw - bw) * 0.5 + sx))
    by0 = max(0.0, min(ih - bh, (ih - bh) * 0.5 + sy))
    return np.array(im.resize((W, H), Image.Resampling.BILINEAR, box=(bx0, by0, bx0 + bw, by0 + bh)), dtype=np.uint8)


def stamp_rgba_tight(frame: np.ndarray, item: tuple[np.ndarray, int, int], dx: int = 0, dy: int = 0, alpha_mul: float = 1.0):
    arr, x0, y0 = item
    stamp_rgba(frame, arr, x0 + dx, y0 + dy, alpha_mul)


def pack_tight_rgba(im: Image.Image) -> tuple[np.ndarray, int, int]:
    bb = im.getbbox()
    if bb is None:
        return np.zeros((1, 1, 4), dtype=np.uint8), 0, 0
    return np.array(im.crop(bb), dtype=np.uint8), bb[0], bb[1]


def stamp_rgba(frame: np.ndarray, rgba: np.ndarray, x0: int, y0: int, alpha_mul: float = 1.0):
    """Fast bounded alpha composite of uint8 RGBA sprite onto uint8 [H, W, 3] frame (fixed-point uint16)."""
    if alpha_mul <= 0.003:
        return
    sh, sw, _ = rgba.shape
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = min(W, x0 + sw), min(H, y0 + sh)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    sx0, sy0 = fx0 - x0, fy0 - y0
    sx1, sy1 = sx0 + (fx1 - fx0), sy0 + (fy1 - fy0)
    src = rgba[sy0:sy1, sx0:sx1]
    if alpha_mul >= 0.997:
        a = src[:, :, 3:4].astype(np.uint16)
    else:
        a = ((src[:, :, 3:4].astype(np.uint16) * int(round(alpha_mul * 256.0))) >> 8)
    inv_a = 255 - a
    dst = frame[fy0:fy1, fx0:fx1].astype(np.uint16)
    frame[fy0:fy1, fx0:fx1] = ((dst * inv_a + src[:, :, :3].astype(np.uint16) * a + 127) // 255).astype(np.uint8)


def apply_chroma_aberration(frame: np.ndarray, shift_px: int, y0: int = 0, y1: int = H):
    """Fast RGB horizontal channel split on active slice."""
    s = int(abs(shift_px))
    if s < 1:
        return
    sl = frame[y0:y1]
    r = sl[:, :, 0].copy()
    b = sl[:, :, 2].copy()
    sl[:, s:, 0] = r[:, :-s]
    sl[:, :-s, 2] = b[:, s:]


def crop_ken_burns(img: Image.Image, cx: float, cy: float, zoom: float,
                   shake_x_px: float = 0.0, shake_y_px: float = 0.0) -> tuple[np.ndarray, tuple[float, float, float, float]]:
    """Sub-pixel smooth Pillow C crop+resize to 1920x1080 returning (rgb_array, box)."""
    sw, sh = img.size
    target_ar = W / H
    src_ar = sw / sh
    if src_ar >= target_ar:
        base_h = float(sh)
        base_w = base_h * target_ar
    else:
        base_w = float(sw)
        base_h = base_w / target_ar
    bw = base_w / zoom
    bh = base_h / zoom
    # Convert screen-pixel shake to source pixel shift
    dsx = shake_x_px * (bw / W)
    dsy = shake_y_px * (bh / H)
    px = cx * sw + dsx
    py = cy * sh + dsy
    bx0 = max(0.0, min(sw - bw, px - bw * 0.5))
    by0 = max(0.0, min(sh - bh, py - bh * 0.5))
    box = (bx0, by0, bx0 + bw, by0 + bh)
    out = img.resize((W, H), Image.Resampling.BILINEAR, box=box)
    return np.array(out, dtype=np.uint8), box


def map_norm_to_screen(nx: float, ny: float, sw: int, sh: int,
                       box: tuple[float, float, float, float]) -> tuple[float, float]:
    bx0, by0, bx1, by1 = box
    sx = (nx * sw - bx0) / (bx1 - bx0) * W
    sy = (ny * sh - by0) / (by1 - by0) * H
    return sx, sy


def decay_shake(t: float, events: list[float], amp: float, rate: float = 9.0, freq: float = 47.0) -> tuple[float, float]:
    sx, sy = 0.0, 0.0
    for te in events:
        dt = t - te
        if 0.0 <= dt < 0.9:
            e = amp * math.exp(-dt * rate)
            sx += e * math.sin(dt * freq * 2.0 * math.pi + te * 11.3)
            sy += e * 0.72 * math.cos(dt * (freq * 1.29) * 2.0 * math.pi + te * 7.1)
    return sx, sy


# ---------------------------------------------------------------------------
# Particles (Spores, Acid Droplets, Motion-Streaked Fire Embers)
# ---------------------------------------------------------------------------

def make_particles(count: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    return {
        "x": rng.uniform(0.0, W, count).astype(np.float32),
        "y": rng.uniform(120.0, H - 120.0, count).astype(np.float32),
        "vx": rng.uniform(-1.0, 1.0, count).astype(np.float32),
        "vy": rng.uniform(-1.0, 1.0, count).astype(np.float32),
        "sz": rng.uniform(1.6, 5.2, count).astype(np.float32),
        "ph": rng.uniform(0.0, 2.0 * math.pi, count).astype(np.float32),
        "br": rng.uniform(0.42, 1.0, count).astype(np.float32),
    }


def draw_particles(frame: np.ndarray, pts: dict, t: float, mode: str, y_min: int, y_max: int):
    """Fast vectorized additive spores / acid droplets / whipping embers."""
    if mode == "dust":
        xs = (pts["x"] + t * (16.0 + 18.0 * pts["vx"])) % W
        ys = (pts["y"] + t * (-11.0 + 10.0 * pts["vy"]) + 10.0 * np.sin(t * 0.9 + pts["ph"])) % H
        col = (165, 205, 200)
        streak_x = 0
        alpha = 0.34
    elif mode == "violet_spores":
        xs = (pts["x"] + t * (-22.0 + 16.0 * pts["vx"]) + 14.0 * np.sin(t * 1.2 + pts["ph"])) % W
        ys = (pts["y"] + t * (-18.0 + 9.0 * pts["vy"])) % H
        col = (188, 120, 255)
        streak_x = 0
        alpha = 0.52
    elif mode == "acid":
        xs = (pts["x"] + t * (-26.0 + 24.0 * pts["vx"]) + 12.0 * np.sin(t * 1.9 + pts["ph"])) % W
        ys = (pts["y"] - t * (58.0 + 38.0 * np.abs(pts["vy"]))) % H
        col = (115, 255, 72)
        streak_x = 0
        alpha = 0.72
    elif mode == "embers":
        xs = (pts["x"] - t * (340.0 + 240.0 * np.abs(pts["vx"]))) % W
        ys = (pts["y"] - t * (52.0 + 48.0 * pts["vy"]) + 24.0 * np.sin(t * 3.8 + pts["ph"])) % H
        col = (255, 168, 52)
        streak_x = 14
        alpha = 0.90
    elif mode == "hangar_sparks":
        xs = (pts["x"] - t * (190.0 + 170.0 * pts["vx"])) % W
        ys = (pts["y"] - t * (40.0 + 36.0 * pts["vy"])) % H
        col = (255, 198, 96)
        streak_x = 7
        alpha = 0.70
    else:  # title_spores
        xs = (pts["x"] + t * (-28.0 + 18.0 * pts["vx"])) % W
        ys = (pts["y"] - t * (26.0 + 22.0 * np.abs(pts["vy"]))) % H
        col = (145, 255, 118)
        streak_x = 0
        alpha = 0.48

    twinkle = 0.65 + 0.35 * np.sin(t * 5.2 + pts["ph"])
    for i in range(len(xs)):
        iy = int(ys[i])
        if iy < y_min + 2 or iy >= y_max - 2:
            continue
        ix = int(xs[i])
        r = max(1, int(pts["sz"][i] * 0.55))
        g = alpha * float(pts["br"][i] * twinkle[i])
        if streak_x > 0:
            ln = max(6, int(streak_x * (0.65 + 0.75 * abs(pts["vx"][i]))))
            x0 = max(0, ix - ln // 2)
            x1 = min(W, ix + ln // 2 + 1)
            if x1 - x0 >= 3:
                w_len = x1 - x0
                # Soft tapered glowing ember streak with slight upward diagonal angle
                tx = np.maximum(0.0, np.sin(np.linspace(0.0, math.pi, w_len, dtype=np.float32))) ** 1.7
                for k_x in range(w_len):
                    yy_i = iy + int((k_x - w_len * 0.5) * 0.14)
                    if y_min + 1 <= yy_i < y_max - 1:
                        wk = float(tx[k_x]) * g
                        c0 = int(col[0] * wk)
                        c1 = int(col[1] * wk)
                        c2 = int(col[2] * wk)
                        # Hot center row
                        cur = frame[yy_i, x0 + k_x].astype(np.uint16)
                        cur[0] += c0; cur[1] += c1; cur[2] += c2
                        frame[yy_i, x0 + k_x] = np.minimum(cur, 255).astype(np.uint8)
                        # Soft halo row above & below
                        if wk > 0.25:
                            h0, h1, h2 = c0 >> 2, c1 >> 2, c2 >> 2
                            for dy_h in (-1, 1):
                                ch = frame[yy_i + dy_h, x0 + k_x].astype(np.uint16)
                                ch[0] += h0; ch[1] += h1; ch[2] += h2
                                frame[yy_i + dy_h, x0 + k_x] = np.minimum(ch, 255).astype(np.uint8)
        else:
            x0, x1 = max(0, ix - r), min(W, ix + r + 1)
            y0, y1 = max(y_min, iy - r), min(y_max, iy + r + 1)
            if x1 > x0 and y1 > y0:
                p = frame[y0:y1, x0:x1].astype(np.uint16)
                for c in range(3):
                    p[:, :, c] += int(col[c] * g * 0.55)
                frame[y0:y1, x0:x1] = np.minimum(p, 255).astype(np.uint8)
                # Hot core pixel
                cx0, cy0 = min(W - 1, max(0, ix)), min(y_max - 1, max(y_min, iy))
                frame[cy0, cx0] = np.minimum(
                    frame[cy0, cx0].astype(np.uint16) + np.array([int(col[0] * g), int(col[1] * g), int(col[2] * g)], dtype=np.uint16),
                    255,
                ).astype(np.uint8)


# ---------------------------------------------------------------------------
# Pre-rendered Typography, Vector Play Badge, Metallic Titles & 3D Phones
# ---------------------------------------------------------------------------

def draw_tracked_centered(mask_size: tuple[int, int], text: str, font: ImageFont.FreeTypeFont,
                          cy: int, tracking: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
    mw, mh = mask_size
    mask = Image.new("L", (mw, mh), 0)
    d = ImageDraw.Draw(mask)
    widths = [d.textlength(ch, font=font) for ch in text]
    total_w = sum(widths) + tracking * max(0, len(text) - 1)
    cx = (mw - total_w) * 0.5
    # Measure vertical bbox for accurate centering
    tb = d.textbbox((0, 0), text, font=font)
    th = tb[3] - tb[1]
    ty = cy - th * 0.5 - tb[1]
    for ch, cw in zip(text, widths):
        d.text((cx, ty), ch, font=font, fill=255)
        cx += cw + tracking
    bbox = mask.getbbox() or (mw // 2, mh // 2, mw // 2 + 1, mh // 2 + 1)
    return mask, bbox


def make_metallic_text_layer(size_wh: tuple[int, int], text: str, font: ImageFont.FreeTypeFont,
                             cy: int, tracking: int,
                             glow_rgb=(105, 255, 72), rim_rgb=(255, 115, 35),
                             stroke_px: int = 5, flare: bool = True) -> tuple[Image.Image, tuple[int, int, int, int]]:
    mw, mh = size_wh
    canvas = Image.new("RGBA", (mw, mh), (0, 0, 0, 0))
    mask, (bx0, by0, bx1, by1) = draw_tracked_centered((mw, mh), text, font, cy, tracking)
    bh = max(1, by1 - by0)

    # Wide atmospheric drop shadow
    sh = mask.filter(ImageFilter.GaussianBlur(18))
    sh_off = Image.new("L", (mw, mh), 0)
    sh_off.paste(sh, (0, 10))
    sh_l = Image.new("RGBA", (mw, mh), (0, 0, 0, 0))
    sh_l.paste((0, 0, 0, 235), mask=sh_off)
    canvas.alpha_composite(sh_l)

    # Outer acid-green horror rim glow
    g1 = mask.filter(ImageFilter.GaussianBlur(28))
    g1_a = np.clip(np.array(g1, dtype=np.float32) * 0.68, 0, 255).astype(np.uint8)
    gl1 = Image.new("RGBA", (mw, mh), (*glow_rgb, 0))
    gl1.putalpha(Image.fromarray(g1_a))
    canvas.alpha_composite(gl1)

    # Secondary tight warm amber/crimson edge bounce
    g2 = mask.filter(ImageFilter.GaussianBlur(8))
    g2_off = Image.new("L", (mw, mh), 0)
    g2_off.paste(g2, (0, 3))
    g2_a = np.clip(np.array(g2_off, dtype=np.float32) * 0.45, 0, 255).astype(np.uint8)
    gl2 = Image.new("RGBA", (mw, mh), (*rim_rgb, 0))
    gl2.putalpha(Image.fromarray(g2_a))
    canvas.alpha_composite(gl2)

    # Dark outline
    if stroke_px >= 3:
        k = stroke_px if stroke_px % 2 == 1 else stroke_px + 1
        ol = mask.filter(ImageFilter.MaxFilter(k))
        oll = Image.new("RGBA", (mw, mh), (6, 12, 10, 0))
        oll.putalpha(ol)
        canvas.alpha_composite(oll)

    # Brushed steel / chrome vertical gradient fill with specular horizon band
    grad = np.zeros((mh, mw, 4), dtype=np.uint8)
    yy = np.linspace(0.0, 1.0, bh, dtype=np.float32)
    r = np.interp(yy, [0.0, 0.34, 0.49, 0.54, 0.84, 1.0], [248, 224, 255, 152, 118, 178])
    g = np.interp(yy, [0.0, 0.34, 0.49, 0.54, 0.84, 1.0], [255, 238, 255, 172, 138, 226])
    b = np.interp(yy, [0.0, 0.34, 0.49, 0.54, 0.84, 1.0], [252, 234, 252, 168, 136, 170])
    # Subtle horizontal brushed-metal lines
    brush = (1.0 + 0.035 * np.sin(np.arange(bh, dtype=np.float32) * 1.9))[:, None]
    grad[by0:by1, bx0:bx1, 0] = np.clip(r[:, None] * brush, 0, 255).astype(np.uint8)
    grad[by0:by1, bx0:bx1, 1] = np.clip(g[:, None] * brush, 0, 255).astype(np.uint8)
    grad[by0:by1, bx0:bx1, 2] = np.clip(b[:, None] * brush, 0, 255).astype(np.uint8)
    grad[:, :, 3] = np.array(mask, dtype=np.uint8)
    canvas.alpha_composite(Image.fromarray(grad))

    if flare:
        fy = by1 + 26
        fw = int((bx1 - bx0) * 1.24)
        fx0 = (mw - fw) // 2
        xx = np.linspace(-1.0, 1.0, fw, dtype=np.float32)
        env = np.clip(1.0 - np.abs(xx), 0.0, 1.0) ** 1.85
        fl = np.zeros((24, fw, 4), dtype=np.uint8)
        yy_f = np.linspace(-1.0, 1.0, 24, dtype=np.float32)[:, None]
        v_glow = np.exp(-(yy_f * 2.8) ** 2) * env[None, :]
        v_core = np.exp(-(yy_f * 10.0) ** 2) * (env[None, :] ** 1.2)
        fl[:, :, 0] = np.clip(glow_rgb[0] * v_glow + 245 * v_core, 0, 255).astype(np.uint8)
        fl[:, :, 1] = np.clip(glow_rgb[1] * v_glow + 255 * v_core, 0, 255).astype(np.uint8)
        fl[:, :, 2] = np.clip(glow_rgb[2] * v_glow + 235 * v_core, 0, 255).astype(np.uint8)
        fl[:, :, 3] = np.clip((v_glow * 0.72 + v_core * 0.95) * 255.0, 0, 255).astype(np.uint8)
        if 0 <= fy - 12 and fy + 12 <= mh:
            canvas.alpha_composite(Image.fromarray(fl), (max(0, fx0), fy - 12))

    return canvas, (bx0, by0, bx1, by1)


def make_unit_lower_third(code: str, name: str, role: str, accent_rgb: tuple[int, int, int]) -> np.ndarray:
    """Minimal sleek cinema lower-third unit identification plate."""
    pw, ph = 700, 96
    img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Soft gradient backing bar fading cleanly right
    bg = np.zeros((ph, pw, 4), dtype=np.uint8)
    xx = np.linspace(0.0, 1.0, pw, dtype=np.float32)
    a = np.clip((1.0 - xx ** 1.65) * 195.0, 0, 195).astype(np.uint8)
    bg[:, :, 0] = 6
    bg[:, :, 1] = 10
    bg[:, :, 2] = 13
    bg[:, :, 3] = a[None, :]
    img.alpha_composite(Image.fromarray(bg))

    # Subtle colored glow behind vertical accent bar
    gl = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    ImageDraw.Draw(gl).rectangle([0, 6, 12, ph - 6], fill=(*accent_rgb, 185))
    img.alpha_composite(gl.filter(ImageFilter.GaussianBlur(8)))

    d = ImageDraw.Draw(img)
    d.rectangle([0, 4, 7, ph - 4], fill=(*accent_rgb, 255))
    # Subtle top & bottom hairlines
    for i in range(420):
        ha = int(95 * (1.0 - i / 420.0))
        d.point((8 + i, 4), fill=(*accent_rgb, ha))
        d.point((8 + i, ph - 5), fill=(*accent_rgb, ha // 2))

    f_code = load_mono(16, bold=True)
    f_name = load_bahn(38, "Bold")
    f_sep = load_bahn(34, "Light")
    f_role = load_bahn(28, "SemiBold SemiCondensed")

    d.text((26, 12), code, font=f_code, fill=(*accent_rgb, 235))
    d.text((26, 36), name, font=f_name, fill=(242, 248, 246, 252))
    nw = int(d.textlength(name, font=f_name))
    d.text((26 + nw + 16, 39), "//", font=f_sep, fill=(*accent_rgb, 210))
    sw = int(d.textlength("//", font=f_sep))
    d.text((26 + nw + 16 + sw + 14, 44), role, font=f_role, fill=(192, 212, 208, 240))
    return np.array(img, dtype=np.uint8)


def find_perspective_coeffs(src_pts, dst_pts):
    """Compute 8 Pillow Image.Transform.PERSPECTIVE coefficients mapping dst -> src."""
    matrix = []
    for s, d in zip(src_pts, dst_pts):
        matrix.append([d[0], d[1], 1, 0, 0, 0, -s[0] * d[0], -s[0] * d[1]])
        matrix.append([0, 0, 0, d[0], d[1], 1, -s[1] * d[0], -s[1] * d[1]])
    A = np.array(matrix, dtype=np.float64)
    B = np.array(src_pts, dtype=np.float64).reshape(8)
    res = np.linalg.solve(A, B)
    return res.tolist()


def make_phone_mockup(screenshot_path: str, phone_h: int, glow_rgb: tuple[int, int, int],
                      tilt: str = "none") -> np.ndarray:
    """Render ultra-crisp dark metallic Android phone mockup with optional 3D perspective tilt."""
    ss = Image.open(screenshot_path).convert("RGBA")
    pad = 44  # space for drop shadow & neon rim glow
    bezel_x = 12
    bezel_y = 14
    scr_h = phone_h - 2 * bezel_y
    scr_w = int(round(scr_h * (ss.width / ss.height)))
    phone_w = scr_w + 2 * bezel_x

    cw, ch = phone_w + 2 * pad, phone_h + 2 * pad
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    # Drop shadow
    sh = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [pad + 4, pad + 14, pad + phone_w + 4, pad + phone_h + 14],
        radius=36, fill=(0, 0, 0, 215),
    )
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))

    # Subtle colored neon edge halo
    gl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(gl).rounded_rectangle(
        [pad - 3, pad - 3, pad + phone_w + 3, pad + phone_h + 3],
        radius=36, outline=(*glow_rgb, 165), width=6,
    )
    canvas.alpha_composite(gl.filter(ImageFilter.GaussianBlur(12)))

    # Metallic titanium frame + side hardware buttons
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([pad + phone_w - 1, pad + 128, pad + phone_w + 4, pad + 195], radius=2, fill=(95, 112, 118, 255))
    d.rounded_rectangle([pad + phone_w - 1, pad + 216, pad + phone_w + 4, pad + 266], radius=2, fill=(95, 112, 118, 255))
    d.rounded_rectangle(
        [pad, pad, pad + phone_w, pad + phone_h],
        radius=34, fill=(14, 18, 22, 255), outline=(120, 148, 152, 220), width=3,
    )
    # Inner subtle accent rim
    d.rounded_rectangle(
        [pad + 3, pad + 3, pad + phone_w - 3, pad + phone_h - 3],
        radius=31, outline=(*glow_rgb, 95), width=1,
    )

    # Rounded screenshot paste (Lanczos sharp!)
    ss_r = ss.resize((scr_w, scr_h), Image.Resampling.LANCZOS)
    ss_r = ImageEnhance.Contrast(ss_r).enhance(1.06)
    ss_r = ImageEnhance.Sharpness(ss_r).enhance(1.18)
    smask = Image.new("L", (scr_w, scr_h), 0)
    ImageDraw.Draw(smask).rounded_rectangle([0, 0, scr_w - 1, scr_h - 1], radius=24, fill=255)
    scr_layer = Image.new("RGBA", (scr_w, scr_h), (0, 0, 0, 0))
    scr_layer.paste(ss_r, (0, 0), smask)

    # Subtle diagonal specular glass reflection
    yy, xx = np.mgrid[0:scr_h, 0:scr_w].astype(np.float32)
    diag = (xx / scr_w) * 0.72 + (yy / scr_h) * 0.42
    sheen = np.exp(-((diag - 0.34) / 0.11) ** 2) * 26.0
    gl_arr = np.zeros((scr_h, scr_w, 4), dtype=np.uint8)
    gl_arr[:, :, :3] = 225
    gl_arr[:, :, 3] = (sheen * (np.array(smask, dtype=np.float32) / 255.0)).astype(np.uint8)
    scr_layer.alpha_composite(Image.fromarray(gl_arr))

    # Subtle speaker slit inside top metallic bezel (keeps top screenshot text 100% unobstructed!)
    canvas.alpha_composite(scr_layer, (pad + bezel_x, pad + bezel_y))
    bd = ImageDraw.Draw(canvas)
    bd.rounded_rectangle([pad + phone_w // 2 - 22, pad + 5, pad + phone_w // 2 + 22, pad + 9], radius=2, fill=(38, 48, 52, 240))

    if tilt in ("left", "right"):
        # Gentle 3D inward perspective warp (keeps text super readable!)
        dx = 14
        dy = 28
        src = [(0, 0), (cw, 0), (cw, ch), (0, ch)]
        if tilt == "left":
            # Right edge recedes slightly inward
            dst = [(dx, 0), (cw - dx, dy), (cw - dx, ch - dy), (dx, ch)]
        else:
            # Left edge recedes slightly inward
            dst = [(dx, dy), (cw - dx, 0), (cw - dx, ch), (dx, ch - dy)]
        coeffs = find_perspective_coeffs(src, dst)
        canvas = canvas.transform((cw, ch), Image.Transform.PERSPECTIVE, coeffs, resample=Image.Resampling.BICUBIC)

    return np.array(canvas, dtype=np.uint8)


def draw_play_triangle_vector(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int):
    """Crisp 4-color Google Play vector triangle polygon (ZERO Unicode symbols!)."""
    x0 = cx - int(size * 0.42)
    x1 = cx + int(size * 0.52)
    y0 = cy - int(size * 0.50)
    y1 = cy + int(size * 0.50)
    xm = cx + int(size * 0.14)
    draw.polygon([(x0, y0), (xm, cy), (x0, y1)], fill=(0, 212, 255, 255))
    draw.polygon([(x0, y0), (x1 - int(size * 0.24), cy - int(size * 0.18)), (xm, cy)], fill=(52, 218, 92, 255))
    draw.polygon([(x0, y1), (xm, cy), (x1 - int(size * 0.24), cy + int(size * 0.18))], fill=(242, 68, 56, 255))
    draw.polygon([(xm, cy), (x1 - int(size * 0.24), cy - int(size * 0.18)), (x1, cy), (x1 - int(size * 0.24), cy + int(size * 0.18))], fill=(255, 198, 22, 255))


def make_outro_card(lang: str) -> np.ndarray:
    """Pre-render crisp symmetrical Hollywood Outro End-Card RGBA overlay (1920x1080)."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    # Frosted dark cinema card panel centered subtly
    cx0, cy0, cx1, cy1 = 230, 232, 1690, 818
    panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    pd.rounded_rectangle([cx0, cy0, cx1, cy1], radius=26, fill=(5, 10, 14, 182), outline=(105, 255, 86, 85), width=2)
    # Corner tactical brackets
    bl = 34
    bc = (115, 255, 92, 220)
    for (px, py, dx, dy) in [(cx0, cy0, 1, 1), (cx1, cy0, -1, 1), (cx0, cy1, 1, -1), (cx1, cy1, -1, -1)]:
        pd.line([(px, py + dy * bl), (px, py), (px + dx * bl, py)], fill=bc, width=3)
    canvas.alpha_composite(panel)

    # Vertical subtle divider between brand CTA (left) and QR code (right)
    d = ImageDraw.Draw(canvas)
    for y in range(cy0 + 58, cy1 - 58):
        u = abs((y - (cy0 + cy1) * 0.5) / ((cy1 - cy0) * 0.5))
        a = int(90 * (1.0 - u))
        d.point((1215, y), fill=(120, 225, 150, a))

    # Real BREED rounded app icon with glowing emerald ring
    ic_sz = 198
    ic_x, ic_y = 310, 326
    ic_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ic_glow).rounded_rectangle([ic_x - 8, ic_y - 8, ic_x + ic_sz + 8, ic_y + ic_sz + 8], radius=44, fill=(95, 255, 70, 95))
    canvas.alpha_composite(ic_glow.filter(ImageFilter.GaussianBlur(22)))

    icon_src = Image.open(os.path.join(ASSETS_DIR, "icon.png")).convert("RGBA").resize((ic_sz, ic_sz), Image.Resampling.LANCZOS)
    imask = Image.new("L", (ic_sz, ic_sz), 0)
    ImageDraw.Draw(imask).rounded_rectangle([0, 0, ic_sz - 1, ic_sz - 1], radius=38, fill=255)
    icon_r = Image.new("RGBA", (ic_sz, ic_sz), (0, 0, 0, 0))
    icon_r.paste(icon_src, (0, 0), imask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([ic_x - 3, ic_y - 3, ic_x + ic_sz + 3, ic_y + ic_sz + 3], radius=41, fill=(8, 14, 12, 255), outline=(125, 255, 92, 220), width=3)
    canvas.alpha_composite(icon_r, (ic_x, ic_y))

    # Metallic BREED wordmark left-aligned cleanly beside app icon
    f_logo = load_bahn(124, "Bold Condensed")
    logo_layer, (lbx0, lby0, lbx1, lby1) = make_metallic_text_layer(
        (720, 180), "BREED", f_logo, cy=88, tracking=18,
        glow_rgb=(100, 255, 72), rim_rgb=(255, 115, 30), stroke_px=5, flare=False,
    )
    target_left = 552
    canvas.alpha_composite(logo_layer, (target_left - lbx0, 316))

    d = ImageDraw.Draw(canvas)
    sub_str = "ALIEN TAKTIK-PUZZLE" if lang == "de" else "ALIEN TACTICAL PUZZLE"
    f_sub = load_bahn(29, "SemiBold")
    d.text((target_left + 2, 466), sub_str, font=f_sub, fill=(186, 236, 188, 245))

    # Horizontal green accent line aligned strictly to logo width
    line_w = max(460, (lbx1 - lbx0) + 18)
    for i in range(line_w):
        a = int(215 * (1.0 - (i / float(line_w)) ** 1.55))
        d.line([(target_left + i, 508), (target_left + i, 510)], fill=(120, 255, 90, a))

    # Bold Google Play CTA pill badge
    pill_text = "JETZT KOSTENLOS BEI GOOGLE PLAY" if lang == "de" else "FREE ON GOOGLE PLAY"
    f_pill = load_bahn(28 if lang == "de" else 31, "Bold")
    ptw = int(d.textlength(pill_text, font=f_pill))
    px, py = 310, 586
    pw = max(620, ptw + 118)
    ph = 86

    pg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(pg).rounded_rectangle([px - 4, py - 4, px + pw + 4, py + ph + 4], radius=18, fill=(95, 255, 86, 85))
    canvas.alpha_composite(pg.filter(ImageFilter.GaussianBlur(14)))

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=16, fill=(12, 20, 24, 245), outline=(145, 255, 118, 235), width=3)
    draw_play_triangle_vector(d, px + 50, py + ph // 2, 42)
    tb = d.textbbox((0, 0), pill_text, font=f_pill)
    ty = py + (ph - (tb[3] - tb[1])) // 2 - tb[1]
    d.text((px + 92, ty), pill_text, font=f_pill, fill=(248, 255, 250, 255))

    # Clean short URL line beneath badge
    f_url = load_mono(22, bold=False)
    url_str = "play.google.com  ·  com.reeware.android.breed"
    d.text((px + 6, py + ph + 24), url_str, font=f_url, fill=(168, 206, 194, 225))

    # Right side: High-contrast scannable QR code inside white rounded card
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(PLAY_URL)
    qr.make(fit=True)
    qr_im = qr.make_image(fill_color="black", back_color="white").convert("RGBA")
    qr_sz = 278
    qr_im = qr_im.resize((qr_sz, qr_sz), Image.Resampling.NEAREST)

    qcx = 1452
    qx, qy = qcx - qr_sz // 2, 336
    # White card padding for effortless camera scanning
    pad_q = 18
    d.rounded_rectangle(
        [qx - pad_q, qy - pad_q, qx + qr_sz + pad_q, qy + qr_sz + pad_q],
        radius=20, fill=(252, 255, 252, 255), outline=(120, 255, 92, 225), width=3,
    )
    canvas.alpha_composite(qr_im, (qx, qy))

    d = ImageDraw.Draw(canvas)
    qr_lbl = "SCANNEN & SPIELEN" if lang == "de" else "SCAN TO DOWNLOAD"
    f_qrl = load_bahn(24, "Bold")
    qlw = d.textlength(qr_lbl, font=f_qrl)
    d.text((qcx - qlw * 0.5, qy + qr_sz + pad_q + 20), qr_lbl, font=f_qrl, fill=(155, 255, 130, 245))
    qr_sub = "ANDROID  ·  KOSTENLOS" if lang == "de" else "ANDROID  ·  FREE"
    f_qrs = load_mono(17, bold=False)
    qsw = d.textlength(qr_sub, font=f_qrs)
    d.text((qcx - qsw * 0.5, qy + qr_sz + pad_q + 54), qr_sub, font=f_qrs, fill=(175, 205, 198, 210))

    # Subtle bottom studio credit
    f_cred = load_bahn(22, "SemiBold")
    cred = "REEWARE GAMES"
    cw = d.textlength(cred, font=f_cred)
    d.text((W * 0.5 - cw * 0.5, 882), cred, font=f_cred, fill=(175, 202, 195, 195))

    return np.array(canvas, dtype=np.uint8)


def make_pill_label(text: str, accent_rgb: tuple[int, int, int], font_size: int = 23, pad_x: int = 24, h: int = 44) -> np.ndarray:
    f = load_bahn(font_size, "Bold SemiCondensed")
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = int(math.ceil(tmp.textlength(text, font=f)))
    pw = tw + pad_x * 2 + 12
    img = Image.new("RGBA", (pw, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, pw - 1, h - 1], radius=8, fill=(8, 14, 18, 224), outline=(*accent_rgb, 210), width=2)
    # Tiny glowing status square dot left
    d.rectangle([pad_x - 8, h // 2 - 4, pad_x, h // 2 + 4], fill=(*accent_rgb, 255))
    tb = d.textbbox((0, 0), text, font=f)
    ty = (h - (tb[3] - tb[1])) // 2 - tb[1]
    d.text((pad_x + 8, ty), text, font=f, fill=(238, 250, 244, 252))
    return np.array(img, dtype=np.uint8)


def draw_tracker_radar_overlay(frame: np.ndarray, cx: float, cy: float, radius: float, t: float):
    """Draw animated emerald sweeping radar wedge & ping rings locked onto the marine's tracker."""
    r = int(round(radius))
    pad = r + 32
    x0, y0 = max(0, int(cx - pad)), max(0, int(cy - pad))
    x1, y1 = min(W, int(cx + pad)), min(H, int(cy + pad))
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx = (xx - cx) / max(1.0, radius)
    dy = (yy - cy) / max(1.0, radius * 1.05)  # slight perspective foreshortening of handheld screen
    dist = np.sqrt(dx * dx + dy * dy)
    inside = dist <= 0.96

    # Rotating radar sweep beam (1.4 rev/sec)
    ang = np.arctan2(dy, dx)
    sweep_ang = (t * 2.4 * math.pi) % (2.0 * math.pi) - math.pi
    diff = (sweep_ang - ang) % (2.0 * math.pi)
    w_val = np.clip(1.0 - diff / 1.15, 0.0, 1.0)
    wedge = np.where(inside & (diff < 1.15), (w_val ** 2.4) * 0.52, 0.0)
    # Crisp leading sweep line
    lead = np.where(inside & (diff < 0.08), np.clip(1.0 - diff / 0.08, 0.0, 1.0) * 0.72, 0.0)

    # Expanding sonar ping rings triggered by real audio pings!
    ring = np.zeros_like(dist)
    blip_flash = 0.0
    for tp in TRACKER_PINGS:
        dt = t - tp
        if 0.0 <= dt < 0.62:
            rr = dt * 1.75
            env = (1.0 - dt / 0.62) ** 1.4
            ring += np.where(inside, np.exp(-((dist - rr) / 0.065) ** 2) * env * 0.85, 0.0)
            blip_flash = max(blip_flash, math.exp(-dt * 9.5))

    # Closing alien dots approaching center of tracker!
    prog = clamp01((t - 11.0) / 7.5)
    blips = np.zeros_like(dist)
    for bx0, by0 in [(-0.22, -0.58), (0.14, -0.66), (-0.04, -0.50), (0.36, -0.44)]:
        scale = 1.0 - 0.56 * prog
        b_d2 = (dx - bx0 * scale) ** 2 + (dy - by0 * scale) ** 2
        blips += np.exp(-b_d2 / 0.008) * (0.35 + 0.95 * blip_flash)

    tot = np.clip(wedge + lead + ring + blips, 0.0, 1.4)
    p = frame[y0:y1, x0:x1].astype(np.uint16)
    p[:, :, 0] += (tot * 72).astype(np.uint16)
    p[:, :, 1] += (tot * 255).astype(np.uint16)
    p[:, :, 2] += (tot * 118).astype(np.uint16)
    frame[y0:y1, x0:x1] = np.minimum(p, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Cold Open Telemetry Renderer (0:00 - 0:03.5)
# ---------------------------------------------------------------------------

def render_cold_open(t: float, lang: str, f_mono_lg, f_mono_sm, f_bahn_sm, scanline_mask) -> np.ndarray:
    img = Image.new("RGB", (W, H), (2, 5, 6))
    d = ImageDraw.Draw(img)

    # Subtle pulsing radial emerald monitor glow
    fade_in = smoothstep(t / 0.35)
    fade_out = 1.0 - smoothstep((t - 3.15) / 0.35)
    vis = fade_in * fade_out

    # Minimal studio line top center
    studio = "REEWARE GAMES PRÄSENTIERT" if lang == "de" else "REEWARE GAMES PRESENTS"
    if t >= 0.15:
        sa = smoothstep((t - 0.15) / 0.45) * (1.0 - smoothstep((t - 2.35) / 0.55))
        sw = d.textlength(studio, font=f_bahn_sm)
        v = int(175 * sa * vis)
        d.text((W * 0.5 - sw * 0.5, 290), studio, font=f_bahn_sm, fill=(int(v * 0.8), v, int(v * 0.92)))

    # Corner tactical brackets inside 2.39:1 safe area
    bc = (int(42 * vis), int(125 * vis), int(95 * vis))
    bx0, by0, bx1, by1 = 310, 385, 1610, 695
    bl = 28
    for (px, py, dx, dy) in [(bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)]:
        d.line([(px, py + dy * bl), (px, py), (px + dx * bl, py)], fill=bc, width=2)

    # Typing telemetry line 1
    line1 = "SECTOR: ACHERON IV  //  VESSEL: NOSTROMO-IX" if lang == "en" else "SEKTOR: ACHERON IV  //  SCHIFF: NOSTROMO-IX"
    n1 = int(clamp01((t - 0.18) / 1.15) * len(line1))
    s1 = line1[:n1] + ("_" if (n1 < len(line1) and int(t * 10) % 2 == 0) else "")
    w1 = d.textlength(line1, font=f_mono_lg)
    gc = (int(120 * vis), int(238 * vis), int(168 * vis))
    d.text((W * 0.5 - w1 * 0.5, 442), s1, font=f_mono_lg, fill=gc)

    # Telemetry line 2
    if t >= 1.25:
        line2 = "COMM LINK: LOST  //  SILENCE: 144:00:00  //  DECKS 01-08" if lang == "en" else "FUNK-LINK: VERLOREN  //  STILLE: 144:00:00  //  DECKS 01-08"
        n2 = int(clamp01((t - 1.25) / 0.72) * len(line2))
        s2 = line2[:n2]
        w2 = d.textlength(line2, font=f_mono_sm)
        mc = (int(95 * vis), int(175 * vis), int(148 * vis))
        d.text((W * 0.5 - w2 * 0.5, 502), s2, font=f_mono_sm, fill=mc)

    # Blinking amber/crimson BIO-HAZARD warning banner
    if t >= 2.08:
        blink = 1.0 if ((t - 2.08) % 0.42) < 0.29 else 0.28
        wa = smoothstep((t - 2.08) / 0.12) * blink * vis
        warn = "BIO-HAZARD DETECTED" if lang == "en" else "BIO-ALARM AUSGELÖST"
        ww = int(d.textlength(warn, font=f_mono_lg))
        rx0, ry0, rx1, ry1 = W // 2 - ww // 2 - 44, 574, W // 2 + ww // 2 + 44, 636
        d.rounded_rectangle(
            [rx0, ry0, rx1, ry1], radius=4,
            fill=(int(65 * wa), int(16 * wa), int(10 * wa)),
            outline=(int(255 * wa), int(112 * wa), int(48 * wa)), width=2,
        )
        # Tiny vector warning triangle left
        tx, ty = rx0 + 22, (ry0 + ry1) // 2
        d.polygon([(tx, ty - 9), (tx + 10, ty + 8), (tx - 10, ty + 8)], fill=(int(255 * wa), int(158 * wa), int(64 * wa)))
        d.text((W * 0.5 - ww * 0.5 + 8, 590), warn, font=f_mono_lg, fill=(int(255 * wa), int(186 * wa), int(92 * wa)))

    arr = np.array(img, dtype=np.uint8)
    # Apply subtle CRT scanlines
    arr = ((arr.astype(np.uint16) * scanline_mask) >> 8).astype(np.uint8)

    # Expanding faint sonar ping ring at t=1.65
    dt_p = t - 1.65
    if 0.0 <= dt_p < 1.1:
        rr = 35.0 + dt_p * 520.0
        env = (1.0 - dt_p / 1.1) ** 1.8 * 0.35 * vis
        y_a, y_b = BAR_SCOPE, H - BAR_SCOPE
        sub = arr[y_a:y_b]
        # Draw crisp fast antialiased circle via PIL on small alpha strip
        ring_im = Image.new("L", (W, y_b - y_a), 0)
        rd = ImageDraw.Draw(ring_im)
        cy_s = (y_b - y_a) // 2
        rd.ellipse([W // 2 - rr, cy_s - rr, W // 2 + rr, cy_s + rr], outline=int(255 * env), width=3)
        rm = np.array(ring_im, dtype=np.uint16)
        p = sub.astype(np.uint16)
        p[:, :, 0] += (rm * 60) >> 8
        p[:, :, 1] += (rm * 240) >> 8
        p[:, :, 2] += (rm * 150) >> 8
        arr[y_a:y_b] = np.minimum(p, 255).astype(np.uint8)

    return arr


# ---------------------------------------------------------------------------
# Main Trailer Renderer per Language
# ---------------------------------------------------------------------------

def preload_shared_assets() -> dict:
    print("Loading & color-grading 8 verified cinematic keyarts (teal-and-amber horror DI)...")
    names = [
        "orbit_derelict", "corridor_stalkers", "acid_ambush", "pyro_vs_colossus",
        "siege_battle_wide", "blade_reaper_closeup", "marine_last_stand", "thumbnail_keyart",
    ]
    imgs = {}
    for nm in names:
        p = os.path.join(ASSETS_DIR, f"{nm}.jpg")
        imgs[nm] = grade_teal_amber(Image.open(p).convert("RGB"), target_w=2112)

    # Blurred smoky background for Gameplay Reveal (pre-computed once!)
    gp_bg_im = imgs["thumbnail_keyart"].resize((W, H), Image.Resampling.LANCZOS)
    gp_bg_im = gp_bg_im.filter(ImageFilter.GaussianBlur(radius=22))
    gp_bg_arr = (np.array(gp_bg_im, dtype=np.float32) * 0.27).astype(np.uint8)
    # Subtle dark tactical grid lines baked into gameplay background
    gp_bg_arr[::60, :, 1] = np.minimum(255, gp_bg_arr[::60, :, 1].astype(np.uint16) + 10).astype(np.uint8)
    gp_bg_arr[:, ::60, 1] = np.minimum(255, gp_bg_arr[:, ::60, 1].astype(np.uint16) + 10).astype(np.uint8)

    # Pre-compute fixed-point vignette multiplier [H, W, 1] in uint16 (0..256)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = (xx / W - 0.5) * 2.0
    yn = (yy / H - 0.5) * 2.0
    r2 = xn * xn * 0.72 + yn * yn * 0.92
    vig_f = np.clip(1.0 - np.clip(r2 - 0.36, 0.0, 2.0) * 0.44, 0.42, 1.0)
    # Scale by 128 so max 255*128 = 32640 fits strictly inside signed int16 (zero overflow!)
    vig_i16 = np.round(vig_f * 128.0).astype(np.int16)[:, :, None]

    # Pre-compute 8 seamless 35mm organic film-grain tiles (int16 ±7)
    rng = np.random.default_rng(1979)  # homage to Alien (1979)!
    grains = [
        np.clip(rng.normal(0.0, 3.6, (H, W, 1)), -10, 10).astype(np.int16)
        for _ in range(8)
    ]

    # Scanline mask for cold open
    sl = np.full((H, 1, 1), 256, dtype=np.uint16)
    sl[::4, 0, 0] = 195

    # Glow sprites
    glows = {
        "beacon": make_glow_sprite(220, power=2.8, aspect_x=1.0),
        "flare_h": make_glow_sprite(44, power=2.6, aspect_x=14.0),
        "flare_wide": make_glow_sprite(32, power=2.8, aspect_x=28.0),
        "muzzle": make_glow_sprite(340, power=2.5, aspect_x=1.25),
        "alarm": make_glow_sprite(520, power=2.1, aspect_x=1.15),
        "flame": make_glow_sprite(640, power=1.9, aspect_x=1.35),
        "boom": make_glow_sprite(760, power=2.2, aspect_x=1.25),
        "laser": make_glow_sprite(140, power=3.2, aspect_x=1.0),
        "spark": make_glow_sprite(280, power=2.6, aspect_x=1.4),
    }

    particles = {
        "dust": make_particles(38, 1),
        "violet": make_particles(42, 2),
        "acid": make_particles(48, 3),
        "embers": make_particles(68, 4),
        "hangar": make_particles(46, 5),
        "title": make_particles(44, 6),
    }

    # Smooth Gaussian vertical dark band for Title Slam background (no hard edges)
    ty = np.linspace(0.0, 1.0, H, dtype=np.float32)
    title_band_f = 1.0 - 0.34 * np.exp(-((ty - 0.50) / 0.24) ** 2)
    title_band_u16 = (title_band_f * 256.0).astype(np.uint16)[:, None, None]

    return {
        "imgs": imgs,
        "gp_bg": gp_bg_arr,
        "vig": vig_i16,
        "title_band": title_band_u16,
        "grains": grains,
        "scanlines": sl,
        "glows": glows,
        "particles": particles,
    }


def preload_lang_assets(lang: str) -> dict:
    print(f"Pre-rendering typography, 3D phone mockups & Outro QR card for {lang.upper()}...")
    ss_dir = os.path.join(ASSETS_DIR, f"ss_{lang}")

    # Title Card Slam 1 (18.5 - 20.5)
    t1_txt = "ÜBERNIMM DEN SCHWARM" if lang == "de" else "COMMAND THE BROOD"
    f_t1 = load_bahn(92 if lang == "de" else 98, "Bold Condensed")
    t1_im, _ = make_metallic_text_layer(
        (W, H), t1_txt, f_t1, cy=H // 2 - 12, tracking=14 if lang == "de" else 16,
        glow_rgb=(98, 255, 68), rim_rgb=(255, 90, 28), stroke_px=5, flare=True,
    )

    # Massive Title Slam: BREED (63.5 - 68.5)
    f_breed = load_bahn(285, "Bold Condensed")
    breed_im, breed_box = make_metallic_text_layer(
        (W, H), "BREED", f_breed, cy=H // 2 - 36, tracking=62,
        glow_rgb=(105, 255, 72), rim_rgb=(255, 118, 32), stroke_px=7, flare=True,
    )
    # Subtitle overlay below BREED
    sub_im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sub_txt = "ALIEN TAKTIK-PUZZLE" if lang == "de" else "ALIEN TACTICAL PUZZLE"
    f_sub = load_bahn(42, "SemiBold")
    sm, _ = draw_tracked_centered((W, H), sub_txt, f_sub, cy=breed_box[3] + 82, tracking=14)
    # Shadow + bright crisp mint-silver fill
    sh = sm.filter(ImageFilter.GaussianBlur(8))
    sh_l = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh_l.paste((0, 0, 0, 235), mask=sh)
    sub_im.alpha_composite(sh_l)
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fg.paste((222, 248, 224, 252), mask=sm)
    sub_im.alpha_composite(fg)

    # Lower-third unit tags
    if lang == "de":
        lt_stalker = make_unit_lower_third("KLASSE 01  //  BIO-SIGNATUR AKTIV", "LAUERER", "STEALTH-JÄGER", (178, 102, 255))
        lt_acid    = make_unit_lower_third("KLASSE 02  //  BIO-SIGNATUR AKTIV", "SÄURE-BRUT", "KORROSION", (92, 255, 98))
        lt_coloss  = make_unit_lower_third("KLASSE 03  //  BIO-SIGNATUR AKTIV", "KOLOSS", "DURCHBRUCH", (255, 138, 48))
        lt_hangar  = make_unit_lower_third("DECK 05    //  ALARMSTUFE ROT", "SCHWARM-ANGRIFF", "HANGAR-DECK", (76, 198, 255))
    else:
        lt_stalker = make_unit_lower_third("CLASS 01   //  BIO-SIGNATURE ACTIVE", "STALKER", "STEALTH HUNTER", (178, 102, 255))
        lt_acid    = make_unit_lower_third("CLASS 02   //  BIO-SIGNATURE ACTIVE", "ACID BROOD", "CORROSIVE", (92, 255, 98))
        lt_coloss  = make_unit_lower_third("CLASS 03   //  BIO-SIGNATURE ACTIVE", "COLOSSUS", "HEAVY BREAKER", (255, 138, 48))
        lt_hangar  = make_unit_lower_third("DECK 05    //  CONDITION RED", "ALL-OUT ASSAULT", "HANGAR DECK", (76, 198, 255))

    # 3D Phone mockups (real DE/EN Play Store screenshots!)
    combat_ss = os.path.join(ss_dir, "03_combat_phase2.png")
    if not os.path.exists(combat_ss):
        combat_ss = os.path.join(ss_dir, "03_combat_night.png")
    phones = {
        "left_a":  make_phone_mockup(os.path.join(ss_dir, "02_tactics_phase1.png"), 646, (168, 96, 255), tilt="left"),
        "center":  make_phone_mockup(combat_ss,                                    704, (92, 255, 98),  tilt="none"),
        "right_a": make_phone_mockup(os.path.join(ss_dir, "05_mutations.png"),      646, (255, 152, 54), tilt="right"),
        "left_b":  make_phone_mockup(os.path.join(ss_dir, "04_ship_map.png"),       646, (72, 196, 255), tilt="left"),
        "right_b": make_phone_mockup(os.path.join(ss_dir, "06_level_editor.png"),   646, (92, 255, 178), tilt="right"),
    }

    if lang == "de":
        phone_labels = {
            "left_a":  make_pill_label("PHASE 1 · TAKTIK", (178, 102, 255), 22),
            "center":  make_pill_label("PHASE 2 · 60-FPS GEFECHT", (92, 255, 98), 24),
            "right_a": make_pill_label("MUTATIONS-BÄUME", (255, 152, 54), 22),
            "left_b":  make_pill_label("SCHIFFSKARTE", (72, 196, 255), 22),
            "right_b": make_pill_label("LEVEL-EDITOR", (92, 255, 178), 22),
        }
        gp_eyebrow = "ECHTES IN-GAME MATERIAL  ·  ANDROID"
        gp_badges = [
            make_pill_label("1-TIPP TAKTIK-PUZZLE", (178, 102, 255), 24, pad_x=26, h=48),
            make_pill_label("60-FPS ECHTZEIT-GEFECHTE", (92, 255, 98), 24, pad_x=26, h=48),
            make_pill_label("MUTATIONEN & LEVEL-EDITOR", (255, 152, 54), 24, pad_x=26, h=48),
        ]
    else:
        phone_labels = {
            "left_a":  make_pill_label("PHASE 1 · TACTICS", (178, 102, 255), 22),
            "center":  make_pill_label("PHASE 2 · 60-FPS COMBAT", (92, 255, 98), 24),
            "right_a": make_pill_label("MUTATION TREES", (255, 152, 54), 22),
            "left_b":  make_pill_label("SHIP MAP", (72, 196, 255), 22),
            "right_b": make_pill_label("LEVEL EDITOR", (92, 255, 178), 22),
        }
        gp_eyebrow = "ACTUAL IN-GAME FOOTAGE  ·  ANDROID"
        gp_badges = [
            make_pill_label("1-TAP TACTICAL PUZZLE", (178, 102, 255), 24, pad_x=26, h=48),
            make_pill_label("60-FPS REAL-TIME COMBAT", (92, 255, 98), 24, pad_x=26, h=48),
            make_pill_label("MUTATIONS & LEVEL EDITOR", (255, 152, 54), 24, pad_x=26, h=48),
        ]

    # Pre-render gameplay eyebrow text strip
    ey_im = Image.new("RGBA", (900, 42), (0, 0, 0, 0))
    ed = ImageDraw.Draw(ey_im)
    f_ey = load_mono(20, bold=True)
    ew = ed.textlength(gp_eyebrow, font=f_ey)
    ed.text((450 - ew * 0.5, 9), gp_eyebrow, font=f_ey, fill=(175, 228, 198, 225))
    ey_arr = np.array(ey_im, dtype=np.uint8)

    # Discreet Orbit telemetry tag
    orb_im = Image.new("RGBA", (540, 36), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb_im)
    f_om = load_mono(18, bold=True)
    orb_txt = "ACHERON IV ORBIT  //  T+144:00:00"
    od.text((4, 6), orb_txt, font=f_om, fill=(145, 212, 205, 175))
    orb_arr = np.array(orb_im, dtype=np.uint8)

    return {
        # Pre-render with generous padding for zoom/shake safety
        "t1_im": t1_im,
        "breed_im": breed_im,
        "sub_tight": pack_tight_rgba(sub_im),
        "lt_stalker": lt_stalker,
        "lt_acid": lt_acid,
        "lt_coloss": lt_coloss,
        "lt_hangar": lt_hangar,
        "phones": phones,
        "phone_labels": phone_labels,
        "gp_eyebrow": ey_arr,
        "gp_badges": gp_badges,
        "orb_tag": orb_arr,
        "outro_tight": pack_tight_rgba(Image.fromarray(make_outro_card(lang))),
        "f_mono_lg": load_mono(30, bold=True),
        "f_mono_sm": load_mono(20, bold=False),
        "f_bahn_sm": load_bahn(24, "SemiBold"),
    }


def rifle_flash_level(t: float, bursts: list[tuple[float, int]], rate_hz: float) -> float:
    lvl = 0.0
    step = 1.0 / rate_hz
    for t0, rounds in bursts:
        dt = t - t0
        if 0.0 <= dt < rounds * step + 0.04:
            phase = (dt % step) / step
            if phase < 0.42:
                lvl = max(lvl, (1.0 - phase / 0.42) ** 1.4)
    return lvl


def render_frame(f_idx: int, lang: str, sh: dict, la: dict) -> np.ndarray:
    t = f_idx / float(FPS)
    imgs = sh["imgs"]
    glows = sh["glows"]
    pts = sh["particles"]

    bar_h = BAR_SCOPE
    chroma_px = 0
    flash_alpha = 0.0
    flash_rgb = (240, 255, 240)
    apply_vig = True
    apply_grain = True

    # ------------------------------------------------------------------
    # 1. COLD OPEN (0.0 - 3.5s)
    # ------------------------------------------------------------------
    if t < 3.5:
        frame = render_cold_open(t, lang, la["f_mono_lg"], la["f_mono_sm"], la["f_bahn_sm"], sh["scanlines"])
        apply_vig = True

    # ------------------------------------------------------------------
    # 2. ACT I: ORBIT (3.5 - 11.0s)
    # ------------------------------------------------------------------
    elif t < 11.0:
        u = (t - 3.5) / 7.5
        im = imgs["orbit_derelict"]
        zoom = 1.01 + 0.14 * u
        cx = 0.50 - 0.075 * ease_in_out(u)
        cy = 0.50 - 0.055 * ease_in_out(u)
        frame, box = crop_ken_burns(im, cx, cy, zoom)

        # Blinking crimson distress beacon on ship's tower (0.394, 0.262)
        bx, by = map_norm_to_screen(0.394, 0.262, im.width, im.height, box)
        pulse = (math.sin(2.0 * math.pi * (t / 1.32) - 0.4) * 0.5 + 0.5) ** 5.5
        base_glow = 0.26 + 0.92 * pulse
        stamp_glow_add(frame, glows["beacon"], bx, by, (255, 36, 28), base_glow)
        stamp_glow_add(frame, glows["flare_h"], bx, by, (255, 65, 52), 0.18 + 0.68 * pulse)

        draw_particles(frame, pts["dust"], t, "dust", BAR_SCOPE, H - BAR_SCOPE)

        # Discreet telemetry timestamp upper-left
        if 4.1 <= t <= 8.6:
            oa = smoothstep((t - 4.1) / 0.5) * (1.0 - smoothstep((t - 7.9) / 0.7))
            stamp_rgba(frame, la["orb_tag"], 68, BAR_SCOPE + 26, oa)

        # Smooth fade-in from cold open & brief dark dissolve to Tracker
        if t < 4.05:
            frame = (frame.astype(np.float32) * smoothstep((t - 3.5) / 0.55)).astype(np.uint8)
        elif t > 10.65:
            frame = (frame.astype(np.float32) * (1.0 - smoothstep((t - 10.65) / 0.35))).astype(np.uint8)

    # ------------------------------------------------------------------
    # 3. ACT I: THE TRACKER (11.0 - 18.5s)
    # ------------------------------------------------------------------
    elif t < 18.5:
        u = (t - 11.0) / 7.5
        im = imgs["marine_last_stand"]
        zoom = 1.02 + 0.17 * (u ** 1.15)
        cx = 0.49 - 0.065 * u
        cy = 0.50 - 0.020 * u
        # Rising tension tremor near 17.2 - 18.5
        trem = clamp01((t - 17.0) / 1.5) ** 2 * 5.0
        sx = math.sin(t * 2.4) * 2.2 + trem * math.sin(t * 68.0)
        sy = math.cos(t * 1.9) * 1.8 + trem * math.cos(t * 81.0)
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        # Locked emerald animated radar sweep on marine's handheld motion tracker (0.395, 0.703)
        tx, ty = map_norm_to_screen(0.395, 0.703, im.width, im.height, box)
        rad = 0.049 * W * zoom
        draw_tracker_radar_overlay(frame, tx, ty, rad, t)

        # Subtle red corridor alarm light breathing at left & right sconces
        alarm_b = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(t * (2.6 + 1.8 * u))) ** 2.2
        lx, ly = map_norm_to_screen(0.242, 0.214, im.width, im.height, box)
        rx, ry = map_norm_to_screen(0.597, 0.240, im.width, im.height, box)
        stamp_glow_add(frame, glows["alarm"], lx, ly, (255, 28, 22), alarm_b * 0.42)
        stamp_glow_add(frame, glows["alarm"], rx, ry, (255, 28, 22), alarm_b * 0.34)
        stamp_glow_add(frame, glows["flare_h"], lx, ly, (255, 50, 40), alarm_b * 0.35)

        # Electrical panel spark flashes (synced to 12.1 & 15.7 audio crackles!)
        for tsp in (12.1, 15.7):
            dt_s = t - tsp
            if 0.0 <= dt_s < 0.42:
                flick = (0.5 + 0.5 * math.sin(dt_s * 95.0)) * (1.0 - dt_s / 0.42)
                px, py = map_norm_to_screen(0.219, 0.415, im.width, im.height, box)
                stamp_glow_add(frame, glows["spark"], px, py, (255, 215, 130), flick * 0.72)

        draw_particles(frame, pts["dust"], t, "dust", BAR_SCOPE, H - BAR_SCOPE)

        if t < 11.40:
            frame = (frame.astype(np.float32) * smoothstep((t - 11.0) / 0.40)).astype(np.uint8)
        if t > 18.22:
            chroma_px = int((t - 18.22) / 0.28 * 9)

    # ------------------------------------------------------------------
    # 4. TITLE CARD SLAM 1 (18.5 - 20.5s — BRAAAM!)
    # ------------------------------------------------------------------
    elif t < 20.5:
        dt = t - 18.5
        u = dt / 2.0
        frame = np.full((H, W, 3), (3, 5, 4), dtype=np.uint8)
        # Subtle dark emerald radial backlight pulse
        stamp_glow_add(frame, glows["boom"], W * 0.5, H * 0.5, (55, 165, 60), 0.28 * math.exp(-dt * 0.9) + 0.08)
        draw_particles(frame, pts["title"], t, "title_spores", BAR_SCOPE, H - BAR_SCOPE)

        # Subtle punch-in recoil on slam -> ominous slow zoom forward (always >= 1.03 for safe shake bounds!)
        sc = (1.18 - 0.14 * ease_out_cubic(dt / 0.18)) if dt < 0.18 else (1.04 + 0.08 * ((dt - 0.18) / 1.82))
        sx, sy = decay_shake(t, [18.5], 16.0, rate=11.0)
        card = resize_rgba_safe(la["t1_im"], sc, sx, sy)
        fade_end = 1.0 - smoothstep((dt - 1.78) / 0.22)
        stamp_rgba(frame, card, 0, 0, fade_end)

        if dt < 0.16:
            flash_alpha = (1.0 - dt / 0.16) ** 2.2 * 0.72
            flash_rgb = (225, 255, 215)
        if dt < 0.40:
            chroma_px = int((1.0 - dt / 0.40) ** 1.8 * 16)
        elif dt > 1.88:
            chroma_px = 7

    # ------------------------------------------------------------------
    # 5. ACT II: CORRIDOR AMBUSH (20.5 - 28.0s)
    # ------------------------------------------------------------------
    elif t < 28.0:
        dt = t - 20.5
        u = dt / 7.5
        im = imgs["corridor_stalkers"]
        zoom = 1.03 + 0.17 * u
        cx = 0.50 + 0.085 * u
        cy = 0.50 + 0.025 * u
        sx_i, sy_i = decay_shake(t, [20.5], 11.0, rate=10.0)
        # Organic handheld micro-drift
        sx = sx_i + 4.5 * math.sin(t * 2.9) + 1.8 * math.sin(t * 7.4)
        sy = sy_i + 3.2 * math.cos(t * 2.3) + 1.4 * math.cos(t * 6.1)
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        # Flickering red emergency alarm strobe on left bulkhead lamp (0.367, 0.184)
        strobe = ((0.5 + 0.5 * math.sin(t * 5.8)) ** 3.2) * (0.82 + 0.18 * math.sin(t * 37.0))
        ax, ay = map_norm_to_screen(0.367, 0.184, im.width, im.height, box)
        stamp_glow_add(frame, glows["alarm"], ax, ay, (255, 26, 22), 0.25 + 0.65 * strobe)
        stamp_glow_add(frame, glows["flare_h"], ax, ay, (255, 70, 58), 0.18 + 0.55 * strobe)

        # Flashlight glints
        fl_p = 0.35 + 0.25 * math.sin(t * 11.0)
        for fnx, fny in [(0.224, 0.338), (0.456, 0.562), (0.506, 0.420)]:
            fx, fy = map_norm_to_screen(fnx, fny, im.width, im.height, box)
            stamp_glow_add(frame, glows["laser"], fx, fy, (195, 235, 255), fl_p)

        draw_particles(frame, pts["violet"], t, "violet_spores", BAR_SCOPE, H - BAR_SCOPE)

        # Unit lower-third tag
        if 21.15 <= t <= 27.40:
            enter = ease_out_cubic((t - 21.15) / 0.35)
            exit_a = 1.0 - smoothstep((t - 26.95) / 0.45)
            slide_x = int(78 - (1.0 - enter) * 65)
            stamp_rgba(frame, la["lt_stalker"], slide_x, H - BAR_SCOPE - 122, enter * exit_a)

        if dt < 0.12:
            flash_alpha = (1.0 - dt / 0.12) * 0.35
            chroma_px = int((1.0 - dt / 0.12) * 10)

    # ------------------------------------------------------------------
    # 6. ACT II: ACID BREACH (28.0 - 35.0s)
    # ------------------------------------------------------------------
    elif t < 35.0:
        dt = t - 28.0
        u = dt / 7.0
        im = imgs["acid_ambush"]
        zoom = 1.04 + 0.15 * u
        cx = 0.48 + 0.08 * u
        cy = 0.52 - 0.01 * u
        mf = rifle_flash_level(t, ACID_RIFLE_BURSTS, 13.0)
        sx_i, sy_i = decay_shake(t, [28.0], 18.0, rate=9.0)
        sx = sx_i + 3.8 * math.sin(t * 3.4) + mf * 5.2 * math.sin(t * 115.0)
        sy = sy_i + 2.8 * math.cos(t * 2.9) + mf * 3.8 * math.cos(t * 130.0)
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        # Synchronized pulse-rifle muzzle flash bursts locked to (0.392, 0.542)
        if mf > 0.02:
            mx, my = map_norm_to_screen(0.392, 0.542, im.width, im.height, box)
            stamp_glow_add(frame, glows["muzzle"], mx, my, (255, 222, 132), mf * 0.92)
            stamp_glow_add(frame, glows["flare_h"], mx, my, (255, 238, 175), mf * 0.65)

        # Pulsating neon-green acid corrosion glow at barrel (0.880, 0.520) & spitter (0.71, 0.56)
        ag = 0.32 + 0.28 * math.sin(t * 6.4) + 0.12 * math.sin(t * 17.0)
        bx, by = map_norm_to_screen(0.880, 0.520, im.width, im.height, box)
        spx, spy = map_norm_to_screen(0.710, 0.560, im.width, im.height, box)
        stamp_glow_add(frame, glows["muzzle"], bx, by, (105, 255, 58), ag)
        stamp_glow_add(frame, glows["beacon"], spx, spy, (95, 255, 52), ag * 0.72)

        # Upward floating glowing neon-green acid droplets!
        draw_particles(frame, pts["acid"], t, "acid", BAR_SCOPE, H - BAR_SCOPE)

        if 28.75 <= t <= 34.45:
            enter = ease_out_cubic((t - 28.75) / 0.32)
            exit_a = 1.0 - smoothstep((t - 34.00) / 0.45)
            stamp_rgba(frame, la["lt_acid"], int(78 - (1.0 - enter) * 65), H - BAR_SCOPE - 122, enter * exit_a)

        if dt < 0.15:
            flash_alpha = (1.0 - dt / 0.15) ** 1.8 * 0.52
            flash_rgb = (205, 255, 185)
        if dt < 0.28:
            chroma_px = int((1.0 - dt / 0.28) * 14)

    # ------------------------------------------------------------------
    # 7. ACT II: FIRE VS TITAN (35.0 - 42.5s — BRAAAM!)
    # ------------------------------------------------------------------
    elif t < 42.5:
        dt = t - 35.0
        u = dt / 7.5
        im = imgs["pyro_vs_colossus"]
        zoom = 1.04 + 0.17 * u
        cx = 0.50 - 0.065 * u
        cy = 0.49 - 0.045 * u
        sx_i, sy_i = decay_shake(t, [35.0], 22.0, rate=7.8)
        sx_s, sy_s = decay_shake(t, COLOSSUS_STOMPS, 10.5, rate=9.5, freq=32.0)
        sx = sx_i + sx_s + 3.5 * math.sin(t * 3.1)
        sy = sy_i + sy_s + 2.6 * math.cos(t * 2.7)
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        # Warm flickering orange flamethrower roar synced to audio bursts (35.25-38.55, 39.2-42.0)
        flame_on = 0.0
        if 35.15 <= t <= 38.65:
            flame_on = smoothstep((t - 35.15) / 0.18) * (1.0 - smoothstep((t - 38.15) / 0.50))
        elif 39.10 <= t <= 42.20:
            flame_on = smoothstep((t - 39.10) / 0.18) * (1.0 - smoothstep((t - 41.70) / 0.50))
        flick = 0.62 + 0.38 * math.sin(t * 23.0 + math.sin(t * 7.5))
        fl_i = (0.24 + 0.62 * flame_on) * flick

        fx, fy = map_norm_to_screen(0.565, 0.555, im.width, im.height, box)
        nx, ny = map_norm_to_screen(0.655, 0.600, im.width, im.height, box)
        cx_c, cy_c = map_norm_to_screen(0.365, 0.405, im.width, im.height, box)
        stamp_glow_add(frame, glows["flame"], fx, fy, (255, 132, 32), fl_i)
        stamp_glow_add(frame, glows["muzzle"], nx, ny, (255, 205, 92), fl_i * 0.72)
        stamp_glow_add(frame, glows["beacon"], cx_c, cy_c, (255, 118, 24), 0.38 + 0.34 * math.sin(t * 4.8))

        # Blazing orange-gold elongated embers whipping right-to-left!
        draw_particles(frame, pts["embers"], t, "embers", BAR_SCOPE, H - BAR_SCOPE)

        if 35.75 <= t <= 41.90:
            enter = ease_out_cubic((t - 35.75) / 0.32)
            exit_a = 1.0 - smoothstep((t - 41.45) / 0.45)
            stamp_rgba(frame, la["lt_coloss"], int(78 - (1.0 - enter) * 65), H - BAR_SCOPE - 122, enter * exit_a)

        if dt < 0.16:
            flash_alpha = (1.0 - dt / 0.16) ** 1.8 * 0.62
            flash_rgb = (255, 205, 145)
        if dt < 0.32:
            chroma_px = int((1.0 - dt / 0.32) * 16)

    # ------------------------------------------------------------------
    # 8. ACT II: TOTAL HANGAR WAR (42.5 - 49.5s — BRAAAM!)
    # ------------------------------------------------------------------
    elif t < 49.5:
        dt = t - 42.5
        u = dt / 7.0
        im = imgs["siege_battle_wide"]
        # Sweeping panoramic camera glide across the entire battle
        zoom = 1.15 + 0.05 * math.sin(u * math.pi)
        cx = 0.435 + 0.13 * ease_in_out(u)
        cy = 0.505 - 0.02 * math.sin(u * math.pi)
        sx_i, sy_i = decay_shake(t, [42.5], 20.0, rate=8.0)
        sx_t, sy_t = decay_shake(t, TANK_BOOMS, 26.0, rate=6.8, freq=42.0)
        sx = sx_i + sx_t + 3.2 * math.sin(t * 3.7)
        sy = sy_i + sy_t + 2.4 * math.cos(t * 2.9)
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        # Siege tank cannon boom flashes synced to 44.50 & 48.10!
        for tb in TANK_BOOMS:
            dtb = t - tb
            if 0.0 <= dtb < 0.55:
                be = math.exp(-dtb * 7.5)
                tx, ty = map_norm_to_screen(0.655, 0.455, im.width, im.height, box)
                stamp_glow_add(frame, glows["boom"], tx, ty, (255, 198, 92), be * 1.05)
                stamp_glow_add(frame, glows["flare_wide"], tx, ty, (255, 226, 158), be * 0.75)
                if dtb < 0.10:
                    flash_alpha = max(flash_alpha, (1.0 - dtb / 0.10) * 0.30)
                    flash_rgb = (255, 224, 170)
                    chroma_px = max(chroma_px, int((1.0 - dtb / 0.10) * 11))

        # Rhythmic gunfire & turret strobes
        rf = rifle_flash_level(t, HANGAR_RIFLES, 14.2)
        if rf > 0.02:
            for rnx, rny, g_m in [(0.608, 0.552, 0.72), (0.892, 0.580, 0.78), (0.665, 0.690, 0.55), (0.830, 0.720, 0.60)]:
                rx, ry = map_norm_to_screen(rnx, rny, im.width, im.height, box)
                stamp_glow_add(frame, glows["beacon"], rx, ry, (255, 200, 108), rf * g_m)

        # Cyan electric spark flashes near Web Brood (0.215, 0.450)
        arc_lvl = 0.22 + 0.16 * max(0.0, math.sin(t * 29.0))
        for ta in HANGAR_ARCS:
            dta = t - ta
            if 0.0 <= dta < 0.85:
                arc_lvl += math.exp(-dta * 2.8) * (0.5 + 0.5 * math.sin(dta * 68.0)) * 0.85
        wx, wy = map_norm_to_screen(0.215, 0.450, im.width, im.height, box)
        stamp_glow_add(frame, glows["spark"], wx, wy, (82, 212, 255), min(1.2, arc_lvl))

        draw_particles(frame, pts["hangar"], t, "hangar_sparks", BAR_SCOPE, H - BAR_SCOPE)

        if 43.20 <= t <= 48.95:
            enter = ease_out_cubic((t - 43.20) / 0.32)
            exit_a = 1.0 - smoothstep((t - 48.50) / 0.45)
            stamp_rgba(frame, la["lt_hangar"], int(78 - (1.0 - enter) * 65), H - BAR_SCOPE - 122, enter * exit_a)

        if dt < 0.16:
            flash_alpha = max(flash_alpha, (1.0 - dt / 0.16) ** 1.8 * 0.58)
            flash_rgb = (255, 232, 198)
        if dt < 0.30:
            chroma_px = max(chroma_px, int((1.0 - dt / 0.30) * 14))

    # ------------------------------------------------------------------
    # 9. ACT III: REAL GAMEPLAY REVEAL (49.5 - 57.5s — 3D Phone Showcase!)
    # ------------------------------------------------------------------
    elif t < 57.5:
        dt = t - 49.5
        # Smoothly open cinema bars from 132px -> 32px so vertical phones are HUGE & crystal clear!
        open_u = ease_out_cubic(dt / 0.42)
        bar_h = int(round(BAR_SCOPE * (1.0 - open_u) + 32 * open_u))

        frame = sh["gp_bg"].copy()
        # Subtle atmospheric pulsing glow orbs behind the 3 phones
        stamp_glow_add(frame, glows["boom"], 490, 520, (135, 65, 225), 0.19)
        stamp_glow_add(frame, glows["boom"], 960, 505, (65, 215, 95), 0.24 + 0.04 * math.sin(t * 2.8))
        stamp_glow_add(frame, glows["boom"], 1430, 520, (225, 118, 42), 0.19)
        draw_particles(frame, pts["title"], t, "title_spores", bar_h, H - bar_h)

        # Eyebrow header top center
        ey_a = smoothstep(dt / 0.45)
        stamp_rgba(frame, la["gp_eyebrow"], W // 2 - 450, 48, ey_a)

        # Staggered smooth upward glide entrance for the 3 framed Android phones
        e_c = ease_out_cubic(dt / 0.55)
        e_l = ease_out_cubic((dt - 0.14) / 0.58)
        e_r = ease_out_cubic((dt - 0.24) / 0.58)
        bob_c = math.sin(t * 1.9) * 5.0
        bob_l = math.sin(t * 1.9 + 1.2) * 6.0
        bob_r = math.sin(t * 1.9 + 2.4) * 6.0

        # Smooth crossfade at t=53.60..54.05 on side phones to also showcase Ship Map & Level Editor!
        swap_u = smoothstep((t - 53.60) / 0.45)

        ph_l_a = la["phones"]["left_a"]
        ph_l_b = la["phones"]["left_b"]
        ph_c   = la["phones"]["center"]
        ph_r_a = la["phones"]["right_a"]
        ph_r_b = la["phones"]["right_b"]

        lx = 490 - ph_l_a.shape[1] // 2
        ly = int(532 - ph_l_a.shape[0] // 2 + (1.0 - e_l) * 140 + bob_l)
        cx_p = 960 - ph_c.shape[1] // 2
        cy_p = int(520 - ph_c.shape[0] // 2 + (1.0 - e_c) * 120 + bob_c)
        rx = 1430 - ph_r_a.shape[1] // 2
        ry = int(532 - ph_r_a.shape[0] // 2 + (1.0 - e_r) * 140 + bob_r)

        if swap_u < 0.999:
            stamp_rgba(frame, ph_l_a, lx, ly, e_l * (1.0 - swap_u))
            stamp_rgba(frame, ph_r_a, rx, ry, e_r * (1.0 - swap_u))
        if swap_u > 0.001:
            stamp_rgba(frame, ph_l_b, lx, ly, e_l * swap_u)
            stamp_rgba(frame, ph_r_b, rx, ry, e_r * swap_u)
        stamp_rgba(frame, ph_c, cx_p, cy_p, e_c)

        # Subtle emerald holographic scan beam gliding across center hero phone
        scan_y = int(cy_p + 70 + ((t * 185.0) % 610))
        if bar_h < scan_y < H - bar_h - 4:
            sx0, sx1 = cx_p + 62, cx_p + ph_c.shape[1] - 62
            p = frame[scan_y:scan_y + 3, sx0:sx1].astype(np.uint16)
            p[:, :, 1] += int(44 * e_c)
            p[:, :, 2] += int(24 * e_c)
            frame[scan_y:scan_y + 3, sx0:sx1] = np.minimum(p, 255).astype(np.uint8)

        # Per-phone top pill callouts matching displayed screens 100%
        lbls = la["phone_labels"]
        if swap_u < 0.999:
            lla, lra = lbls["left_a"], lbls["right_a"]
            stamp_rgba(frame, lla, 490 - lla.shape[1] // 2, 134, e_l * (1.0 - swap_u))
            stamp_rgba(frame, lra, 1430 - lra.shape[1] // 2, 134, e_r * (1.0 - swap_u))
        if swap_u > 0.001:
            llb, lrb = lbls["left_b"], lbls["right_b"]
            stamp_rgba(frame, llb, 490 - llb.shape[1] // 2, 134, e_l * swap_u)
            stamp_rgba(frame, lrb, 1430 - lrb.shape[1] // 2, 134, e_r * swap_u)
        lc = lbls["center"]
        stamp_rgba(frame, lc, 960 - lc.shape[1] // 2, 108, e_c)

        # Bottom 3 headline callout badges row
        badges = la["gp_badges"]
        gap = 34
        tot_bw = sum(b.shape[1] for b in badges) + gap * 2
        bx_cur = (W - tot_bw) // 2
        for bi, b_arr in enumerate(badges):
            ba = ease_out_cubic((dt - 0.35 - bi * 0.12) / 0.38)
            by_pos = int(946 + (1.0 - ba) * 28)
            stamp_rgba(frame, b_arr, bx_cur, by_pos, ba)
            bx_cur += b_arr.shape[1] + gap

        if dt < 0.14:
            flash_alpha = (1.0 - dt / 0.14) * 0.32
            flash_rgb = (180, 255, 210)
        if t > 57.32:
            chroma_px = int((t - 57.32) / 0.18 * 12)

    # ------------------------------------------------------------------
    # 10. ACT III: RAPID-FIRE CLIMAX MONTAGE + DEAD SILENCE (57.5 - 63.5s)
    # ------------------------------------------------------------------
    elif t < 62.90:
        seg = MONTAGE_SEGMENTS[-1]
        for s in MONTAGE_SEGMENTS:
            if s[0] <= t < s[1]:
                seg = s
                break
        t0, t1, nm, (cx0, cy0), (cx1, cy1), z0, z1, f_col = seg
        dt = t - t0
        u = clamp01(dt / max(0.01, t1 - t0))
        im = imgs[nm]
        zoom = z0 + (z1 - z0) * (u ** 0.85)
        cx = cx0 + (cx1 - cx0) * u
        cy = cy0 + (cy1 - cy0) * u

        is_reaper = (nm == "blade_reaper_closeup")
        sx_i, sy_i = decay_shake(t, [t0], 24.0 if not is_reaper else 28.0, rate=11.0, freq=58.0)
        if is_reaper:
            # Escalating terrifying vibration into the cutoff!
            vib = (u ** 1.7) * 9.5
            sx = sx_i + vib * math.sin(t * 92.0)
            sy = sy_i + vib * math.cos(t * 107.0)
        else:
            sx, sy = sx_i, sy_i
        frame, box = crop_ken_burns(im, cx, cy, zoom, sx, sy)

        if is_reaper:
            # Pulsing razor-sharp electric-blue laser dot locked onto the Reaper's skull (0.459, 0.347)!
            lx, ly = map_norm_to_screen(0.459, 0.347, im.width, im.height, box)
            lp = 0.65 + 0.65 * (0.5 + 0.5 * math.sin(t * 28.0)) + 0.45 * u
            stamp_glow_add(frame, glows["laser"], lx, ly, (85, 195, 255), lp)
            stamp_glow_add(frame, glows["flare_wide"], lx, ly, (72, 182, 255), 0.35 + 0.72 * u)
            if u > 0.78:
                chroma_px = max(chroma_px, int((u - 0.78) / 0.22 * 15))
        elif nm == "pyro_vs_colossus":
            draw_particles(frame, pts["embers"], t, "embers", BAR_SCOPE, H - BAR_SCOPE)
        elif nm == "acid_ambush":
            draw_particles(frame, pts["acid"], t, "acid", BAR_SCOPE, H - BAR_SCOPE)

        # Hard flash + RGB glitch split on every smash cut!
        if dt < 0.095:
            flash_alpha = (1.0 - dt / 0.095) ** 1.6 * 0.62
            flash_rgb = f_col
        if dt < 0.16:
            chroma_px = max(chroma_px, int((1.0 - dt / 0.16) * 20))

    elif t < 63.50:
        # 0.60s CHILLING DEAD SILENCE! Pure darkness + single faint emerald sonar ping ring at 63.06
        frame = np.zeros((H, W, 3), dtype=np.uint8)
        apply_grain = False
        apply_vig = False
        dt_p = t - 63.06
        if 0.0 <= dt_p < 0.44:
            rr = 14.0 + dt_p * 340.0
            env = (1.0 - dt_p / 0.44) ** 1.6 * 0.45
            ring_im = Image.new("L", (W, H), 0)
            ImageDraw.Draw(ring_im).ellipse([W // 2 - rr, H // 2 - rr, W // 2 + rr, H // 2 + rr], outline=int(255 * env), width=3)
            rm = np.array(ring_im, dtype=np.uint16)
            frame[:, :, 0] = ((rm * 70) >> 8).astype(np.uint8)
            frame[:, :, 1] = ((rm * 255) >> 8).astype(np.uint8)
            frame[:, :, 2] = ((rm * 145) >> 8).astype(np.uint8)
            stamp_glow_add(frame, glows["laser"], W * 0.5, H * 0.5, (105, 255, 130), env * 0.9)

    # ------------------------------------------------------------------
    # 11. MASSIVE TITLE SLAM: BREED (63.5 - 68.5s — BIGGEST BRAAAM!)
    # ------------------------------------------------------------------
    elif t < 68.5:
        dt = t - 63.5
        u = dt / 5.0
        im = imgs["thumbnail_keyart"]
        # Dramatic slow reverse pull-out over dark smoky keyart
        zoom = 1.13 - 0.09 * ease_out_cubic(u)
        sx, sy = decay_shake(t, [63.5], 30.0, rate=6.4, freq=48.0)
        frame, _ = crop_ken_burns(im, 0.50, 0.50, zoom, sx, sy)
        # Darken & mood-suppress background so metallic BREED pops like a nuclear blast
        frame = (frame.astype(np.float32) * (0.42 - 0.06 * u)).astype(np.uint8)
        # Smooth central dark band behind letters (zero hard step)
        frame = ((frame.astype(np.uint16) * sh["title_band"]) >> 8).astype(np.uint8)

        # Piercing anamorphic green-white horizontal streak pulsing on slam
        streak_i = 0.24 + 0.95 * math.exp(-dt * 2.2)
        stamp_glow_add(frame, glows["flare_wide"], W * 0.5, H * 0.5 - 22, (135, 255, 118), streak_i)
        draw_particles(frame, pts["title"], t, "title_spores", BAR_SCOPE, H - BAR_SCOPE)

        # Giant metallic B R E E D punching into frame then creeping subtly forward (always >= 1.04 for safe shake!)
        sc = (1.28 - 0.24 * ease_out_cubic(dt / 0.19)) if dt < 0.19 else (1.04 + 0.055 * ((dt - 0.19) / 4.81))
        title_r = resize_rgba_safe(la["breed_im"], sc, sx * 0.65, sy * 0.65)
        stamp_rgba(frame, title_r, 0, 0, 1.0)

        # Sweeping subtle specular glint across the logo (dt 0.9 -> 2.7)
        if 0.9 <= dt <= 2.7:
            gu = (dt - 0.9) / 1.8
            gx = 240 + gu * 1440
            stamp_glow_add(frame, glows["beacon"], gx, H * 0.5 - 40, (215, 255, 220), 0.34 * math.sin(gu * math.pi))

        # Subtitle fading up cleanly underneath
        if dt >= 0.45:
            sa = smoothstep((dt - 0.45) / 0.55)
            stamp_rgba_tight(frame, la["sub_tight"], 0, 0, sa)

        if dt < 0.24:
            flash_alpha = (1.0 - dt / 0.24) ** 2.2 * 0.92
            flash_rgb = (238, 255, 232)
        if dt < 0.52:
            chroma_px = int((1.0 - dt / 0.52) ** 1.9 * 24)

        # Smooth fade out to Outro crossfade
        if t > 68.10:
            frame = (frame.astype(np.float32) * (1.0 - smoothstep((t - 68.10) / 0.40))).astype(np.uint8)

    # ------------------------------------------------------------------
    # 12. OUTRO / GOOGLE PLAY CALL TO ACTION (68.5 - 74.0s)
    # ------------------------------------------------------------------
    else:
        dt = t - 68.5
        u = dt / 5.5
        bar_h = 42
        im = imgs["orbit_derelict"]
        zoom = 1.08 + 0.06 * u
        frame, box = crop_ken_burns(im, 0.52 - 0.03 * u, 0.50, zoom)
        frame = (frame.astype(np.float32) * 0.38).astype(np.uint8)

        # Subtle distant blinking beacon behind card
        bx, by = map_norm_to_screen(0.394, 0.262, im.width, im.height, box)
        pulse = (math.sin(2.0 * math.pi * (t / 1.35)) * 0.5 + 0.5) ** 5.0
        stamp_glow_add(frame, glows["beacon"], bx, by, (255, 42, 32), 0.25 + 0.55 * pulse)
        draw_particles(frame, pts["dust"], t, "dust", bar_h, H - bar_h)

        # Gentle fade/slide-in of Outro end-card
        ca = ease_out_cubic(dt / 0.50)
        stamp_rgba_tight(frame, la["outro_tight"], 0, int((1.0 - ca) * 18), ca)

        # Subtle pulsing glow halo around the Google Play pill
        gp_pulse = 0.08 + 0.08 * math.sin(t * 3.4)
        stamp_glow_add(frame, glows["flare_h"], 620, 629, (115, 255, 95), gp_pulse * ca)

        # Clean fade-in from Title Slam & final fade-to-black 73.2 -> 74.0
        if dt < 0.38:
            frame = (frame.astype(np.float32) * smoothstep(dt / 0.38)).astype(np.uint8)
        elif t > 73.15:
            frame = (frame.astype(np.float32) * (1.0 - smoothstep((t - 73.15) / 0.85))).astype(np.uint8)

    # ------------------------------------------------------------------
    # Global Film Finishing: Chroma Split, Flash, Vignette, 35mm Grain, Letterbox
    # ------------------------------------------------------------------
    y_lo, y_hi = bar_h, H - bar_h
    if chroma_px > 0:
        apply_chroma_aberration(frame, chroma_px, y_lo, y_hi)

    if apply_vig and apply_grain:
        g = sh["grains"][f_idx % len(sh["grains"])]
        if f_idx & 8:
            g = g[::-1]
        if f_idx & 16:
            g = g[:, ::-1]
        tmp = frame[y_lo:y_hi].astype(np.int16)
        tmp *= sh["vig"][y_lo:y_hi]
        tmp >>= 7
        tmp += g[y_lo:y_hi]
        np.clip(tmp, 0, 255, out=tmp)
        frame[y_lo:y_hi] = tmp.astype(np.uint8)
    elif apply_vig:
        tmp = frame[y_lo:y_hi].astype(np.int16)
        tmp *= sh["vig"][y_lo:y_hi]
        tmp >>= 7
        frame[y_lo:y_hi] = tmp.astype(np.uint8)
    elif apply_grain:
        g = sh["grains"][f_idx % len(sh["grains"])]
        tmp = frame[y_lo:y_hi].astype(np.int16)
        tmp += g[y_lo:y_hi]
        np.clip(tmp, 0, 255, out=tmp)
        frame[y_lo:y_hi] = tmp.astype(np.uint8)

    if flash_alpha > 0.005:
        fa = min(1.0, flash_alpha)
        sub = frame[y_lo:y_hi].astype(np.float32)
        fc = np.array(flash_rgb, dtype=np.float32)[None, None, :]
        frame[y_lo:y_hi] = (sub * (1.0 - fa) + fc * fa).astype(np.uint8)

    # Pure black 2.39:1 anamorphic cinema bars
    if bar_h > 0:
        frame[:bar_h] = 0
        frame[H - bar_h:] = 0

    return frame


def render_trailer(lang: str, sh: dict, preview_times: list[float]):
    la = preload_lang_assets(lang)
    wav_path = os.path.join(AUDIO_DIR, f"mix_{lang}.wav")
    out_mp4 = os.path.join(BASE_DIR, f"BREED_Trailer_{lang.upper()}.mp4")
    if not os.path.exists(wav_path):
        raise FileNotFoundError(f"Missing mixed audio WAV: {wav_path}")

    preview_frames = {int(round(pt * FPS)): pt for pt in preview_times}

    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "pipe:0",
        "-i", wav_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1",
        "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "fast",
        "-g", str(FPS * 2), "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest",
        out_mp4,
    ]
    print(f"\n=== Encoding {out_mp4} ({TOTAL_FRAMES} frames @ {FPS}fps, {DURATION:.1f}s) ===")
    t_start = time.time()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f_idx in range(TOTAL_FRAMES):
            frame = render_frame(f_idx, lang, sh, la)
            if f_idx in preview_frames:
                pt = preview_frames[f_idx]
                pp = os.path.join(PREVIEW_DIR, f"{lang}_{pt:05.1f}s.png")
                Image.fromarray(frame).save(pp, "PNG")
            proc.stdin.write(frame.tobytes())
            if (f_idx + 1) % 300 == 0 or f_idx == TOTAL_FRAMES - 1:
                el = time.time() - t_start
                fps_eff = (f_idx + 1) / max(el, 0.01)
                eta = (TOTAL_FRAMES - f_idx - 1) / max(fps_eff, 0.01)
                print(f"  [{lang.upper()}] {f_idx + 1:4d}/{TOTAL_FRAMES} ({100*(f_idx+1)/TOTAL_FRAMES:5.1f}%) | {fps_eff:5.1f} fps | elapsed {el:5.1f}s | ETA {eta:4.1f}s", flush=True)
    finally:
        proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg failed with exit code {rc} for {lang}")
    sz_mb = os.path.getsize(out_mp4) / (1024 * 1024)
    print(f"DONE {out_mp4} — {sz_mb:.2f} MB in {time.time() - t_start:.1f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["de", "en", "both"], default="both")
    ap.add_argument("--previews-only", action="store_true", help="Render only keyframe PNG previews (fast QA)")
    args = ap.parse_args()

    langs = ["de", "en"] if args.lang == "both" else [args.lang]
    # Keyframe timestamps spanning every single act!
    preview_times = [2.2, 6.8, 15.4, 19.3, 24.0, 31.1, 37.2, 44.6, 51.8, 55.6, 62.2, 65.8, 71.2]

    sh = preload_shared_assets()
    if args.previews_only:
        for lg in langs:
            la = preload_lang_assets(lg)
            for pt in preview_times:
                fr = render_frame(int(round(pt * FPS)), lg, sh, la)
                pp = os.path.join(PREVIEW_DIR, f"{lg}_{pt:05.1f}s.png")
                Image.fromarray(fr).save(pp, "PNG")
                print("Saved preview", pp)
    else:
        for lg in langs:
            render_trailer(lg, sh, preview_times)


if __name__ == "__main__":
    main()
