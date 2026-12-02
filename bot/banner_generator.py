import io
import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FONT_CANDIDATES: dict[str, list[str]] = {
    "serif": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
        "DejaVuSerif-Bold.ttf",
    ],
    "sans": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ],
    "sans_regular": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "DejaVuSans.ttf",
    ],
    "mono": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "DejaVuSansMono-Bold.ttf",
    ],
}


def _hex_to_rgb(hex_str: str, fallback: tuple[int, int, int] = (30, 27, 36)) -> tuple[int, int, int]:
    try:
        cleaned = hex_str.strip().lstrip("#")
        if len(cleaned) != 6:
            return fallback
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except Exception:
        return fallback


def _hex_to_rgba(hex_str: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = _hex_to_rgb(hex_str)
    return (r, g, b, alpha)


def _load_font(font_choice: str, size: int, regular: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    if font_choice and os.path.isfile(font_choice):
        try:
            return ImageFont.truetype(font_choice, size=size)
        except Exception:
            pass

    key = "sans_regular" if (regular and font_choice == "sans") else font_choice
    if key not in FONT_CANDIDATES:
        key = "sans_regular" if regular else "serif"

    for path in FONT_CANDIDATES[key]:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue

    # Try Pillow built-in name resolution
    for path in FONT_CANDIDATES[key]:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _create_diagonal_gradient(
    width: int,
    height: int,
    start_hex: str,
    end_hex: str,
) -> Image.Image:
    c1 = _hex_to_rgb(start_hex)
    c2 = _hex_to_rgb(end_hex)
    grid = 96
    small = Image.new("RGBA", (grid, grid))
    px = small.load()
    denom = float((grid - 1) * 2)
    for y in range(grid):
        for x in range(grid):
            t = (x + y) / denom
            r = int(c1[0] + (c2[0] - c1[0]) * t)
            g = int(c1[1] + (c2[1] - c1[1]) * t)
            b = int(c1[2] + (c2[2] - c1[2]) * t)
            px[x, y] = (r, g, b, 255)
    return small.resize((width, height), Image.Resampling.BILINEAR)


def _make_rounded_mask(width: int, height: int, radius: int) -> Image.Image:
    scale = 2
    mask = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (0, 0, width * scale - 1, height * scale - 1),
        radius=radius * scale,
        fill=255,
    )
    return mask.resize((width, height), Image.Resampling.LANCZOS)


def _create_silhouette_avatar(size: int) -> Image.Image:
    scale = 2
    s = size * scale
    img = Image.new("RGBA", (s, s), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Outer dark ring inside white circle (matching screenshot "Yup" avatar)
    pad = int(s * 0.10)
    draw.ellipse((pad, pad, s - pad, s - pad), outline=(45, 42, 52, 255), width=max(4, int(s * 0.045)))

    # Head
    cx = s // 2
    head_r = int(s * 0.14)
    head_cy = int(s * 0.39)
    draw.ellipse(
        (cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r),
        fill=(45, 42, 52, 255),
    )

    # Shoulders arc/ellipse clipped inside circle
    sh_w = int(s * 0.28)
    sh_h = int(s * 0.24)
    sh_top = int(s * 0.57)
    draw.chord(
        (cx - sh_w, sh_top, cx + sh_w, sh_top + sh_h * 2),
        start=180,
        end=360,
        fill=(45, 42, 52, 255),
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _build_circular_avatar(
    pfp_bytes: bytes | None,
    size: int,
    ring_color: tuple[int, int, int, int],
) -> Image.Image:
    ring_w = max(4, int(size * 0.038))
    inner_size = size - ring_w * 2

    if pfp_bytes:
        try:
            src = Image.open(io.BytesIO(pfp_bytes)).convert("RGBA")
            avatar_src = ImageOps.fit(src, (inner_size, inner_size), method=Image.Resampling.LANCZOS)
        except Exception:
            avatar_src = _create_silhouette_avatar(inner_size)
    else:
        avatar_src = _create_silhouette_avatar(inner_size)

    # Supersampled circular mask
    scale = 2
    cmask = Image.new("L", (inner_size * scale, inner_size * scale), 0)
    cdraw = ImageDraw.Draw(cmask)
    cdraw.ellipse((0, 0, inner_size * scale - 1, inner_size * scale - 1), fill=255)
    cmask = cmask.resize((inner_size, inner_size), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (size + 24, size + 24), (0, 0, 0, 0))
    # Drop shadow behind ring
    shadow = Image.new("RGBA", (size + 24, size + 24), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.ellipse((12, 14, 12 + size, 14 + size), fill=(0, 0, 0, 145))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    canvas.alpha_composite(shadow)

    # White/themed ring
    rdraw = ImageDraw.Draw(canvas)
    rdraw.ellipse((12, 12, 12 + size, 12 + size), fill=ring_color)

    # Inner dark hairline separator
    rdraw.ellipse(
        (12 + ring_w - 1, 12 + ring_w - 1, 12 + size - ring_w + 1, 12 + size - ring_w + 1),
        outline=(20, 20, 25, 160),
        width=2,
    )

    canvas.paste(avatar_src, (12 + ring_w, 12 + ring_w), cmask)
    return canvas


def _prepare_character(
    char_path: str | None,
    max_w: int,
    max_h: int,
    sticker_outline: bool = True,
) -> Image.Image | None:
    if not char_path or not os.path.isfile(char_path):
        return None
    try:
        char = Image.open(char_path).convert("RGBA")
    except Exception:
        return None

    # Trim empty transparent edges so positioning is exact
    bbox = char.getbbox()
    if bbox:
        char = char.crop(bbox)

    char.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)

    if not sticker_outline:
        return char

    pad = 16
    expanded = Image.new("RGBA", (char.width + pad * 2, char.height + pad * 2), (0, 0, 0, 0))
    expanded.paste(char, (pad, pad), char)

    alpha = expanded.getchannel("A")
    # Crisp white sticker outline
    dilated = alpha.filter(ImageFilter.MaxFilter(size=11))
    outline_layer = Image.new("RGBA", expanded.size, (255, 255, 255, 255))
    outline_layer.putalpha(dilated)

    # Subtle drop shadow
    shadow_alpha = dilated.filter(ImageFilter.GaussianBlur(radius=5))
    shadow_layer = Image.new("RGBA", expanded.size, (0, 0, 0, 120))
    shadow_layer.putalpha(shadow_alpha)

    final_char = Image.new("RGBA", expanded.size, (0, 0, 0, 0))
    final_char.alpha_composite(shadow_layer, (0, 4))
    final_char.alpha_composite(outline_layer)
    final_char.alpha_composite(expanded)
    return final_char


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_choice: str,
    start_size: int,
    min_size: int,
    max_width: int,
    regular: bool = False,
) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    size = start_size
    while size >= min_size:
        font = _load_font(font_choice, size, regular=regular)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
        size -= 2
    return _load_font(font_choice, min_size, regular=regular)


def _truncate_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    max_width: int,
) -> str:
    bbox = draw.textbbox((0, 0), text, font=font)
    if (bbox[2] - bbox[0]) <= max_width:
        return text
    trimmed = text
    while len(trimmed) > 3:
        trimmed = trimmed[:-1]
        candidate = f"{trimmed}..."
        cbbox = draw.textbbox((0, 0), candidate, font=font)
        if (cbbox[2] - cbbox[0]) <= max_width:
            return candidate
    return text[:3]


def generate_welcome_banner(
    settings: dict[str, Any],
    member_name: str,
    group_name: str,
    pfp_bytes: bytes | None = None,
    character_path: str | None = None,
    background_path: str | None = None,
    logo_path: str | None = None,
) -> io.BytesIO:
    w = int(settings.get("banner_width", 960))
    h = int(settings.get("banner_height", 480))
    scale_x = w / 960.0
    scale_y = h / 480.0
    s_min = min(scale_x, scale_y)

    theme = settings.get("active_theme_config") or {}
    theme_name = theme.get("name") or settings.get("active_theme_name", "Royal Purple")
    bg_primary = theme.get("bg_primary", "#1D132B")
    bg_secondary = theme.get("bg_secondary", "#2A183D")
    grad_start = theme.get("gradient_start", "#4C1D95")
    grad_end = theme.get("gradient_end", "#8B5CF6")
    border_hex = theme.get("border_color", "#A78BFA")
    accent_hex = theme.get("accent_color", "#C084FC")
    title_hex = theme.get("title_color", "#FFFFFF")
    text_hex = theme.get("text_color", "#F3E8FF")
    subtext_hex = theme.get("subtext_color", "#C4B5FD")
    badge_bg_hex = theme.get("badge_bg", "#4A3B5C")
    badge_border_hex = theme.get("badge_border", "#8B6FA8")

    border_style = settings.get("border_style", "accent_frame")
    layout = settings.get("layout", "classic")
    font_choice = settings.get("active_font", "serif")

    # 1. Outer Gradient Frame
    outer_radius = int(32 * s_min)
    frame = _create_diagonal_gradient(w, h, grad_start, grad_end)

    if border_style == "accent_frame":
        # Top-left and bottom-right geometric accent ribbons matching screenshot
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        acc_rgba = _hex_to_rgba(accent_hex, 215)
        odraw.polygon(
            [(0, 0), (int(w * 0.40), 0), (int(w * 0.34), int(h * 0.09)), (0, int(h * 0.09))],
            fill=acc_rgba,
        )
        odraw.polygon(
            [(int(w * 0.62), h), (w, h), (w, int(h * 0.86)), (int(w * 0.70), int(h * 0.86))],
            fill=acc_rgba,
        )
        frame.alpha_composite(overlay)

    outer_mask = _make_rounded_mask(w, h, outer_radius)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(frame, (0, 0), outer_mask)

    # 2. Inner Card Background
    margin = 0 if border_style == "none" else int(16 * s_min)
    inner_w = w - margin * 2
    inner_h = h - margin * 2
    inner_radius = outer_radius if border_style == "none" else int(24 * s_min)

    if background_path and os.path.isfile(background_path):
        try:
            bg_img = Image.open(background_path).convert("RGBA")
            inner_card = ImageOps.fit(bg_img, (inner_w, inner_h), method=Image.Resampling.LANCZOS)
            # Darken custom background subtly for crisp text readability
            tint = Image.new("RGBA", (inner_w, inner_h), _hex_to_rgba(bg_primary, 155))
            inner_card.alpha_composite(tint)
        except Exception:
            inner_card = _create_diagonal_gradient(inner_w, inner_h, bg_primary, bg_secondary)
    else:
        inner_card = _create_diagonal_gradient(inner_w, inner_h, bg_primary, bg_secondary)

    # Subtle ambient glow highlight inside card
    glow = Image.new("RGBA", (inner_w, inner_h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        (int(inner_w * 0.55), int(-inner_h * 0.2), int(inner_w * 1.15), int(inner_h * 0.9)),
        fill=_hex_to_rgba(accent_hex, 28),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=45))
    inner_card.alpha_composite(glow)

    inner_mask = _make_rounded_mask(inner_w, inner_h, inner_radius)
    canvas.paste(inner_card, (margin, margin), inner_mask)

    # 3. Inner Borders
    bdraw = ImageDraw.Draw(canvas)
    if border_style in ("accent_frame", "minimal_thin", "double_glow"):
        bdraw.rounded_rectangle(
            (margin, margin, w - margin - 1, h - margin - 1),
            radius=inner_radius,
            outline=_hex_to_rgba(border_hex, 190),
            width=max(2, int(2 * s_min)),
        )
    if border_style == "double_glow":
        inset = margin + int(8 * s_min)
        bdraw.rounded_rectangle(
            (inset, inset, w - inset - 1, h - inset - 1),
            radius=max(8, inner_radius - int(6 * s_min)),
            outline=_hex_to_rgba(accent_hex, 110),
            width=max(1, int(1.5 * s_min)),
        )
    elif border_style == "royal_corners":
        c_len = int(34 * s_min)
        pad = margin + int(10 * s_min)
        col = _hex_to_rgba(accent_hex, 230)
        lw = max(3, int(3 * s_min))
        # Top-left, Top-right, Bottom-left, Bottom-right brackets
        bdraw.line([(pad, pad + c_len), (pad, pad), (pad + c_len, pad)], fill=col, width=lw)
        bdraw.line([(w - pad - c_len, pad), (w - pad, pad), (w - pad, pad + c_len)], fill=col, width=lw)
        bdraw.line([(pad, h - pad - c_len), (pad, h - pad), (pad + c_len, h - pad)], fill=col, width=lw)
        bdraw.line([(w - pad - c_len, h - pad), (w - pad, h - pad), (w - pad, h - pad - c_len)], fill=col, width=lw)

    # 4. Layout Geometry Calculations
    pfp_enabled = bool(settings.get("pfp_enabled", True))
    char_enabled = bool(settings.get("character_enabled", True))
    char_pos = settings.get("char_position", "right")

    pfp_size_map = {
        "small": int(148 * s_min),
        "medium": int(188 * s_min),
        "large": int(224 * s_min),
    }
    pfp_px = pfp_size_map.get(settings.get("pfp_size", "medium"), int(188 * s_min))

    char_img: Image.Image | None = None
    if char_enabled and character_path:
        char_img = _prepare_character(
            character_path,
            max_w=int(w * 0.30),
            max_h=int(h * 0.72),
            sticker_outline=bool(settings.get("sticker_outline", True)),
        )

    # Determine Character Coordinates
    char_x = w
    if char_img is not None:
        if char_pos == "left":
            char_x = margin + int(18 * s_min)
            char_y = h - margin - char_img.height - int(8 * s_min)
        elif char_pos == "far_right":
            char_x = w - margin - char_img.width - int(4 * s_min)
            char_y = (h - char_img.height) // 2 + int(18 * s_min)
        elif char_pos == "bottom_right":
            char_x = w - margin - char_img.width - int(16 * s_min)
            char_y = h - margin - char_img.height - int(4 * s_min)
        else:  # "right" (default, matches screenshot)
            char_x = w - margin - char_img.width - int(22 * s_min)
            char_y = (h - char_img.height) // 2 + int(20 * s_min)
    else:
        char_y = h

    # Determine Avatar & Text Box Bounds
    if layout == "centered":
        text_left = margin + int(42 * s_min)
        text_right = (char_x - int(16 * s_min)) if (char_img and char_pos != "left") else (w - margin - int(42 * s_min))
        if pfp_enabled:
            avatar = _build_circular_avatar(pfp_bytes, int(pfp_px * 0.75), _hex_to_rgba("#FFFFFF", 255))
            av_x = (text_left + text_right) // 2 - avatar.width // 2
            av_y = margin + int(22 * s_min)
            canvas.alpha_composite(avatar, (av_x, av_y))
            text_top = av_y + avatar.height + int(6 * s_min)
        else:
            text_top = margin + int(56 * s_min)
    else:
        # "classic", "compact", "minimal"
        if char_img and char_pos == "left":
            left_anchor = char_x + char_img.width + int(18 * s_min)
            text_right = w - margin - int(32 * s_min)
        else:
            left_anchor = margin + int(36 * s_min)
            text_right = (char_x - int(14 * s_min)) if char_img else (w - margin - int(36 * s_min))

        if pfp_enabled:
            avatar = _build_circular_avatar(pfp_bytes, pfp_px, _hex_to_rgba("#FFFFFF", 255))
            av_x = left_anchor
            av_y = (h - avatar.height) // 2
            canvas.alpha_composite(avatar, (av_x, av_y))
            text_left = av_x + avatar.width + int(22 * s_min)
        else:
            text_left = left_anchor + int(12 * s_min)

        text_top = margin + int(66 * s_min)

    text_max_w = max(180, text_right - text_left)

    # 5. Optional Banner Logo (top-right inside inner card)
    if settings.get("logo_enabled", False) and logo_path and os.path.isfile(logo_path):
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo.thumbnail((int(68 * s_min), int(68 * s_min)), Image.Resampling.LANCZOS)
            lx = w - margin - logo.width - int(24 * s_min)
            ly = margin + int(20 * s_min)
            canvas.alpha_composite(logo, (lx, ly))
        except Exception:
            pass

    # 6. Typography (Title, Member Name, Group Line, Subtitle, Theme Badge)
    tdraw = ImageDraw.Draw(canvas)
    title_text = str(settings.get("banner_title") or "WELCOME").strip()
    subtitle_text = str(settings.get("banner_subtitle") or "").strip()
    show_group = bool(settings.get("show_group_line", True))
    group_override = str(settings.get("group_display_override") or "").strip()
    effective_group = group_override if group_override else group_name
    group_line = f"to {effective_group}" if show_group else ""

    title_font = _fit_font(tdraw, title_text, font_choice, int(46 * s_min), int(24 * s_min), text_max_w)
    name_font = _fit_font(tdraw, member_name, font_choice, int(34 * s_min), int(18 * s_min), text_max_w)
    group_font = _load_font("sans" if font_choice == "serif" else font_choice, max(12, int(17 * s_min)), regular=True)
    sub_font = _load_font("sans" if font_choice == "serif" else font_choice, max(11, int(15 * s_min)), regular=True)

    cur_y = text_top

    def draw_text_line(
        txt: str,
        y: int,
        font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
        fill_hex: str,
        center: bool = False,
    ) -> int:
        if not txt:
            return y
        safe_txt = _truncate_text(tdraw, txt, font, text_max_w)
        bbox = tdraw.textbbox((0, 0), safe_txt, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (text_left + (text_max_w - tw) // 2) if center else text_left
        # Subtle shadow for legibility
        tdraw.text((x + 1, y + 2), safe_txt, font=font, fill=(0, 0, 0, 140))
        tdraw.text((x, y), safe_txt, font=font, fill=_hex_to_rgba(fill_hex, 255))
        return y + th

    is_centered = layout == "centered"
    cur_y = draw_text_line(title_text, cur_y, title_font, title_hex, center=is_centered)
    cur_y += int(18 * s_min)

    cur_y = draw_text_line(member_name, cur_y, name_font, text_hex, center=is_centered)
    cur_y += int(8 * s_min)

    if group_line:
        cur_y = draw_text_line(group_line, cur_y, group_font, text_hex, center=is_centered)
        cur_y += int(18 * s_min)

    if subtitle_text and layout != "minimal":
        cur_y = draw_text_line(subtitle_text, cur_y, sub_font, subtext_hex, center=is_centered)
        cur_y += int(22 * s_min)

    # 7. Theme Pill Badge (matching screenshot)
    if settings.get("show_theme_badge", True) and layout != "minimal":
        badge_w = min(int(275 * s_min), text_max_w)
        badge_h = int(32 * s_min)
        badge_x = (text_left + (text_max_w - badge_w) // 2) if is_centered else text_left
        badge_y = min(cur_y + int(6 * s_min), h - margin - badge_h - int(22 * s_min))
        tdraw.rounded_rectangle(
            (badge_x, badge_y, badge_x + badge_w, badge_y + badge_h),
            radius=badge_h // 2,
            fill=_hex_to_rgba(badge_bg_hex, 185),
            outline=_hex_to_rgba(badge_border_hex, 210),
            width=max(1, int(1.5 * s_min)),
        )
        badge_font = _load_font("sans", max(11, int(13 * s_min)), regular=False)
        badge_txt = _truncate_text(tdraw, theme_name, badge_font, badge_w - int(28 * s_min))
        bb = tdraw.textbbox((0, 0), badge_txt, font=badge_font)
        bx = badge_x + int(16 * s_min)
        by = badge_y + (badge_h - (bb[3] - bb[1])) // 2 - bb[1]
        tdraw.text((bx, by), badge_txt, font=badge_font, fill=(240, 240, 248, 245))

    # 8. Composite Anime Character on Top
    if char_img is not None:
        canvas.alpha_composite(char_img, (char_x, char_y))

    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out