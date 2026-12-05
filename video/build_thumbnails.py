"""Generate high-impact 1280x720 YouTube movie thumbnails for BREED (DE & EN).

Pure Pillow + NumPy. Zero missing Unicode glyphs (all icons/triangles drawn as crisp vectors).
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
W, H = 1280, 720


def load_bahn(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype("C:/Windows/Fonts/bahnschrift.ttf", size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def draw_tracked_text_mask(size_wh, text: str, font: ImageFont.FreeTypeFont,
                           x: int, y: int, tracking: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
    mask = Image.new("L", size_wh, 0)
    d = ImageDraw.Draw(mask)
    cx = x
    for ch in text:
        d.text((cx, y), ch, font=font, fill=255)
        adv = d.textlength(ch, font=font)
        cx += adv + tracking
    bbox = mask.getbbox() or (x, y, x + 1, y + 1)
    return mask, bbox


def render_metallic_word(canvas: Image.Image, text: str, font: ImageFont.FreeTypeFont,
                         x: int, y: int, tracking: int = 8,
                         glow_rgb=(110, 255, 70), secondary_glow_rgb=(255, 95, 25)):
    mask, (bx0, by0, bx1, by1) = draw_tracked_text_mask(canvas.size, text, font, x, y, tracking)
    bh = max(1, by1 - by0)

    # 1. Deep black drop shadow for huge legibility at tiny sidebar sizes
    sh = mask.filter(ImageFilter.GaussianBlur(14))
    sh_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh_offset = Image.new("L", canvas.size, 0)
    sh_offset.paste(sh, (5, 8))
    sh_layer.paste((0, 0, 0, 235), mask=sh_offset)
    canvas.alpha_composite(sh_layer)

    # 2. Outer acid-green horror rim glow + subtle warm amber lower aura
    g1 = mask.filter(ImageFilter.GaussianBlur(22))
    g1_arr = np.clip(np.array(g1, dtype=np.float32) * 0.72, 0, 255).astype(np.uint8)
    gl_layer = Image.new("RGBA", canvas.size, (*glow_rgb, 0))
    gl_layer.putalpha(Image.fromarray(g1_arr))
    canvas.alpha_composite(gl_layer)

    g2 = mask.filter(ImageFilter.GaussianBlur(6))
    g2_off = Image.new("L", canvas.size, 0)
    g2_off.paste(g2, (0, 3))
    g2_arr = np.clip(np.array(g2_off, dtype=np.float32) * 0.55, 0, 255).astype(np.uint8)
    gl2_layer = Image.new("RGBA", canvas.size, (*secondary_glow_rgb, 0))
    gl2_layer.putalpha(Image.fromarray(g2_arr))
    canvas.alpha_composite(gl2_layer)

    # 3. Crisp dark outline stroke (dilate mask via MaxFilter)
    outline = mask.filter(ImageFilter.MaxFilter(7))
    ol_layer = Image.new("RGBA", canvas.size, (8, 14, 12, 0))
    ol_layer.putalpha(outline)
    canvas.alpha_composite(ol_layer)

    # 4. Brushed chrome metallic vertical gradient fill (bright cool silver-white -> steel -> warm highlight rim)
    grad = np.zeros((H, W, 4), dtype=np.uint8)
    yy = np.linspace(0.0, 1.0, bh, dtype=np.float32)
    # Top bright icy white -> mid crisp silver -> sharp horizon specular -> dark gunmetal -> subtle acid bottom bounce
    r = np.interp(yy, [0.0, 0.36, 0.50, 0.54, 0.85, 1.0], [250, 235, 255, 168, 128, 178])
    g = np.interp(yy, [0.0, 0.36, 0.50, 0.54, 0.85, 1.0], [255, 245, 255, 184, 146, 224])
    b = np.interp(yy, [0.0, 0.36, 0.50, 0.54, 0.85, 1.0], [252, 242, 250, 180, 142, 168])
    grad[by0:by1, bx0:bx1, 0] = r[:, None].astype(np.uint8)
    grad[by0:by1, bx0:bx1, 1] = g[:, None].astype(np.uint8)
    grad[by0:by1, bx0:bx1, 2] = b[:, None].astype(np.uint8)
    grad[:, :, 3] = np.array(mask, dtype=np.uint8)
    canvas.alpha_composite(Image.fromarray(grad, mode="RGBA"))

    return (bx0, by0, bx1, by1)


def draw_play_triangle_vector(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int):
    """Draw colorful crisp Google Play vector triangle (NO Unicode glyphs!)."""
    x0 = cx - int(size * 0.42)
    x1 = cx + int(size * 0.52)
    y0 = cy - int(size * 0.50)
    y1 = cy + int(size * 0.50)
    xm = cx + int(size * 0.14)
    # 4 classic Google Play colored facets
    draw.polygon([(x0, y0), (xm, cy), (x0, y1)], fill=(0, 212, 255, 255))          # cyan-blue left
    draw.polygon([(x0, y0), (x1 - int(size * 0.24), cy - int(size * 0.18)), (xm, cy)], fill=(52, 218, 92, 255))   # green top
    draw.polygon([(x0, y1), (xm, cy), (x1 - int(size * 0.24), cy + int(size * 0.18))], fill=(242, 68, 56, 255))   # red bottom
    draw.polygon([(xm, cy), (x1 - int(size * 0.24), cy - int(size * 0.18)), (x1, cy), (x1 - int(size * 0.24), cy + int(size * 0.18))], fill=(255, 198, 22, 255))  # yellow tip


def build_thumbnail(lang: str):
    keyart = Image.open(os.path.join(ASSETS_DIR, "thumbnail_keyart.jpg")).convert("RGB")
    # Crop slightly right/down shifted so Queen + Stalker + Fire + Marines shine powerfully
    kw, kh = keyart.size
    target_ar = W / H
    src_ar = kw / kh
    if src_ar > target_ar:
        nw = kh * target_ar
        x0 = (kw - nw) * 0.52
        keyart = keyart.resize((W, H), Image.Resampling.LANCZOS, box=(x0, 0, x0 + nw, kh))
    else:
        nh = kw / target_ar
        y0 = (kh - nh) * 0.5
        keyart = keyart.resize((W, H), Image.Resampling.LANCZOS, box=(0, y0, kw, y0 + nh))

    # Punchy cinematic contrast & teal-amber micro-boost
    keyart = ImageEnhance.Contrast(keyart).enhance(1.16)
    keyart = ImageEnhance.Color(keyart).enhance(1.14)
    keyart = ImageEnhance.Sharpness(keyart).enhance(1.22)

    canvas = keyart.convert("RGBA")

    # Smooth dark vignette + upper-left smoky scrim so text POPS while leaving Queen & Marines clear
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / W
    yn = yy / H
    scrim_tl = np.exp(-((xn / 0.44) ** 2.1 + (yn / 0.46) ** 2.1)) * 0.72
    edge_vig = np.clip(((xn - 0.5) / 0.55) ** 2 + ((yn - 0.5) / 0.58) ** 2 - 0.42, 0.0, 1.0) * 0.48
    scrim_bot = np.clip((yn - 0.80) / 0.20, 0.0, 1.0) * 0.52
    alpha = np.clip((scrim_tl + edge_vig + scrim_bot) * 255.0, 0, 220).astype(np.uint8)
    dark = np.zeros((H, W, 4), dtype=np.uint8)
    dark[:, :, 3] = alpha
    canvas.alpha_composite(Image.fromarray(dark, mode="RGBA"))

    # Thin anamorphic subtle rim accent lines top & bottom (classic movie poster look)
    draw = ImageDraw.Draw(canvas)

    # Top-left punchy crimson/amber trailer tag pill
    tag_text = "OFFIZIELLER TRAILER" if lang == "de" else "OFFICIAL TRAILER"
    f_tag = load_bahn(28, "Bold")
    tw = int(draw.textlength(tag_text, font=f_tag))
    px, py = 46, 36
    pw, ph = tw + 46, 44
    # Subtle glow behind tag
    tag_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(tag_glow)
    dg.rounded_rectangle([px - 4, py - 4, px + pw + 4, py + ph + 4], radius=6, fill=(230, 42, 24, 145))
    canvas.alpha_composite(tag_glow.filter(ImageFilter.GaussianBlur(10)))

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([px, py, px + pw, py + ph], radius=5, fill=(195, 28, 22, 242), outline=(255, 165, 95, 220), width=2)
    # Crisp vector tiny play triangle left of label (NOT Unicode)
    tri_x, tri_y = px + 18, py + ph // 2
    draw.polygon([(tri_x - 4, tri_y - 7), (tri_x + 8, tri_y), (tri_x - 4, tri_y + 7)], fill=(255, 248, 235, 255))
    draw.text((px + 33, py + 7), tag_text, font=f_tag, fill=(255, 250, 242, 255))

    # Giant stacked metallic BREED title in upper-left
    f_title = load_bahn(150, "Bold Condensed")
    bx0, by0, bx1, by1 = render_metallic_word(
        canvas, "BREED", f_title, x=44, y=72, tracking=12,
        glow_rgb=(98, 255, 68), secondary_glow_rgb=(255, 110, 30),
    )

    # Glowing horizontal acid-green anamorphic flare underline beneath BREED
    line_y = by1 + 14
    line_w = (bx1 - bx0) + 28
    flare = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    df = ImageDraw.Draw(flare)
    df.rectangle([bx0, line_y - 3, bx0 + line_w, line_y + 4], fill=(110, 255, 78, 220))
    canvas.alpha_composite(flare.filter(ImageFilter.GaussianBlur(7)))
    draw = ImageDraw.Draw(canvas)
    # Gradient fade underline
    for i in range(line_w):
        u = i / max(1, line_w - 1)
        a = int(255 * (1.0 - u ** 1.8))
        draw.line([(bx0 + i, line_y), (bx0 + i, line_y + 2)], fill=(195, 255, 175, a))

    # Subtitle beneath flare line
    sub_text = "ALIEN VS. MARINES  ·  ANDROID"
    f_sub = load_bahn(26, "Bold SemiCondensed")
    # Dark pill subtle shadow for razor clarity
    draw.text((bx0 + 2, line_y + 13), sub_text, font=f_sub, fill=(0, 0, 0, 235))
    draw.text((bx0, line_y + 11), sub_text, font=f_sub, fill=(225, 248, 222, 250))

    # Bottom-left sleek Google Play vector badge + real rounded BREED icon
    icon_src = Image.open(os.path.join(ASSETS_DIR, "icon.png")).convert("RGBA").resize((66, 66), Image.Resampling.LANCZOS)
    imask = Image.new("L", (66, 66), 0)
    ImageDraw.Draw(imask).rounded_rectangle([0, 0, 65, 65], radius=14, fill=255)
    icon_round = Image.new("RGBA", (66, 66), (0, 0, 0, 0))
    icon_round.paste(icon_src, (0, 0), imask)

    badge_x, badge_y = 46, H - 96
    badge_h = 66
    gp_top = "KOSTENLOS BEI" if lang == "de" else "FREE ON"
    gp_main = "Google Play"
    f_gtop = load_bahn(15, "SemiBold")
    f_gmain = load_bahn(26, "Bold")
    gw = int(max(draw.textlength(gp_top, font=f_gtop), draw.textlength(gp_main, font=f_gmain))) + 76

    # Icon frame
    draw.rounded_rectangle([badge_x - 2, badge_y - 2, badge_x + 68, badge_y + 68], radius=16, fill=(10, 16, 14, 240), outline=(120, 255, 86, 200), width=2)
    canvas.alpha_composite(icon_round, (badge_x, badge_y))

    # Google Play pill right beside icon
    gx = badge_x + 80
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([gx, badge_y + 5, gx + gw, badge_y + badge_h - 5], radius=10, fill=(10, 14, 18, 232), outline=(210, 228, 222, 180), width=2)
    draw_play_triangle_vector(draw, gx + 29, badge_y + badge_h // 2, 30)
    draw.text((gx + 54, badge_y + 13), gp_top, font=f_gtop, fill=(195, 220, 208, 245))
    draw.text((gx + 54, badge_y + 28), gp_main, font=f_gmain, fill=(255, 255, 255, 255))

    # Thin crisp outer cinematic border
    draw.rectangle([0, 0, W - 1, H - 1], outline=(90, 130, 110, 90), width=2)

    out_path = os.path.join(BASE_DIR, f"youtube_thumbnail_{lang.upper()}.png")
    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    print(f"Saved {out_path} ({W}x{H})")


if __name__ == "__main__":
    build_thumbnail("de")
    build_thumbnail("en")
