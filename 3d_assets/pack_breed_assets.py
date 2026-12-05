"""
Packs raw Blender 4.4 RGBA PNG renders into compact RGBA WebP sprite strips,
framed looking-at-camera 3D alien portraits, seamless 3D biomech tiles,
starship backdrops, and visual QA contact sheets for BREED Android.
"""
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

WORKSPACE = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\3d_assets")
RAW_DIR = WORKSPACE / "renders_raw"
REFS_DIR = WORKSPACE / "refs"
ANDROID_ASSETS = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\app\src\main\assets\breed3d")
SPRITES_OUT = ANDROID_ASSETS / "sprites"
PORTRAITS_OUT = ANDROID_ASSETS / "portraits"
TILES_OUT = ANDROID_ASSETS / "tiles"

UNIT_SPECS = [
    ("alien_stalker",   "stalker",   (156, 92, 255),  True),
    ("alien_spitter",   "spitter",   (102, 255, 102), True),
    ("alien_brute",     "brute",     (255, 122, 61),  True),
    ("alien_weaver",    "weaver",    (51, 230, 209),  True),
    ("alien_psion",     "psion",     (255, 77, 158),  True),
    ("alien_reaper",    "reaper",    (255, 51, 94),   True),
    ("alien_bomber",    "bomber",    (221, 255, 51),  True),
    ("human_marine",    "marine",    (64, 210, 255),  False),
    ("human_pyro",      "pyro",      (255, 145, 45),  False),
    ("human_commander", "commander", (255, 86, 168),  False),
    ("human_tank",      "tank",      (115, 245, 115), False),
    ("human_turret",    "turret",    (64, 230, 215),  False),
]

STATE_FRAMES = {"idle": 4, "walk": 6, "attack": 6, "death": 6}
FRAME_SZ = 160  # crisp & lightweight inside Android APK


def add_contact_shadow(img: Image.Image, accent_rgb, is_death=False, death_t=0.0) -> Image.Image:
    w, h = img.size
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # Soft dark elliptical ground contact shadow
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    s_alpha = int(145 * (1.0 - 0.5 * death_t)) if is_death else 155
    sd.ellipse([int(w * 0.22), int(h * 0.76), int(w * 0.78), int(h * 0.93)], fill=(0, 0, 0, s_alpha))
    if not is_death:
        r, g, b = accent_rgb
        sd.ellipse([int(w * 0.26), int(h * 0.79), int(w * 0.74), int(h * 0.91)], fill=(r, g, b, 34))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    out.alpha_composite(shadow)

    # Slight contrast + sharpness boost for tiny mobile screen readability
    fg = img.copy()
    if is_death:
        # Subtle splatter/dissolve fade on the final frames
        arr = np.array(fg, dtype=np.float32)
        if death_t > 0.35:
            tint = (death_t - 0.35) / 0.65
            r, g, b = accent_rgb
            arr[..., 0] = arr[..., 0] * (1.0 - 0.28 * tint) + r * 0.22 * tint
            arr[..., 1] = arr[..., 1] * (1.0 - 0.28 * tint) + g * 0.22 * tint
            arr[..., 2] = arr[..., 2] * (1.0 - 0.28 * tint) + b * 0.22 * tint
        if death_t > 0.65:
            fade = max(0.28, 1.0 - ((death_t - 0.65) / 0.35) * 0.72)
            arr[..., 3] *= fade
        fg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    out.alpha_composite(fg)
    return out


def normalize_silhouette(img: Image.Image, target_sz: int, state: str, ref_scale=None):
    """Auto-frame non-transparent 3D miniature consistently onto ground plane (y = 87%)
    so rigged walk/attack/death clips match idle 1:1 in miniature size with zero floating!"""
    arr = np.array(img)
    alpha = arr[..., 3]
    ys, xs = np.where(alpha > 18)
    if len(xs) == 0 or len(ys) == 0:
        return img.resize((target_sz, target_sz), Image.Resampling.LANCZOS), 1.0
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    crop = img.crop((x0, y0, x1, y1))
    cw, ch = crop.size

    if state == "death":
        # Fallen body spans wider horizontally: cap max dimension cleanly so it feels same mass
        max_w = int(target_sz * 0.84)
        max_h = int(target_sz * 0.72)
        s = min(max_w / max(cw, 1), max_h / max(ch, 1))
        if ref_scale is not None:
            s = min(s, ref_scale * 1.18)
    else:
        max_h = int(target_sz * 0.82)
        max_w = int(target_sz * 0.84)
        s = min(max_w / max(cw, 1), max_h / max(ch, 1))

    nw = max(4, int(round(cw * s)))
    nh = max(4, int(round(ch * s)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_sz, target_sz), (0, 0, 0, 0))
    px = (target_sz - nw) // 2
    ground_y = int(target_sz * (0.87 if state != "death" else 0.86))
    py = max(2, ground_y - nh)
    canvas.paste(resized, (px, py))
    return canvas, s


def pack_sprites():
    SPRITES_OUT.mkdir(parents=True, exist_ok=True)
    qa_rows = []
    for full_name, key, accent, is_alien in UNIT_SPECS:
        udir = RAW_DIR / full_name
        if not udir.exists():
            print(f"[MISS UNIT] {full_name}")
            continue
        sample_imgs = []
        idle_scale = None
        for state, nf in STATE_FRAMES.items():
            # Compute ONE shared bounding-box scale across the state's frames for rock-steady animation!
            raw_imgs = []
            for fi in range(nf):
                fp = udir / f"{state}_{fi:02d}.png"
                if not fp.exists():
                    continue
                im = Image.open(fp).convert("RGBA")
                rgb = im.convert("RGB")
                if is_alien:
                    rgb = ImageEnhance.Contrast(rgb).enhance(1.16)
                    rgb = ImageEnhance.Brightness(rgb).enhance(0.94)
                    rgb = ImageEnhance.Color(rgb).enhance(1.22)
                else:
                    # Gritty dark colonial marine gunmetal (not overly bright!)
                    rgb = ImageEnhance.Contrast(rgb).enhance(1.18)
                    rgb = ImageEnhance.Brightness(rgb).enhance(0.86)
                    rgb = ImageEnhance.Color(rgb).enhance(1.14)
                r_ch, g_ch, b_ch = rgb.split()
                a_ch = im.split()[3]
                raw_imgs.append(Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch)))
            if not raw_imgs:
                continue

            # Measure max crop width/height inside this state so characters don't shrink/grow per frame
            boxes = []
            for im in raw_imgs:
                a = np.array(im)[..., 3]
                ys, xs = np.where(a > 18)
                if len(xs) > 0:
                    boxes.append((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
                else:
                    boxes.append((0, 0, im.width, im.height))
            max_cw = max(b[2] - b[0] for b in boxes)
            max_ch = max(b[3] - b[1] for b in boxes)
            if state == "death":
                st_scale = min((FRAME_SZ * 0.84) / max(max_cw, 1), (FRAME_SZ * 0.78) / max(max_ch, 1))
            else:
                st_scale = min((FRAME_SZ * 0.84) / max(max_cw, 1), (FRAME_SZ * 0.82) / max(max_ch, 1))
                if state == "idle":
                    idle_scale = st_scale

            frames = []
            for fi, (im, (x0, y0, x1, y1)) in enumerate(zip(raw_imgs, boxes)):
                crop = im.crop((x0, y0, x1, y1))
                nw = max(4, int(round(crop.width * st_scale)))
                nh = max(4, int(round(crop.height * st_scale)))
                resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
                framed = Image.new("RGBA", (FRAME_SZ, FRAME_SZ), (0, 0, 0, 0))
                px = (FRAME_SZ - nw) // 2
                py = max(2, int(FRAME_SZ * 0.88) - nh)
                framed.paste(resized, (px, py))
                framed = add_contact_shadow(
                    framed, accent,
                    is_death=(state == "death"),
                    death_t=fi / float(max(len(raw_imgs) - 1, 1)),
                )
                frames.append(framed)
            strip = Image.new("RGBA", (FRAME_SZ * len(frames), FRAME_SZ), (0, 0, 0, 0))
            for idx, fr in enumerate(frames):
                strip.paste(fr, (idx * FRAME_SZ, 0))
            out_webp = SPRITES_OUT / f"{key}_{state}.webp"
            strip.save(out_webp, "WEBP", quality=88, method=5)
            rep = frames[0] if state == "idle" else frames[min(len(frames) - 1, 2 if state in ("walk", "attack") else 4)]
            sample_imgs.append((state, rep))
        if sample_imgs:
            qa_rows.append((full_name, accent, sample_imgs))
    return qa_rows


def build_portraits():
    PORTRAITS_OUT.mkdir(parents=True, exist_ok=True)
    qa_portraits = []
    SZ = 256
    yy, xx = np.mgrid[0:SZ, 0:SZ].astype(np.float32)
    nx = (xx - SZ * 0.5) / (SZ * 0.5)
    ny = (yy - SZ * 0.44) / (SZ * 0.5)
    rad = np.sqrt(nx * nx + ny * ny)

    for full_name, key, accent, is_alien in UNIT_SPECS:
        if not is_alien:
            continue
        raw_p = RAW_DIR / f"portrait_{full_name}.png"
        if not raw_p.exists():
            print(f"[MISS PORTRAIT] {full_name}")
            continue
        r, g, b = accent
        # Moody dark radial glow backdrop echoing the alien class color
        bg = np.zeros((SZ, SZ, 4), dtype=np.float32)
        glow = np.clip(1.0 - rad * 0.88, 0.0, 1.0) ** 2.1
        inner = np.clip(1.0 - rad * 1.45, 0.0, 1.0) ** 2.4
        bg[..., 0] = 8.0 + r * (0.28 * glow + 0.24 * inner)
        bg[..., 1] = 12.0 + g * (0.28 * glow + 0.24 * inner)
        bg[..., 2] = 18.0 + b * (0.28 * glow + 0.24 * inner)
        bg[..., 3] = 255.0
        # Subtle sci-fi CRT micro-scanlines behind the alien
        bg[::4, :, :3] *= 0.90
        canvas = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGBA")

        fg = Image.open(raw_p).convert("RGBA").resize((SZ, SZ), Image.Resampling.LANCZOS)
        # Keep dark obsidian horror contrast rich & saturated (never blown out!)
        rgb = fg.convert("RGB")
        rgb = ImageEnhance.Contrast(rgb).enhance(1.18)
        rgb = ImageEnhance.Brightness(rgb).enhance(0.96)
        rgb = ImageEnhance.Color(rgb).enhance(1.28)
        rgb = ImageEnhance.Sharpness(rgb).enhance(1.22)
        a = fg.split()[3]
        fg = Image.merge("RGBA", (*rgb.split(), a))

        # Soft class-colored rim halo behind the alien's head silhouette
        halo = Image.new("RGBA", (SZ, SZ), (r, g, b, 0))
        halo.putalpha(a.point(lambda v: int(v * 0.45)))
        halo = halo.filter(ImageFilter.GaussianBlur(radius=10))
        canvas.alpha_composite(halo)
        canvas.alpha_composite(fg)

        # Bottom subtle dark fade so capsule counter / label reads cleanly
        grad = np.zeros((SZ, SZ, 4), dtype=np.uint8)
        for y in range(int(SZ * 0.68), SZ):
            t = (y - SZ * 0.68) / (SZ * 0.32)
            grad[y, :, 0] = 6
            grad[y, :, 1] = 9
            grad[y, :, 2] = 14
            grad[y, :, 3] = int(min(1.0, t) * 155)
        canvas.alpha_composite(Image.fromarray(grad, "RGBA"))

        out_webp = PORTRAITS_OUT / f"portrait_{key}.webp"
        canvas.save(out_webp, "WEBP", quality=90, method=5)
        qa_portraits.append((key.upper(), accent, canvas))
    return qa_portraits


def build_tiles_and_backdrops():
    TILES_OUT.mkdir(parents=True, exist_ok=True)
    qa_tiles = []
    SZ = 192

    # 1. Floor (seamless dark metal grating tile)
    fp_floor = RAW_DIR / "tile_floor.png"
    floor_base = None
    if fp_floor.exists():
        im = Image.open(fp_floor).convert("RGBA")
        # Crop slightly inside border so edges fill 100% with rich 3D grating
        w, h = im.size
        im_bg = Image.new("RGBA", (w, h), (13, 18, 25, 255))
        im_bg.alpha_composite(im)
        floor_rgb = im_bg.convert("RGB")
        # Slightly darken floor so bright 3D aliens & soldiers POP against it!
        floor_rgb = ImageEnhance.Brightness(floor_rgb).enhance(0.58)
        floor_rgb = ImageEnhance.Contrast(floor_rgb).enhance(1.18)
        floor_base = floor_rgb.resize((SZ, SZ), Image.Resampling.LANCZOS)
        # Subtle recessed tile seam line
        d = ImageDraw.Draw(floor_base)
        d.rectangle([0, 0, SZ - 1, SZ - 1], outline=(28, 42, 54), width=2)
        floor_base.save(TILES_OUT / "tile_floor.webp", "WEBP", quality=88, method=5)
        qa_tiles.append(("FLOOR", floor_base.convert("RGBA")))

        # 2. Organic glowing Alien Creep floor derived right over our 3D floor tile!
        arr = np.array(floor_base, dtype=np.float32)
        yy, xx = np.mgrid[0:SZ, 0:SZ].astype(np.float32)
        u = xx / SZ * math.pi * 2.0
        v = yy / SZ * math.pi * 2.0
        veins = (
            np.sin(u * 2.0 + np.cos(v * 2.0) * 1.4) * 0.5
            + np.cos(v * 3.0 - np.sin(u * 2.0) * 1.2) * 0.5
        )
        rib = np.clip((veins + 0.15) * 0.9, 0.0, 1.0) ** 1.6
        bio_r = 26.0 + rib * 44.0
        bio_g = 18.0 + rib * 74.0
        bio_b = 42.0 + rib * 56.0
        arr[..., 0] = arr[..., 0] * 0.56 + bio_r * 0.62
        arr[..., 1] = arr[..., 1] * 0.56 + bio_g * 0.62
        arr[..., 2] = arr[..., 2] * 0.56 + bio_b * 0.62
        creep = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        cd = ImageDraw.Draw(creep)
        cd.rectangle([0, 0, SZ - 1, SZ - 1], outline=(52, 92, 74), width=2)
        creep.save(TILES_OUT / "tile_creep.webp", "WEBP", quality=88, method=5)
        qa_tiles.append(("CREEP", creep.convert("RGBA")))

    # 3. Wall (high-relief 3D biomechanical Giger block)
    fp_wall = RAW_DIR / "tile_wall.png"
    if fp_wall.exists():
        im = Image.open(fp_wall).convert("RGBA")
        # Composite over deep obsidian steel base so zero transparent gaps between adjacent walls
        w, h = im.size
        base = Image.new("RGBA", (w, h), (9, 13, 18, 255))
        # Zoom slightly so the chunky 3D wall fills tile cleanly
        zoomed = im.resize((int(w * 1.18), int(h * 1.18)), Image.Resampling.LANCZOS)
        off = (w - zoomed.width) // 2
        base.alpha_composite(zoomed, (off, off))
        wall = base.convert("RGB")
        wall = ImageEnhance.Contrast(wall).enhance(1.16)
        wall = ImageEnhance.Brightness(wall).enhance(0.92)
        wall = wall.resize((SZ, SZ), Image.Resampling.LANCZOS)
        wd = ImageDraw.Draw(wall)
        wd.rectangle([0, 0, SZ - 1, SZ - 1], outline=(38, 60, 72), width=2)
        wall.save(TILES_OUT / "tile_wall.webp", "WEBP", quality=88, method=5)
        qa_tiles.append(("WALL", wall.convert("RGBA")))

    # 4. Transparent overlay props (barrel & barrier)
    for kind, label, accent in [
        ("barrel",  "BARREL",  (102, 255, 65)),
        ("barrier", "BARRIER", (255, 150, 45)),
    ]:
        fp = RAW_DIR / f"tile_{kind}.png"
        if fp.exists():
            im = Image.open(fp).convert("RGBA").resize((SZ, SZ), Image.Resampling.LANCZOS)
            rgb = ImageEnhance.Contrast(im.convert("RGB")).enhance(1.15)
            rgb = ImageEnhance.Color(rgb).enhance(1.18)
            im = Image.merge("RGBA", (*rgb.split(), im.split()[3]))
            im = add_contact_shadow(im, accent)
            im.save(TILES_OUT / f"tile_{kind}.webp", "WEBP", quality=88, method=5)
            qa_tiles.append((label, im))

    # 5. Dark biomechanical Alien starship backdrops (Acheron IV & Kryon VII)
    bg_src = REFS_DIR / "starship_backdrop.jpg"
    if bg_src.exists():
        raw_bg = Image.open(bg_src).convert("RGB").resize((720, 1280), Image.Resampling.LANCZOS)
        # Nostromo-IX (Acheron IV): deep dark teal/violet mood, dimmed so board pops!
        nostromo = ImageEnhance.Brightness(raw_bg).enhance(0.62)
        nostromo = ImageEnhance.Contrast(nostromo).enhance(1.12)
        nostromo.save(TILES_OUT / "bg_nostromo.webp", "WEBP", quality=84, method=5)

        # Kryon-Bastion (Kryon VII): subtle icy-steel-blue + faint crimson hull tint
        arr = np.array(nostromo, dtype=np.float32)
        arr[..., 0] = np.clip(arr[..., 0] * 1.10, 0, 255)
        arr[..., 1] = np.clip(arr[..., 1] * 0.90, 0, 255)
        arr[..., 2] = np.clip(arr[..., 2] * 1.18, 0, 255)
        kryon = Image.fromarray(arr.astype(np.uint8), "RGB")
        kryon.save(TILES_OUT / "bg_kryon.webp", "WEBP", quality=84, method=5)

    return qa_tiles


def save_contact_sheets(qa_rows, qa_portraits, qa_tiles):
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 18)
    except Exception:
        font = ImageFont.load_default()

    # 1. Portraits sheet (7 alien portraits + 5 tiles)
    if qa_portraits:
        cols = max(len(qa_portraits), len(qa_tiles), 1)
        pw = 200
        sheet = Image.new("RGB", (cols * pw + 24, pw * 2 + 96), (10, 14, 20))
        d = ImageDraw.Draw(sheet)
        d.text((16, 10), "BREED 3D ALIEN PORTRAITS (Front-Facing Meshy 4K PBR -> Blender 4.4)", fill=(160, 235, 200), font=font)
        for i, (lbl, accent, im) in enumerate(qa_portraits):
            x = 12 + i * pw
            y = 40
            thumb = im.resize((pw - 12, pw - 12), Image.Resampling.LANCZOS).convert("RGB")
            sheet.paste(thumb, (x, y))
            d.rectangle([x, y, x + pw - 13, y + pw - 13], outline=accent, width=3)
            d.text((x + 8, y + pw - 36), lbl, fill=(255, 255, 255), font=font)
        d.text((16, pw + 48), "BREED 3D BIOMECHANICAL TILES & PROPS", fill=(160, 210, 240), font=font)
        for i, (lbl, im) in enumerate(qa_tiles):
            x = 12 + i * pw
            y = pw + 76
            tile_bg = Image.new("RGBA", (pw - 12, pw - 12), (16, 22, 30, 255))
            tile_bg.alpha_composite(im.resize((pw - 12, pw - 12), Image.Resampling.LANCZOS))
            sheet.paste(tile_bg.convert("RGB"), (x, y))
            d.rectangle([x, y, x + pw - 13, y + pw - 13], outline=(70, 110, 130), width=2)
            d.text((x + 8, y + 6), lbl, fill=(230, 245, 255), font=font)
        sheet.save(WORKSPACE / "preview_portraits_and_tiles.png")

    # 2. Units sheet (12 units x 4 states: idle, walk, attack, death)
    if qa_rows:
        cw = 136
        label_w = 175
        sheet = Image.new("RGB", (label_w + 4 * cw + 16, len(qa_rows) * cw + 44), (10, 14, 20))
        d = ImageDraw.Draw(sheet)
        for ci, st in enumerate(("IDLE", "WALK", "ATTACK", "DEATH")):
            d.text((label_w + ci * cw + 36, 12), st, fill=(180, 220, 245), font=font)
        for ri, (name, accent, samples) in enumerate(qa_rows):
            y = 40 + ri * cw
            d.text((12, y + cw // 2 - 10), name, fill=accent, font=font)
            for ci, (st, fr) in enumerate(samples):
                x = label_w + ci * cw
                bg = Image.new("RGBA", (cw - 6, cw - 6), (17, 24, 33, 255))
                bg.alpha_composite(fr.resize((cw - 6, cw - 6), Image.Resampling.LANCZOS))
                sheet.paste(bg.convert("RGB"), (x, y))
                d.rectangle([x, y, x + cw - 7, y + cw - 7], outline=(38, 54, 68), width=1)
        sheet.save(WORKSPACE / "preview_units_sheet.png")


def main():
    qa_rows = pack_sprites()
    qa_portraits = build_portraits()
    qa_tiles = build_tiles_and_backdrops()
    save_contact_sheets(qa_rows, qa_portraits, qa_tiles)

    total_bytes = sum(p.stat().st_size for p in ANDROID_ASSETS.rglob("*.webp"))
    count = len(list(ANDROID_ASSETS.rglob("*.webp")))
    print(f"PACKED {count} WebP assets -> {total_bytes / (1024*1024):.2f} MB in {ANDROID_ASSETS}")


if __name__ == "__main__":
    main()
