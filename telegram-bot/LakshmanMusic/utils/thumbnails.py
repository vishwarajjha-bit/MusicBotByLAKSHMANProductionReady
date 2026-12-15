#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.
"""
Apple Liquid Glass Now-Playing Thumbnail Renderer for LakshmanMusic.
Pure Pillow + Python stdlib (zero extra dependencies):
- Dynamic song-themed ambient light field & luminous color ribbons extracted from real cover art.
- Real curved-glass optical rim refraction (Snell-style normal displacement + chromatic RGB dispersion).
- Specular Fresnel highlights, meniscus sheen, caustic corner glow, and 2x supersampled glass controls.
"""

import asyncio
import colorsys
import math
import os
import re
from io import BytesIO
from typing import List, Tuple

import aiohttp
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from py_yt import VideosSearch


from LakshmanMusic.utils.multilingual_text import (
    draw_multilingual_text,
    ensure_fonts_for_text_async,
    ensure_fonts_for_text_sync,
    normalize_stylized_latin,
    truncate_multilingual_text,
    wrap_multilingual_lines,
)

# ================= FONTS =================
_BOLD_LATIN_PATHS = [
    "LakshmanMusic/assets/font.ttf",
    "LakshmanMusic/assets/font2.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
_REG_LATIN_PATHS = [
    "LakshmanMusic/assets/cfont.ttf",
    "LakshmanMusic/assets/font3.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _load_font(paths: List[str], size: int):
    for p in paths:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def load_fonts():
    return {
        "title_lg": _load_font(_BOLD_LATIN_PATHS, 44),
        "title_md": _load_font(_BOLD_LATIN_PATHS, 38),
        "subtitle": _load_font(_REG_LATIN_PATHS, 25),
        "badge": _load_font(_BOLD_LATIN_PATHS, 16),
        "time": _load_font(_REG_LATIN_PATHS, 20),
        "brand": _load_font(_BOLD_LATIN_PATHS, 18),
    }


FONTS = load_fonts()


# ================= TEXT HELPERS =================
def clean_text(text: str | None, limit: int = 60) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def _text_width(draw: ImageDraw.ImageDraw, text: str, font) -> float:
    try:
        return float(draw.textlength(text, font=font))
    except Exception:
        try:
            bbox = font.getbbox(text)
            return float(bbox[2] - bbox[0])
        except Exception:
            return float(len(text) * 14)


def wrap_title_lines(
    draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int = 2
) -> List[str]:
    words = text.split()
    if not words:
        return ["Unknown Track"]
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if _text_width(draw, candidate, font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
                current = word
            else:
                # Single word wider than max_width — truncate gracefully
                cut = word
                while len(cut) > 2 and _text_width(draw, cut + "…", font) > max_width:
                    cut = cut[:-1]
                lines.append(cut + "…")
                current = ""
            if len(lines) >= max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
    elif current and len(lines) == max_lines:
        last = lines[-1]
        while len(last) > 2 and _text_width(draw, last + "…", font) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip(" ,.-") + "…"
    # Clamp final line width safely
    for idx, line in enumerate(lines):
        if _text_width(draw, line, font) > max_width:
            cut = line
            while len(cut) > 2 and _text_width(draw, cut + "…", font) > max_width:
                cut = cut[:-1]
            lines[idx] = cut.rstrip(" ,.-") + "…"
    return lines[:max_lines]


# ================= FETCH =================
async def fetch_image(url: str | None):
    if not url:
        return None
    try:
        from LakshmanMusic.platforms.race_downloader import _get_shared_http_client

        client = _get_shared_http_client()
        resp = await client.get(url, timeout=4.5)
        if resp.status_code == 200 and resp.content:
            return Image.open(BytesIO(resp.content)).convert("RGBA")
    except Exception:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=4.5)) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        return Image.open(BytesIO(data)).convert("RGBA")
        except Exception:
            pass
    return None


# ================= LETTERBOX TRIM & THEME PALETTE =================
def trim_black_bars(img: Image.Image, threshold: int = 15) -> Image.Image:
    """Trim black letterbox/pillarbox borders often present in YouTube thumbnails."""
    try:
        rgb = img.convert("RGB")
        w, h = rgb.size

        top = 0
        for y in range(h):
            row = [rgb.getpixel((x, y)) for x in range(0, w, max(1, w // 30))]
            if sum(sum(p) for p in row) / (len(row) * 3) > threshold:
                top = y
                break

        bottom = h
        for y in range(h - 1, -1, -1):
            row = [rgb.getpixel((x, y)) for x in range(0, w, max(1, w // 30))]
            if sum(sum(p) for p in row) / (len(row) * 3) > threshold:
                bottom = y + 1
                break

        left = 0
        for x in range(w):
            col = [rgb.getpixel((x, y)) for y in range(0, h, max(1, h // 30))]
            if sum(sum(p) for p in col) / (len(col) * 3) > threshold:
                left = x
                break

        right = w
        for x in range(w - 1, -1, -1):
            col = [rgb.getpixel((x, y)) for y in range(0, h, max(1, h // 30))]
            if sum(sum(p) for p in col) / (len(col) * 3) > threshold:
                right = x + 1
                break

        if (
            (top > 0 or bottom < h or left > 0 or right < w)
            and (right - left > w * 0.5)
            and (bottom - top > h * 0.5)
        ):
            return img.crop((left, top, right, bottom))
    except Exception:
        pass
    return img


def _boost_hsv(
    rgb: Tuple[int, int, int],
    min_sat: float = 0.62,
    max_sat: float = 0.92,
    min_val: float = 0.68,
    max_val: float = 0.96,
) -> Tuple[int, int, int]:
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    s = max(min_sat, min(max_sat, s * 1.25 + 0.15))
    v = max(min_val, min(max_val, v * 1.1 + 0.12))
    nr, ng, nb = colorsys.hsv_to_rgb(h, s, v)
    return (int(nr * 255), int(ng * 255), int(nb * 255))


def extract_theme_palette(
    img: Image.Image,
) -> Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]:
    """
    Extract (primary_accent, secondary_accent, deep_shadow_tint) directly from the song cover
    so the ambient world, light beams, and refracted liquid glass match the song's exact theme.
    """
    sample = img.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
    bins = {}
    pixels = sample.load()
    for y in range(48):
        for x in range(48):
            r, g, b = pixels[x, y]
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if v < 0.14:
                continue
            h_bin = int(h * 18) % 18
            weight = (0.35 + s * 1.8) * (0.45 + v * 0.9)
            entry = bins.get(h_bin)
            if entry is None:
                bins[h_bin] = [weight, r * weight, g * weight, b * weight]
            else:
                entry[0] += weight
                entry[1] += r * weight
                entry[2] += g * weight
                entry[3] += b * weight

    if not bins:
        return (110, 180, 255), (215, 130, 255), (12, 16, 28)

    ranked = sorted(bins.items(), key=lambda kv: kv[1][0], reverse=True)
    w0, r0, g0, b0 = ranked[0][1]
    raw_primary = (int(r0 / w0), int(g0 / w0), int(b0 / w0))
    primary = _boost_hsv(raw_primary, min_sat=0.65, max_sat=0.92, min_val=0.72, max_val=0.96)

    # Pick a distinct secondary hue bin at least 2 buckets away if available
    primary_bin = ranked[0][0]
    raw_secondary = None
    for h_bin, vals in ranked[1:]:
        dist = min((h_bin - primary_bin) % 18, (primary_bin - h_bin) % 18)
        if dist >= 2:
            ws, rs, gs, bs = vals
            raw_secondary = (int(rs / ws), int(gs / ws), int(bs / ws))
            break

    if raw_secondary is None:
        h, s, v = colorsys.rgb_to_hsv(primary[0] / 255.0, primary[1] / 255.0, primary[2] / 255.0)
        h2 = (h + 0.11) % 1.0
        nr, ng, nb = colorsys.hsv_to_rgb(h2, min(0.88, s), min(0.95, v))
        secondary = (int(nr * 255), int(ng * 255), int(nb * 255))
    else:
        secondary = _boost_hsv(raw_secondary, min_sat=0.58, max_sat=0.9, min_val=0.68, max_val=0.94)

    ph, ps, _ = colorsys.rgb_to_hsv(primary[0] / 255.0, primary[1] / 255.0, primary[2] / 255.0)
    dr, dg, db_c = colorsys.hsv_to_rgb(ph, min(0.55, ps * 0.7), 0.13)
    deep_tint = (int(dr * 255), int(dg * 255), int(db_c * 255))
    return primary, secondary, deep_tint


# ================= OPTICAL LIQUID GLASS PRIMITIVES =================
def _rounded_mask(size: Tuple[int, int], radius: int, supersample: int = 2) -> Image.Image:
    w, h = size
    sw, sh, sr = w * supersample, h * supersample, radius * supersample
    m = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=sr, fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def _rounded_rect_sdf_normal(
    px: float, py: float, hx: float, hy: float, r: float
) -> Tuple[float, float, float]:
    """Signed distance (negative inside) and outward unit normal for a rounded rectangle."""
    qx = abs(px) - hx
    qy = abs(py) - hy
    if qx > 0.0 and qy > 0.0:
        d = math.hypot(qx, qy)
        inv = 1.0 / d if d > 1e-6 else 0.0
        nx = math.copysign(qx * inv, px)
        ny = math.copysign(qy * inv, py)
        return d - r, nx, ny
    if qx >= qy:
        return qx - r, math.copysign(1.0, px), 0.0
    return qy - r, 0.0, math.copysign(1.0, py)


def _build_ambient_theme_background(
    cover_clean: Image.Image,
    size: Tuple[int, int],
    primary: Tuple[int, int, int],
    secondary: Tuple[int, int, int],
    deep_tint: Tuple[int, int, int],
) -> Image.Image:
    """
    Build a rich theme-matched ambient world behind the liquid glass:
    - Blurred saturated song cover base
    - Luminous color-matched light ribbons & bokeh orbs positioned so light physically
      crosses and bends through the curved edges of the liquid glass card.
    """
    w, h = size
    bg = ImageOps.fit(cover_clean.convert("RGB"), (w, h), Image.Resampling.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(38))
    bg = ImageEnhance.Color(bg).enhance(1.48)
    bg = ImageEnhance.Brightness(bg).enhance(0.56)
    bg = bg.convert("RGBA")

    # Deep themed wash for smooth contrast harmony
    wash = Image.new("RGBA", (w, h), (*deep_tint, 95))
    bg = Image.alpha_composite(bg, wash)

    # Luminous theme light ribbons & ambient orbs that feed the liquid glass refraction
    lights = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lights, "RGBA")

    # Bright primary light arc sweeping behind top-left glass curve (creates intense bent rim glow!)
    ld.ellipse((-120, -140, 560, 420), fill=(*primary, 175))
    ld.ellipse((90, 40, 430, 310), fill=(255, 250, 245, 95))

    # Vivid secondary light ribbon behind bottom-right glass edge
    ld.ellipse((740, 310, 1420, 860), fill=(*secondary, 175))
    ld.ellipse((900, 430, 1240, 680), fill=(255, 245, 255, 78))

    # Diagonal liquid light caustic band running behind the glass card
    ld.polygon(
        [(220, 720), (540, 720), (1080, 0), (820, 0)],
        fill=(*primary, 62),
    )
    ld.polygon(
        [(60, 520), (260, 720), (760, 0), (610, 0)],
        fill=(*secondary, 46),
    )

    # Floating luminous theme bokeh orbs around the glass edges
    ld.ellipse((1040, 30, 1260, 250), fill=(*primary, 110))
    ld.ellipse((20, 470, 260, 710), fill=(*secondary, 115))

    lights = lights.filter(ImageFilter.GaussianBlur(68))
    bg = Image.alpha_composite(bg, lights)

    # Crisper high-contrast caustic light streaks crossing the curved glass boundary
    # so the optical Snell rim bending & prismatic dispersion are vividly visible
    streaks = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(streaks, "RGBA")
    sd.polygon(
        [(130, 0), (245, 0), (520, 720), (410, 720)],
        fill=(*primary, 88),
    )
    sd.polygon(
        [(850, 0), (960, 0), (1210, 720), (1100, 720)],
        fill=(*secondary, 84),
    )
    sd.ellipse((60, 60, 290, 290), fill=(255, 250, 248, 72))
    sd.ellipse((980, 440, 1220, 670), fill=(*secondary, 95))
    streaks = streaks.filter(ImageFilter.GaussianBlur(30))
    bg = Image.alpha_composite(bg, streaks)

    # Subtle cinematic outer edge vignette
    vig_s = Image.new("L", (w // 4, h // 4), 0)
    vd = ImageDraw.Draw(vig_s)
    vw, vh = vig_s.size
    vd.ellipse((-vw * 0.08, -vh * 0.1, vw * 1.08, vh * 1.1), fill=255)
    vig_s = vig_s.filter(ImageFilter.GaussianBlur(28))
    vig_inv = ImageOps.invert(vig_s).resize((w, h), Image.Resampling.BILINEAR)
    dark_overlay = Image.new("RGBA", (w, h), (4, 6, 12, 130))
    dark_overlay.putalpha(vig_inv.point(lambda p: int(p * 0.52)))
    bg = Image.alpha_composite(bg, dark_overlay)
    return bg


def _build_liquid_glass_panel(
    bg: Image.Image,
    box: Tuple[int, int, int, int],
    radius: int,
    primary: Tuple[int, int, int],
    secondary: Tuple[int, int, int],
    deep_tint: Tuple[int, int, int],
) -> Image.Image:
    """
    Generate an Apple iOS 26 / visionOS Liquid Glass panel with REAL optical rim refraction:
    - Convex lens-magnified frosted glass interior
    - Snell-law curved bezel light bending with prismatic chromatic RGB dispersion along the rim
    - Directional Fresnel specular highlights + caustic inner rim illumination
    """
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0, y1 - y0
    w, h = bg.size

    # 1. Convex slightly magnified frosted glass interior (subtle 1.045x lens zoom)
    zx = int(cw * 0.022)
    zy = int(ch * 0.022)
    lens_crop = bg.crop(
        (max(0, x0 + zx), max(0, y0 + zy), min(w, x1 - zx), min(h, y1 - zy))
    ).resize((cw, ch), Image.Resampling.BICUBIC)
    interior = lens_crop.filter(ImageFilter.GaussianBlur(20))
    interior = ImageEnhance.Color(interior).enhance(1.18)
    interior = ImageEnhance.Brightness(interior).enhance(1.06).convert("RGBA")

    # Subtle dark translucent glass body tint so white typography is razor legible on bright covers
    body_tint = Image.new("RGBA", (cw, ch), (*deep_tint, 102))
    interior = Image.alpha_composite(interior, body_tint)

    # 2. Real optical curved-glass rim refraction + chromatic RGB dispersion (half-res fast path)
    scale = 2
    sw, sh = cw // scale, ch // scale
    sr = radius / float(scale)
    pad = 24
    pad_full = pad * scale

    src_x0 = max(0, x0 - pad_full)
    src_y0 = max(0, y0 - pad_full)
    src_x1 = min(w, x1 + pad_full)
    src_y1 = min(h, y1 + pad_full)
    # Pad cleanly into exact (cw + 2*pad_full, ch + 2*pad_full)
    padded_full = Image.new("RGB", (cw + 2 * pad_full, ch + 2 * pad_full), deep_tint)
    cropped_src = bg.convert("RGB").crop((src_x0, src_y0, src_x1, src_y1))
    padded_full.paste(cropped_src, (src_x0 - (x0 - pad_full), src_y0 - (y0 - pad_full)))
    src_small = padded_full.resize((sw + 2 * pad, sh + 2 * pad), Image.Resampling.BILINEAR)
    src_small = src_small.filter(ImageFilter.GaussianBlur(2.2))

    src_px = src_small.load()
    src_w, src_h = src_small.size

    rim_small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    rim_px = rim_small.load()

    hx = sw * 0.5 - sr
    hy = sh * 0.5 - sr
    cx = sw * 0.5
    cy = sh * 0.5
    rim_width = 21.0  # 42px full-res optical curved glass bezel!
    pr, pg, pb = primary
    sr_c, sg_c, sb_c = secondary

    for y in range(sh):
        py = y - cy
        abs_py = abs(py)
        # Fast interior row skip: only pixels near top/bottom OR left/right rim need refraction
        in_mid_y = abs_py < (hy + sr - rim_width - 1.0)
        for x in range(sw):
            px = x - cx
            if in_mid_y and abs(px) < (hx + sr - rim_width - 1.0):
                continue

            sdf, nx, ny = _rounded_rect_sdf_normal(px, py, hx, hy, sr)
            if sdf > 0.5:
                continue
            edge_d = -sdf
            if edge_d > rim_width:
                continue

            # t: 0 at inner rim edge, 1 at outer curved glass boundary
            t = max(0.0, min(1.0, 1.0 - edge_d / rim_width))
            bend = (t * t) * 15.5  # Snell curvature bends light rays strongly near rim

            # Prismatic chromatic RGB dispersion (R bends least, B bends most)
            sx_r = int(max(0, min(src_w - 1, x + pad + nx * (bend * 0.72))))
            sy_r = int(max(0, min(src_h - 1, y + pad + ny * (bend * 0.72))))
            sx_g = int(max(0, min(src_w - 1, x + pad + nx * (bend * 1.02))))
            sy_g = int(max(0, min(src_h - 1, y + pad + ny * (bend * 1.02))))
            sx_b = int(max(0, min(src_w - 1, x + pad + nx * (bend * 1.36))))
            sy_b = int(max(0, min(src_h - 1, y + pad + ny * (bend * 1.36))))

            r_val = src_px[sx_r, sy_r][0]
            g_val = src_px[sx_g, sy_g][1]
            b_val = src_px[sx_b, sy_b][2]

            # Directional Fresnel reflection (top-left crisp white + bottom-right theme bounce)
            spec_tl = max(0.0, nx * (-0.72) + ny * (-0.69))
            spec_br = max(0.0, nx * 0.68 + ny * 0.73)
            fresnel_w = (t ** 2.4) * (0.28 + 0.95 * (spec_tl ** 1.5))
            fresnel_c = (t ** 2.2) * (0.55 * (spec_br ** 1.6))

            # Caustic bright internal reflection band where light concentrates inside the meniscus
            caustic = math.sin(t * math.pi) * (0.20 + 0.24 * max(spec_tl, spec_br))

            boost = 1.0 + 0.26 * t
            out_r = min(
                255,
                int(r_val * boost + fresnel_w * 195 + fresnel_c * sr_c * 0.72 + caustic * pr * 0.55),
            )
            out_g = min(
                255,
                int(g_val * boost + fresnel_w * 198 + fresnel_c * sg_c * 0.72 + caustic * pg * 0.55),
            )
            out_b = min(
                255,
                int(b_val * boost + fresnel_w * 205 + fresnel_c * sb_c * 0.72 + caustic * pb * 0.55),
            )
            alpha = int(min(255, (t ** 1.05) * 238))
            rim_px[x, y] = (out_r, out_g, out_b, alpha)

    rim_full = rim_small.resize((cw, ch), Image.Resampling.LANCZOS)
    glass = Image.alpha_composite(interior, rim_full)

    # 3. Sweeping top liquid-glass meniscus reflection sheen
    sheen = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen, "RGBA")
    sd.ellipse((-int(cw * 0.14), -int(ch * 0.68), int(cw * 0.92), int(ch * 0.42)), fill=(255, 255, 255, 30))
    sd.ellipse((-int(cw * 0.05), -int(ch * 0.55), int(cw * 0.48), int(ch * 0.22)), fill=(*primary, 26))
    sheen = sheen.filter(ImageFilter.GaussianBlur(26))
    glass = Image.alpha_composite(glass, sheen)

    # 4. Razor-crisp 2x supersampled specular glass border (luminous top-left + theme bottom-right)
    border_hi = Image.new("RGBA", (cw * 2, ch * 2), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_hi, "RGBA")
    # Outer luminous hairline
    bd.rounded_rectangle(
        (2, 2, cw * 2 - 3, ch * 2 - 3),
        radius=radius * 2,
        outline=(255, 255, 255, 165),
        width=4,
    )
    # Subtle inner prismatic bevel ring
    bd.rounded_rectangle(
        (7, 7, cw * 2 - 8, ch * 2 - 8),
        radius=max(4, radius * 2 - 5),
        outline=(*primary, 95),
        width=3,
    )
    border = border_hi.resize((cw, ch), Image.Resampling.LANCZOS)
    glass = Image.alpha_composite(glass, border)

    # Clip everything to anti-aliased rounded glass silhouette
    glass_mask = _rounded_mask((cw, ch), radius, supersample=2)
    final_glass = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    final_glass.paste(glass, (0, 0), glass_mask)
    return final_glass


def _make_cover_with_bezel(
    cover_clean: Image.Image,
    size: int = 324,
    radius: int = 34,
) -> Image.Image:
    cover = ImageOps.fit(cover_clean.convert("RGBA"), (size, size), Image.Resampling.LANCZOS)
    # Subtle top-left glass specular sheen on cover
    gloss = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gloss, "RGBA")
    gd.ellipse((-size // 3, -size // 2, size, size // 2), fill=(255, 255, 255, 26))
    gloss = gloss.filter(ImageFilter.GaussianBlur(18))
    cover = Image.alpha_composite(cover, gloss)

    # Crisp glass bezel rim
    rim_hi = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(rim_hi, "RGBA").rounded_rectangle(
        (2, 2, size * 2 - 3, size * 2 - 3),
        radius=radius * 2,
        outline=(255, 255, 255, 165),
        width=4,
    )
    cover = Image.alpha_composite(cover, rim_hi.resize((size, size), Image.Resampling.LANCZOS))

    mask = _rounded_mask((size, size), radius, supersample=2)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(cover, (0, 0), mask)
    return out


def _draw_supersampled_controls(
    width: int,
    height: int,
    primary: Tuple[int, int, int],
) -> Image.Image:
    """Draw ultra-crisp 2x supersampled Apple Liquid Glass playback controls."""
    s = 2
    img = Image.new("RGBA", (width * s, height * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    cy = (height * s) // 2
    cx = (width * s) // 2

    # 1. Center Liquid Glass Pause Sphere
    btn_r = 34 * s
    # Soft glow behind play/pause sphere
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow, "RGBA").ellipse(
        (cx - btn_r - 12, cy - btn_r - 12, cx + btn_r + 12, cy + btn_r + 12),
        fill=(*primary, 95),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img, "RGBA")

    # Frosted liquid sphere fill + crisp specular rim
    d.ellipse(
        (cx - btn_r, cy - btn_r, cx + btn_r, cy + btn_r),
        fill=(255, 255, 255, 58),
        outline=(255, 255, 255, 215),
        width=3,
    )
    # Top specular crescent inside button
    d.ellipse(
        (cx - btn_r + 14, cy - btn_r + 6, cx + btn_r - 14, cy - 2),
        fill=(255, 255, 255, 42),
    )
    # Pause bars
    bar_w = 9 * s
    bar_h = 26 * s
    bar_gap = 7 * s
    d.rounded_rectangle(
        (cx - bar_gap - bar_w, cy - bar_h // 2, cx - bar_gap, cy + bar_h // 2),
        radius=5,
        fill=(255, 255, 255, 248),
    )
    d.rounded_rectangle(
        (cx + bar_gap, cy - bar_h // 2, cx + bar_gap + bar_w, cy + bar_h // 2),
        radius=5,
        fill=(255, 255, 255, 248),
    )

    # 2. Previous Track Icon (left of center)
    px = cx - 96 * s
    icon_c = (242, 246, 255, 225)
    d.rounded_rectangle((px - 18 * s, cy - 12 * s, px - 13 * s, cy + 12 * s), radius=3, fill=icon_c)
    d.polygon(
        [(px - 11 * s, cy), (px + 6 * s, cy - 13 * s), (px + 6 * s, cy + 13 * s)],
        fill=icon_c,
    )
    d.polygon(
        [(px + 4 * s, cy), (px + 20 * s, cy - 13 * s), (px + 20 * s, cy + 13 * s)],
        fill=icon_c,
    )

    # 3. Next Track Icon (right of center)
    nx = cx + 96 * s
    d.rounded_rectangle((nx + 13 * s, cy - 12 * s, nx + 18 * s, cy + 12 * s), radius=3, fill=icon_c)
    d.polygon(
        [(nx + 11 * s, cy), (nx - 6 * s, cy - 13 * s), (nx - 6 * s, cy + 13 * s)],
        fill=icon_c,
    )
    d.polygon(
        [(nx - 4 * s, cy), (nx - 20 * s, cy - 13 * s), (nx - 20 * s, cy + 13 * s)],
        fill=icon_c,
    )

    # 4. Left Accent: Mini Animated-Style Equalizer Wave Bars
    eq_x = cx - 196 * s
    eq_heights = [10, 22, 16, 28, 14]
    for i, bh in enumerate(eq_heights):
        bx = eq_x + i * 9 * s
        half_h = (bh * s) // 2
        d.rounded_rectangle(
            (bx, cy - half_h, bx + 4 * s, cy + half_h),
            radius=3,
            fill=(*primary, 220) if i % 2 == 1 else (235, 242, 255, 175),
        )

    # 5. Right Accent: Minimal Liquid Audio Wave / Volume Arcs
    vx = cx + 178 * s
    d.rounded_rectangle((vx, cy - 6 * s, vx + 7 * s, cy + 6 * s), radius=3, fill=(235, 242, 255, 195))
    d.polygon(
        [(vx + 6 * s, cy - 6 * s), (vx + 16 * s, cy - 13 * s), (vx + 16 * s, cy + 13 * s), (vx + 6 * s, cy + 6 * s)],
        fill=(235, 242, 255, 195),
    )
    d.arc((vx + 13 * s, cy - 11 * s, vx + 27 * s, cy + 11 * s), start=-50, end=50, fill=(235, 242, 255, 185), width=4)
    d.arc((vx + 18 * s, cy - 17 * s, vx + 36 * s, cy + 17 * s), start=-50, end=50, fill=(*primary, 215), width=4)

    return img.resize((width, height), Image.Resampling.LANCZOS)


# ================= MAIN RENDERER =================
def _render_thumb(img: Image.Image, title: str, channel: str, duration: str, path: str) -> str:
    W, H = 1280, 720
    cover_clean = trim_black_bars(img)
    primary, secondary, deep_tint = extract_theme_palette(cover_clean)

    # 1. Theme-matched ambient background with luminous light ribbons
    canvas = _build_ambient_theme_background(cover_clean, (W, H), primary, secondary, deep_tint)

    # 2. Floating Liquid Glass Panel Shadow
    card_box = (110, 102, 1170, 618)  # 1060 x 516
    x0, y0, x1, y1 = card_box
    cw, ch = x1 - x0, y1 - y0
    card_radius = 58

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow, "RGBA").rounded_rectangle(
        (x0 + 6, y0 + 18, x1 + 6, y1 + 26),
        radius=card_radius,
        fill=(4, 6, 12, 160),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    canvas = Image.alpha_composite(canvas, shadow)

    # 3. Real Optical Liquid Glass Panel (curved rim light bending + chromatic dispersion)
    glass_panel = _build_liquid_glass_panel(
        canvas, card_box, card_radius, primary, secondary, deep_tint
    )
    canvas.alpha_composite(glass_panel, (x0, y0))

    # 4. Album Cover Ambient Glow + Floating Cover Art
    cover_size = 344
    cover_x = x0 + 56
    cover_y = y0 + (ch - cover_size) // 2

    art_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(art_glow, "RGBA").rounded_rectangle(
        (cover_x - 14, cover_y - 6, cover_x + cover_size + 14, cover_y + cover_size + 22),
        radius=44,
        fill=(*primary, 130),
    )
    art_glow = art_glow.filter(ImageFilter.GaussianBlur(30))
    canvas = Image.alpha_composite(canvas, art_glow)

    art_shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(art_shadow, "RGBA").rounded_rectangle(
        (cover_x + 4, cover_y + 12, cover_x + cover_size + 4, cover_y + cover_size + 16),
        radius=34,
        fill=(0, 0, 0, 145),
    )
    art_shadow = art_shadow.filter(ImageFilter.GaussianBlur(18))
    canvas = Image.alpha_composite(canvas, art_shadow)

    cover_art = _make_cover_with_bezel(cover_clean, size=cover_size, radius=34)
    canvas.alpha_composite(cover_art, (cover_x, cover_y))

    # 5. Editorial Right Column Typography (NO white notch/pill box; true RGBA alpha compositing)
    col_x = cover_x + cover_size + 48
    col_w = x1 - col_x - 56

    # Ensure native Noto fonts are available for any non-Latin scripts in title/channel
    safe_title = normalize_stylized_latin(title) or "Unknown Track"
    safe_channel = normalize_stylized_latin(channel) if channel else ""
    subtitle_text = safe_channel if safe_channel else "Now Streaming • Voice Stage"
    ensure_fonts_for_text_sync(f"{safe_title} {subtitle_text}", weight="bold")
    ensure_fonts_for_text_sync(subtitle_text, weight="regular")

    # Separate transparent UI overlay so translucent fills alpha-blend cleanly (never turn opaque white!)
    ui_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ui_overlay, "RGBA")

    # Top status header: clean glowing emerald dot + crisp label directly on frosted glass (no white pill!)
    status_y = y0 + 62
    dot_cx = col_x + 7
    dot_cy = status_y + 10
    dot_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(dot_glow, "RGBA").ellipse(
        (dot_cx - 11, dot_cy - 11, dot_cx + 11, dot_cy + 11),
        fill=(72, 245, 162, 185),
    )
    dot_glow = dot_glow.filter(ImageFilter.GaussianBlur(5))
    canvas = Image.alpha_composite(canvas, dot_glow)

    od.ellipse((dot_cx - 5, dot_cy - 5, dot_cx + 5, dot_cy + 5), fill=(110, 255, 185, 255))
    od.text(
        (col_x + 22, status_y + 1),
        "LIVE VOICE CHAT",
        fill=(232, 244, 240, 220),
        font=FONTS["badge"],
    )

    # Subtle translucent HI-RES tag on top-right of column (true alpha-composited dark glass)
    hr_label = "HI-RES"
    hr_w = int(_text_width(od, hr_label, FONTS["badge"])) + 24
    hr_h = 28
    hr_x = col_x + col_w - hr_w
    hr_y = status_y - 4
    if hr_x > col_x + 195:
        od.rounded_rectangle(
            (hr_x, hr_y, hr_x + hr_w, hr_y + hr_h),
            radius=hr_h // 2,
            fill=(*primary, 48),
            outline=(255, 255, 255, 95),
            width=1,
        )
        od.text((hr_x + 12, hr_y + 5), hr_label, fill=(255, 255, 255, 232), font=FONTS["badge"])

    # Song Title (auto-fits up to 2 crisp multilingual lines with true alpha drop shadow)
    title_size = 44 if len(safe_title) <= 24 else 38
    title_lines = wrap_multilingual_lines(
        od,
        safe_title,
        size=title_size,
        max_width=col_w,
        max_lines=2,
        weight="bold",
        preferred_latin_paths=_BOLD_LATIN_PATHS,
    )
    title_y = status_y + 38
    line_step = 54 if title_size >= 44 else 48
    shadow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd_txt = ImageDraw.Draw(shadow_layer, "RGBA")
    text_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td_txt = ImageDraw.Draw(text_layer, "RGBA")

    for idx, line in enumerate(title_lines):
        ly = title_y + idx * line_step
        draw_multilingual_text(
            sd_txt,
            (col_x + 2, ly + 2),
            line,
            size=title_size,
            fill=(0, 0, 0, 125),
            weight="bold",
            preferred_latin_paths=_BOLD_LATIN_PATHS,
        )
        draw_multilingual_text(
            td_txt,
            (col_x, ly),
            line,
            size=title_size,
            fill=(255, 255, 255, 252),
            weight="bold",
            preferred_latin_paths=_BOLD_LATIN_PATHS,
        )

    # Artist / Channel Subtitle (multilingual, auto-truncated cleanly to column width)
    sub_size = 24
    subtitle_fit = truncate_multilingual_text(
        od,
        subtitle_text,
        size=sub_size,
        max_width=col_w,
        weight="regular",
        preferred_latin_paths=_REG_LATIN_PATHS,
    )
    sub_y = title_y + len(title_lines) * line_step + 10
    draw_multilingual_text(
        sd_txt,
        (col_x + 1, sub_y + 1),
        subtitle_fit,
        size=sub_size,
        fill=(0, 0, 0, 100),
        weight="regular",
        preferred_latin_paths=_REG_LATIN_PATHS,
    )
    draw_multilingual_text(
        td_txt,
        (col_x, sub_y),
        subtitle_fit,
        size=sub_size,
        fill=(228, 236, 248, 218),
        weight="regular",
        preferred_latin_paths=_REG_LATIN_PATHS,
    )

    # 6. Liquid Glass Progress Track + Glowing Droplet Playhead (true translucent glass trough!)
    bar_y = y0 + 286
    bar_h = 10
    bar_x0 = col_x
    bar_x1 = col_x + col_w
    bar_w = bar_x1 - bar_x0

    od.rounded_rectangle(
        (bar_x0, bar_y, bar_x1, bar_y + bar_h),
        radius=bar_h // 2,
        fill=(255, 255, 255, 52),
        outline=(255, 255, 255, 88),
        width=1,
    )

    # Composite UI shapes + shadows + crisp multilingual text cleanly onto canvas
    canvas = Image.alpha_composite(canvas, ui_overlay)
    canvas = Image.alpha_composite(canvas, shadow_layer)
    canvas = Image.alpha_composite(canvas, text_layer)

    # Active luminous theme-to-white progress fill (~36%)
    fill_w = max(36, int(bar_w * 0.36))
    grad = Image.new("RGBA", (fill_w, bar_h), (0, 0, 0, 0))
    gpx = grad.load()
    for gx in range(fill_w):
        f = gx / max(1, fill_w - 1)
        cr = int(primary[0] * (1.0 - f * 0.65) + 255 * (f * 0.65))
        cg = int(primary[1] * (1.0 - f * 0.65) + 255 * (f * 0.65))
        cb = int(primary[2] * (1.0 - f * 0.65) + 255 * (f * 0.65))
        for gy in range(bar_h):
            gpx[gx, gy] = (cr, cg, cb, 245)
    gmask = _rounded_mask((fill_w, bar_h), bar_h // 2, supersample=2)
    grad_clipped = Image.new("RGBA", (fill_w, bar_h), (0, 0, 0, 0))
    grad_clipped.paste(grad, (0, 0), gmask)
    canvas.alpha_composite(grad_clipped, (bar_x0, bar_y))

    # Glowing liquid droplet playhead
    knob_x = bar_x0 + fill_w
    knob_y = bar_y + bar_h // 2
    knob_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(knob_glow, "RGBA").ellipse(
        (knob_x - 18, knob_y - 18, knob_x + 18, knob_y + 18),
        fill=(*primary, 170),
    )
    knob_glow = knob_glow.filter(ImageFilter.GaussianBlur(7))
    canvas = Image.alpha_composite(canvas, knob_glow)

    meta_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    md = ImageDraw.Draw(meta_layer, "RGBA")
    md.ellipse(
        (knob_x - 9, knob_y - 9, knob_x + 9, knob_y + 9),
        fill=(255, 255, 255, 255),
        outline=(*primary, 210),
        width=2,
    )

    # Timestamps below bar
    time_y = bar_y + 18
    md.text((bar_x0, time_y), "00:00", fill=(232, 238, 248, 205), font=FONTS["time"])
    dur_str = str(duration or "00:00").strip()
    dur_w = _text_width(md, dur_str, FONTS["time"])
    md.text((bar_x1 - dur_w, time_y), dur_str, fill=(232, 238, 248, 218), font=FONTS["time"])

    # 8. Subtle Top-Right Brand Watermark
    brand_text = "MIKASA × MUSIC"
    bw = _text_width(md, brand_text, FONTS["brand"])
    md.text((W - bw - 38, 28), brand_text, fill=(255, 255, 255, 165), font=FONTS["brand"])
    canvas = Image.alpha_composite(canvas, meta_layer)

    # 7. Crisp Supersampled Liquid Glass Controls
    ctrl_h = 92
    ctrl_y = y0 + 354
    controls_layer = _draw_supersampled_controls(col_w, ctrl_h, primary)
    canvas.alpha_composite(controls_layer, (col_x, ctrl_y))

    # Final subtle color polish & fast high-quality JPEG save (5x faster encode + upload than PNG optimize=True)
    final_rgb = canvas.convert("RGB")
    final_rgb = ImageEnhance.Contrast(final_rgb).enhance(1.06)
    final_rgb = ImageEnhance.Color(final_rgb).enhance(1.08)
    if str(path).lower().endswith(".jpg") or str(path).lower().endswith(".jpeg"):
        final_rgb.save(path, format="JPEG", quality=90, subsampling=0)
    else:
        final_rgb.save(path, format="PNG", compress_level=3)
    return path


# ================= MAIN =================
async def get_thumb(
    videoid: str,
    title: str | None = None,
    duration: str | None = None,
    thumb_url: str | None = None,
    channel: str | None = None,
):
    is_yt_id = bool(re.match(r"^[a-zA-Z0-9_-]{11}$", str(videoid or "")))
    is_social_id = bool(re.match(r"^soc_[a-fA-F0-9]{6,16}$", str(videoid or "")))
    if not (is_yt_id or is_social_id):
        return ""

    os.makedirs("database/photos", exist_ok=True)
    path = f"database/photos/{videoid}_v3.jpg"

    # Quick disk cache check
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path

    clean_title = clean_text(title, limit=64) if title else ""
    clean_duration = str(duration) if duration else ""
    clean_channel = clean_text(channel, limit=44) if channel else ""

    # Prefetch any required non-Latin Noto fonts in parallel with cover art download
    font_prefetch_task = None
    if clean_title or clean_channel:
        font_prefetch_task = asyncio.create_task(
            ensure_fonts_for_text_async(f"{clean_title} {clean_channel}", weight="bold")
        )

    img = None
    # 1. Try provided thumbnail URL
    if thumb_url:
        img = await fetch_image(thumb_url.split("?")[0])
        if img is None and "?" in thumb_url:
            img = await fetch_image(thumb_url)

    # 2. Try YouTube high-res / standard direct CDNs (only for real 11-char YT IDs)
    if img is None and is_yt_id:
        img = await fetch_image(f"https://img.youtube.com/vi/{videoid}/maxresdefault.jpg")
    if img is None and is_yt_id:
        img = await fetch_image(f"https://img.youtube.com/vi/{videoid}/hqdefault.jpg")

    # 3. If title or duration are missing, or images failed, fallback to VideosSearch (YT only)
    if is_yt_id and (not clean_title or not clean_duration or img is None):
        try:
            data = (
                await VideosSearch(f"https://youtube.com/watch?v={videoid}", limit=1).next()
            )["result"][0]
            if not clean_title:
                clean_title = clean_text(data.get("title", "Unknown"), limit=64)
            if not clean_channel:
                clean_channel = clean_text(
                    data.get("channel", {}).get("name", "")
                    if isinstance(data.get("channel"), dict)
                    else "",
                    limit=44,
                )
            if not clean_duration:
                clean_duration = data.get("duration", "0:00")
            if img is None:
                yt_thumb = data.get("thumbnails", [{}])[0].get("url", "").split("?")[0]
                img = await fetch_image(yt_thumb)
        except Exception:
            pass

    if font_prefetch_task is not None:
        try:
            await font_prefetch_task
        except Exception:
            pass

    if not clean_title:
        clean_title = "Unknown Track"
    if not clean_duration:
        clean_duration = "0:00"
    if img is None:
        img = Image.new("RGBA", (1280, 720), (24, 28, 42, 255))

    await ensure_fonts_for_text_async(f"{clean_title} {clean_channel}", weight="bold")
    if clean_channel:
        await ensure_fonts_for_text_async(clean_channel, weight="regular")

    await asyncio.to_thread(
        _render_thumb,
        img,
        clean_title,
        clean_channel,
        clean_duration,
        path,
    )

    return path
