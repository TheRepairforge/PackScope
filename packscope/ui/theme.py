"""Colors and helpers for the UI — a swappable palette (dark default, light option).

All colour names are module globals set by ``apply(mode)``. UI code reads
``theme.X`` at widget-creation time, so switching mode + rebuilding the screens
re-themes everything. The verdict/cell helpers read the current globals at call
time, so they follow the active palette too.
"""

from __future__ import annotations

from ..core.verdict import Verdict

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"

# Segoe UI has no CJK: Tk would fall back glyph by glyph to whatever font it finds, and Han
# characters then take another language's forms (a Japanese font for Chinese text). So a CJK
# language names its own Windows UI font. Elsewhere the system fallback already picks by locale.
_UI_FAMILY = {"ja": "Yu Gothic UI", "ko": "Malgun Gothic", "zh": "Microsoft YaHei UI",
              "zh_tw": "Microsoft JhengHei UI"}


def set_language(lang: str) -> None:
    """Point FONT_FAMILY at the UI font for ``lang`` (Windows only; Segoe UI otherwise)."""
    global FONT_FAMILY
    import sys
    FONT_FAMILY = _UI_FAMILY.get(lang, "Segoe UI") if sys.platform == "win32" else "Segoe UI"

# Four deliberate surface levels: page < sidebar < card < inner section.
_DARK = dict(
    BG="#0B1017", SIDEBAR="#111A24", PANEL="#151E29", PANEL2="#1B2735",
    RAISED="#243240", BORDER="#223040", BORDER2="#2E3E50",
    TEXT="#F1F5F9", MUTED="#8A9AAF", DIM="#5C6675",
    ACCENT="#22C7E8", ACCENT_HOVER="#45D6F2", ACCENT_DIM="#115A6B", ACCENT_INK="#04202A",
    MAKITA_TEAL="#00A99D",
    GREEN="#2AC27E", GREEN_BG="#10251C", AMBER="#F2B84B", AMBER_BG="#251E10",
    ORANGE="#F26622", ORANGE_BG="#25160E", RED="#F05D5E", RED_BG="#251314",
)
_LIGHT = dict(
    BG="#EEF1F4", SIDEBAR="#E3E8EE", PANEL="#FFFFFF", PANEL2="#E4EAF1",
    RAISED="#D5DEE8", BORDER="#D3DAE2", BORDER2="#B7C1CC",
    TEXT="#1C2733", MUTED="#556172", DIM="#7E8B99",
    ACCENT="#0E9AB8", ACCENT_HOVER="#12AACB", ACCENT_DIM="#5FB8CC", ACCENT_INK="#FFFFFF",
    MAKITA_TEAL="#00897E",
    GREEN="#1A8F5A", GREEN_BG="#E6F5EC", AMBER="#B9860C", AMBER_BG="#F7F0DC",
    ORANGE="#D1561A", ORANGE_BG="#FBEADF", RED="#C23B3B", RED_BG="#FBE9E9",
)
_PALETTES = {"dark": _DARK, "light": _LIGHT}
mode = "dark"
accent_override = None      # (dark_hex, light_hex) set by the connected gamme, or None


def _blend(h1: str, h2: str, f: float) -> str:
    a = [int(h1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(h2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))


def _luma(h: str) -> float:
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b


def _apply_accent() -> None:
    if not accent_override:
        return
    base = accent_override[0 if mode == "dark" else 1]
    g = globals()
    g["ACCENT"] = base
    g["ACCENT_HOVER"] = _blend(base, "#FFFFFF", 0.18)
    g["ACCENT_DIM"] = _blend(base, g["BG"], 0.55)
    g["ACCENT_INK"] = "#04130C" if _luma(base) > 140 else "#FFFFFF"
    g["MAKITA_TEAL"] = base          # the sidebar logo tint follows the brand accent


def apply(new_mode: str) -> None:
    """Set the active palette. UI must be rebuilt afterwards to take effect."""
    global mode
    mode = new_mode if new_mode in _PALETTES else "dark"
    globals().update(_PALETTES[mode])
    _apply_accent()


def set_accent(pair) -> None:
    """Brand accent as (dark_hex, light_hex), or None for PackScope's own. Rebuild after."""
    global accent_override
    accent_override = pair
    apply(mode)


apply("dark")   # default


def verdict_color(v: Verdict) -> str:
    return {Verdict.HEALTHY: GREEN, Verdict.REPAIRABLE: AMBER,
            Verdict.SUSPECT: ORANGE, Verdict.REAL_FAULT: RED}.get(v, DIM)


def verdict_bg(v: Verdict) -> str:
    return {Verdict.HEALTHY: GREEN_BG, Verdict.REPAIRABLE: AMBER_BG,
            Verdict.SUSPECT: ORANGE_BG, Verdict.REAL_FAULT: RED_BG}.get(v, PANEL2)


def kind_color(kind: str) -> str:
    """Semantic colour key -> palette colour (read at call time, follows light/dark)."""
    return {"green": GREEN, "amber": AMBER, "orange": ORANGE, "red": RED,
            "accent": ACCENT, "muted": MUTED, "text": TEXT, "dim": DIM}.get(kind, MUTED)


def kind_bg(kind: str) -> str:
    return {"green": GREEN_BG, "amber": AMBER_BG, "orange": ORANGE_BG, "red": RED_BG,
            "accent": ACCENT_DIM}.get(kind, PANEL2)
