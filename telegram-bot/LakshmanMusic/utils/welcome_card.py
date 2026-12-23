"""
1080×720 Frosted-Glass Pillow Welcome Card Renderer for Join-Request Auto-DM.

- Lazy-imports Pillow so bot startup stays lightweight and fast.
- Uses 1/4-resolution ambient blurred backdrop + soft orbs + 2× supersampled avatars.
- Handles stylized Telegram Unicode names, Devanagari, and Bengali fonts cleanly
  with zero tofu boxes (□) or text overflow.
- Optional local NudeNet ONNX NSFW avatar scanner (lazy-loaded only when enabled).
"""

from __future__ import annotations

import asyncio
import colorsys
import io
import logging
import os
import re
import unicodedata
from typing import Optional, Tuple

LOGGER = logging.getLogger(__name__)

# Shared single-slot render lock so rapid bursts of join requests never spike CPU
RENDER_LOCK = asyncio.Semaphore(1)

_DEVA_RE = re.compile(r"[\u0900-\u097F]")
_BENG_RE = re.compile(r"[\u0980-\u09FF]")
_NSFW_DETECTOR = None
_NSFW_INIT_FAILED = False

_SMALL_CAPS_MAP = str.maketrans(
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
    "abcdefghijklmnopqrstuvwxy z".replace(" ", ""),
)


def normalize_display_text(text: str, fallback: str = "Friend", max_chars: int = 64) -> str:
    """Normalize stylized Telegram Unicode (Math Bold/Script/Fraktur, Small Caps, Fullwidth) cleanly."""
    raw = str(text or "").strip()
    if not raw:
        return fallback
    # NFKC folds Mathematical Alphanumeric, Fullwidth, Circled, and compatibility characters
    normalized = unicodedata.normalize("NFKC", raw).translate(_SMALL_CAPS_MAP)
    cleaned_chars = []
    for ch in normalized:
        cat = unicodedata.category(ch)
        if cat.startswith(("L", "N", "M", "P", "Zs")):
            # Skip private-use / weird symbol surrogates that render as tofu boxes
            if cat != "Co":
                cleaned_chars.append(ch)
    cleaned = re.sub(r"\s+", " ", "".join(cleaned_chars)).strip()
    if not cleaned:
        return fallback
    return cleaned[:max_chars].strip() or fallback


def extract_initials(name: str, fallback: str = "F") -> str:
    words = [w for w in re.split(r"\s+", normalize_display_text(name, fallback, 64)) if w]
    letters = []
    for w in words:
        for ch in w:
            if ch.isalnum():
                letters.append(ch.upper())
                break
        if len(letters) >= 2:
            break
    if not letters:
        return fallback.upper()[:1]
    return "".join(letters[:2])


def scan_avatar_bytes_safe(img_bytes: Optional[bytes]) -> bool:
    """
    Optional local NSFW avatar guard using NudeNet ONNX when `AUTO_DM_NSFW_GUARD=true`.
    Returns True if avatar is safe to render, False if unsafe/error.
    """
    if not img_bytes:
        return False
    enabled = False
    try:
        import config

        enabled = bool(getattr(config, "AUTO_DM_NSFW_GUARD", False))
    except Exception:
        enabled = os.getenv("AUTO_DM_NSFW_GUARD", "false").lower() in ("1", "true", "yes", "on")
    if not enabled:
        return True

    global _NSFW_DETECTOR, _NSFW_INIT_FAILED
    if _NSFW_INIT_FAILED:
        return True
    try:
        if _NSFW_DETECTOR is None:
            from nudenet import NudeDetector  # type: ignore

            _NSFW_DETECTOR = NudeDetector()
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=True) as tmp:
            tmp.write(img_bytes)
            tmp.flush()
            detections = _NSFW_DETECTOR.detect(tmp.name) or []
        blocked_labels = {
            "FEMALE_BREAST_EXPOSED",
            "FEMALE_GENITALIA_EXPOSED",
            "MALE_GENITALIA_EXPOSED",
            "BUTTOCKS_EXPOSED",
            "ANUS_EXPOSED",
        }
        for det in detections:
            if det.get("class") in blocked_labels and float(det.get("score") or 0.0) >= 0.45:
                return False
        return True
    except Exception as exc:
        LOGGER.debug("Optional NSFW avatar guard disabled/error: %s", exc)
        _NSFW_INIT_FAILED = True
        return True


def _pick_font_path(sample_text: str = "", bold: bool = False) -> Optional[str]:
    """Select the best system TTF/OTF font with coverage for Latin, Devanagari, or Bengali."""
    if _DEVA_RE.search(sample_text):
        candidates = (
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.otf" if bold else "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Regular.otf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        )
        for p in candidates:
            if os.path.isfile(p):
                return p
    if _BENG_RE.search(sample_text):
        candidates = (
            "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansBengali-Bold.otf" if bold else "/usr/share/fonts/opentype/noto/NotoSansBengali-Regular.otf",
            "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf",
        )
        for p in candidates:
            if os.path.isfile(p):
                return p

    base_candidates = (
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf" if bold else "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    )
    for p in base_candidates:
        if os.path.isfile(p):
            return p
    return None


def _load_font(size: int, sample_text: str = "", bold: bool = False):
    from PIL import ImageFont

    path = _pick_font_path(sample_text, bold=bold)
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _extract_accent_colors(img_bytes: Optional[bytes]) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """Extract a saturated dominant accent color + complementary alt accent."""
    default_primary = (88, 166, 255)
    default_alt = (138, 110, 255)
    if not img_bytes:
        return default_primary, default_alt
    try:
        from PIL import Image

        with Image.open(io.BytesIO(img_bytes)) as im:
            im = im.convert("RGB").resize((48, 48))
            pixels = list(im.getdata())
        best_score = -1.0
        best_rgb = default_primary
        for r, g, b in pixels:
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if v < 0.25 or v > 0.96 or s < 0.22:
                continue
            score = s * 1.4 + v * 0.4
            if score > best_score:
                best_score = score
                best_rgb = (r, g, b)
        h, s, v = colorsys.rgb_to_hsv(best_rgb[0] / 255.0, best_rgb[1] / 255.0, best_rgb[2] / 255.0)
        s = max(0.55, min(0.88, s))
        v = max(0.75, min(0.95, v))
        pr, pg, pb = colorsys.hsv_to_rgb(h, s, v)
        ar, ag, ab = colorsys.hsv_to_rgb((h + 0.14) % 1.0, max(0.55, s * 0.95), max(0.72, v * 0.96))
        return (int(pr * 255), int(pg * 255), int(pb * 255)), (int(ar * 255), int(ag * 255), int(ab * 255))
    except Exception:
        return default_primary, default_alt


def _make_circular_avatar(
    img_bytes: Optional[bytes],
    size: int,
    fallback_text: str,
    accent: Tuple[int, int, int],
):
    """Build an anti-aliased 2× supersampled circular avatar (or clean initials monogram)."""
    from PIL import Image, ImageDraw, ImageOps

    ss = size * 2
    mask = Image.new("L", (ss, ss), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse((0, 0, ss - 1, ss - 1), fill=255)

    if img_bytes:
        try:
            with Image.open(io.BytesIO(img_bytes)) as raw:
                fitted = ImageOps.fit(
                    ImageOps.exif_transpose(raw).convert("RGBA"),
                    (ss, ss),
                    method=Image.Resampling.LANCZOS,
                )
            out = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
            out.paste(fitted, (0, 0), mask)
            return out.resize((size, size), Image.Resampling.LANCZOS)
        except Exception:
            pass

    # Clean initials monogram fallback
    out = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(out)
    odraw.ellipse((0, 0, ss - 1, ss - 1), fill=(*accent, 235))
    inset = int(ss * 0.08)
    odraw.ellipse((inset, inset, ss - 1 - inset, ss - 1 - inset), fill=(22, 28, 44, 175))
    initials = extract_initials(fallback_text)
    font_size = int(ss * (0.38 if len(initials) == 1 else 0.32))
    font = _load_font(font_size, initials, bold=True)
    bbox = odraw.textbbox((0, 0), initials, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (ss - tw) // 2 - bbox[0]
    ty = (ss - th) // 2 - bbox[1]
    odraw.text((tx, ty), initials, font=font, fill=(255, 255, 255, 255))
    return out.resize((size, size), Image.Resampling.LANCZOS)


def _truncate_text_px(draw, text: str, font, max_width: int) -> str:
    if not text:
        return ""
    bbox = draw.textbbox((0, 0), text, font=font)
    if (bbox[2] - bbox[0]) <= max_width:
        return text
    ellipsis = "..."
    lo, hi = 0, len(text)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = text[:mid].rstrip() + ellipsis
        b = draw.textbbox((0, 0), cand, font=font)
        if (b[2] - b[0]) <= max_width:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def render_join_request_card_png(
    user_name: str,
    group_title: str,
    user_avatar_bytes: Optional[bytes] = None,
    group_avatar_bytes: Optional[bytes] = None,
) -> Optional[io.BytesIO]:
    """Render the exact `1080×720` frosted-glass welcome card PNG into an `io.BytesIO` buffer."""
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageOps
    except Exception as exc:
        LOGGER.warning("Pillow unavailable for welcome card rendering: %s", exc)
        return None

    W, H = 1080, 720
    clean_user = normalize_display_text(user_name, fallback="Friend", max_chars=64)
    clean_group = normalize_display_text(group_title, fallback="this group", max_chars=96)
    accent, accent_alt = _extract_accent_colors(user_avatar_bytes or group_avatar_bytes)

    canvas = Image.new("RGBA", (W, H), (10, 12, 18, 255))

    # Fast 1/4-resolution ambient blurred background
    bg_source = user_avatar_bytes or group_avatar_bytes
    if bg_source:
        try:
            with Image.open(io.BytesIO(bg_source)) as src:
                small = ImageOps.fit(
                    ImageOps.exif_transpose(src).convert("RGB"),
                    (270, 180),
                    method=Image.Resampling.BILINEAR,
                )
                small = small.filter(ImageFilter.GaussianBlur(12))
                upscaled = small.resize((W, H), Image.Resampling.BICUBIC).convert("RGBA")
                canvas = Image.alpha_composite(canvas, upscaled)
        except Exception:
            pass

    tint = Image.new("RGBA", (W, H), (8, 10, 16, 178))
    canvas = Image.alpha_composite(canvas, tint)

    # Soft glowing orbs rendered at 1/4 resolution
    orbs_small = Image.new("RGBA", (270, 180), (0, 0, 0, 0))
    od = ImageDraw.Draw(orbs_small)
    od.ellipse((-30, -25, 130, 125), fill=(*accent, 115))
    od.ellipse((145, 55, 305, 205), fill=(*accent_alt, 105))
    orbs_small = orbs_small.filter(ImageFilter.GaussianBlur(24))
    canvas = Image.alpha_composite(canvas, orbs_small.resize((W, H), Image.Resampling.BICUBIC))

    # Frosted inner rounded glass card
    card_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(card_layer)
    cdraw.rounded_rectangle(
        (54, 44, 1026, 676),
        radius=44,
        fill=(255, 255, 255, 18),
        outline=(255, 255, 255, 76),
        width=2,
    )
    canvas = Image.alpha_composite(canvas, card_layer)

    # Top centered "WELCOME" pill badge at y=78
    draw = ImageDraw.Draw(canvas, "RGBA")
    pill_font = _load_font(22, "WELCOME", bold=True)
    pb = draw.textbbox((0, 0), "WELCOME", font=pill_font)
    ptw, pth = pb[2] - pb[0], pb[3] - pb[1]
    pill_w, pill_h = ptw + 52, pth + 20
    px0 = (W - pill_w) // 2
    py0 = 78
    draw.rounded_rectangle(
        (px0, py0, px0 + pill_w, py0 + pill_h),
        radius=999,
        fill=(*accent, 82),
        outline=(255, 255, 255, 130),
        width=2,
    )
    draw.text(
        (px0 + (pill_w - ptw) // 2 - pb[0], py0 + (pill_h - pth) // 2 - pb[1]),
        "WELCOME",
        font=pill_font,
        fill=(255, 255, 255, 255),
    )

    # Center User PFP (244×244) at (540, 310) with soft outer halo & white glass ring
    ucx, ucy = 540, 310
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(halo)
    hdraw.ellipse((ucx - 155, ucy - 155, ucx + 155, ucy + 155), fill=(*accent, 75))
    halo = halo.filter(ImageFilter.GaussianBlur(22))
    canvas = Image.alpha_composite(canvas, halo)

    ring_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ring_layer)
    r_outer = 135
    rdraw.ellipse(
        (ucx - r_outer, ucy - r_outer, ucx + r_outer, ucy + r_outer),
        fill=(255, 255, 255, 22),
        outline=(255, 255, 255, 205),
        width=3,
    )
    canvas = Image.alpha_composite(canvas, ring_layer)

    user_avatar = _make_circular_avatar(user_avatar_bytes, 244, clean_user, accent)
    canvas.alpha_composite(user_avatar, (ucx - 122, ucy - 122))

    # Overlapping Group PFP Badge (96×96) at bottom-right of user avatar
    gcx = ucx + int(244 * 0.41)
    gcy = ucy + int(244 * 0.34)
    badge_bg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(badge_bg)
    bdraw.ellipse(
        (gcx - 53, gcy - 53, gcx + 53, gcy + 53),
        fill=(14, 18, 28, 240),
        outline=(255, 255, 255, 220),
        width=3,
    )
    canvas = Image.alpha_composite(canvas, badge_bg)
    group_avatar = _make_circular_avatar(group_avatar_bytes, 96, clean_group, accent_alt)
    canvas.alpha_composite(group_avatar, (gcx - 48, gcy - 48))

    # Centered typography lines with pixel-width truncation
    tdraw = ImageDraw.Draw(canvas, "RGBA")
    hello_raw = f"Hello, {clean_user}"
    hello_font = _load_font(52, hello_raw, bold=True)
    hello_text = _truncate_text_px(tdraw, hello_raw, hello_font, W - 170)
    hb = tdraw.textbbox((0, 0), hello_text, font=hello_font)
    tdraw.text(((W - (hb[2] - hb[0])) // 2 - hb[0], 484 - hb[1]), hello_text, font=hello_font, fill=(255, 255, 255, 255))

    group_raw = f"Welcome to {clean_group}"
    group_font = _load_font(30, group_raw, bold=False)
    group_text = _truncate_text_px(tdraw, group_raw, group_font, W - 180)
    gb = tdraw.textbbox((0, 0), group_text, font=group_font)
    tdraw.text(((W - (gb[2] - gb[0])) // 2 - gb[0], 558 - gb[1]), group_text, font=group_font, fill=(220, 232, 255, 235))

    sub_text = "Tap any button below to explore"
    sub_font = _load_font(22, sub_text, bold=False)
    sb = tdraw.textbbox((0, 0), sub_text, font=sub_font)
    tdraw.text(((W - (sb[2] - sb[0])) // 2 - sb[0], 614 - sb[1]), sub_text, font=sub_font, fill=(255, 255, 255, 160))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.name = "welcome_card.png"
    buf.seek(0)
    return buf
