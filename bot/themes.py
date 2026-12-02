import copy
import re
from typing import Any

HEX_COLOR_RE = re.compile(r"^#?[0-9A-Fa-f]{6}$")

PREDEFINED_THEMES: dict[str, dict[str, str]] = {
    "Royal Purple": {
        "name": "Royal Purple",
        "bg_primary": "#1D132B",
        "bg_secondary": "#2A183D",
        "gradient_start": "#4C1D95",
        "gradient_end": "#8B5CF6",
        "border_color": "#A78BFA",
        "accent_color": "#C084FC",
        "title_color": "#FFFFFF",
        "text_color": "#F3E8FF",
        "subtext_color": "#C4B5FD",
        "badge_bg": "#4A3B5C",
        "badge_border": "#8B6FA8",
    },
    "Crimson Bloom": {
        "name": "Crimson Bloom",
        "bg_primary": "#26121D",
        "bg_secondary": "#381829",
        "gradient_start": "#881337",
        "gradient_end": "#E11D48",
        "border_color": "#FB7185",
        "accent_color": "#F43F5E",
        "title_color": "#FFFFFF",
        "text_color": "#FFE4E6",
        "subtext_color": "#FDA4AF",
        "badge_bg": "#5E4350",
        "badge_border": "#9F6B7E",
    },
    "Royal Sapphire": {
        "name": "Royal Sapphire",
        "bg_primary": "#121A2F",
        "bg_secondary": "#1A2645",
        "gradient_start": "#1E3A8A",
        "gradient_end": "#3B82F6",
        "border_color": "#60A5FA",
        "accent_color": "#38BDF8",
        "title_color": "#FFFFFF",
        "text_color": "#EFF6FF",
        "subtext_color": "#BFDBFE",
        "badge_bg": "#3F4B66",
        "badge_border": "#6F83AD",
    },
    "Midnight Black": {
        "name": "Midnight Black",
        "bg_primary": "#111216",
        "bg_secondary": "#1B1D24",
        "gradient_start": "#1F2937",
        "gradient_end": "#4B5563",
        "border_color": "#9CA3AF",
        "accent_color": "#D1D5DB",
        "title_color": "#FFFFFF",
        "text_color": "#F9FAFB",
        "subtext_color": "#9CA3AF",
        "badge_bg": "#2E323B",
        "badge_border": "#6B7280",
    },
    "Golden Eclipse": {
        "name": "Golden Eclipse",
        "bg_primary": "#241B12",
        "bg_secondary": "#332619",
        "gradient_start": "#92400E",
        "gradient_end": "#F59E0B",
        "border_color": "#FBBF24",
        "accent_color": "#FDE047",
        "title_color": "#FFFFFF",
        "text_color": "#FEF3C7",
        "subtext_color": "#FCD34D",
        "badge_bg": "#594A39",
        "badge_border": "#9E8465",
    },
    "Custom Theme": {
        "name": "Custom Theme",
        "bg_primary": "#1E1B24",
        "bg_secondary": "#2B2438",
        "gradient_start": "#5B21B6",
        "gradient_end": "#EC4899",
        "border_color": "#F472B6",
        "accent_color": "#A855F7",
        "title_color": "#FFFFFF",
        "text_color": "#F8FAFC",
        "subtext_color": "#CBD5E1",
        "badge_bg": "#474354",
        "badge_border": "#8880A0",
    },
}

COLOR_SWATCHES: list[tuple[str, str]] = [
    ("Purple", "#8B5CF6"),
    ("Crimson", "#E11D48"),
    ("Sapphire", "#3B82F6"),
    ("Gold", "#F59E0B"),
    ("Emerald", "#10B981"),
    ("Cyan", "#06B6D4"),
    ("Pink", "#EC4899"),
    ("White", "#FFFFFF"),
    ("Silver", "#CBD5E1"),
    ("Charcoal", "#1E1B24"),
    ("Obsidian", "#111216"),
    ("Deep Plum", "#26121D"),
]

THEME_COLOR_FIELDS: list[tuple[str, str]] = [
    ("bg_primary", "Background Primary"),
    ("bg_secondary", "Background Secondary"),
    ("gradient_start", "Gradient Start"),
    ("gradient_end", "Gradient End"),
    ("border_color", "Border Color"),
    ("accent_color", "Corner Accent Color"),
    ("title_color", "Title Text Color"),
    ("text_color", "Member Name & Text Color"),
]


def normalize_hex(value: str) -> str | None:
    cleaned = value.strip()
    if not HEX_COLOR_RE.match(cleaned):
        return None
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    return cleaned.upper()


def get_default_theme(name: str = "Royal Purple") -> dict[str, Any]:
    base = PREDEFINED_THEMES.get(name, PREDEFINED_THEMES["Royal Purple"])
    return copy.deepcopy(base)