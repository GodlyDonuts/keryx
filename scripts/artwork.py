"""Draw the README artwork.

A keryx was the herald of ancient Greece, so the visuals borrow from his world: the herald's
staff, inscription lettering, a Greek key border, and the terracotta and ink of painted pottery.
Lettering that carries the identity is drawn as paths because images cannot load web fonts.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from html import escape
from pathlib import Path

from .files import write_text


@dataclass(frozen=True)
class Theme:
    name: str
    ground: str
    edge: str
    ink: str
    muted: str
    clay: str
    on_clay: str


THEMES = (
    Theme("light", "#F7EEDF", "#E2D2B8", "#231A15", "#6B5A4C", "#B4472A", "#FFF8EC"),
    Theme("dark", "#1D1613", "#43332A", "#F6EBDA", "#BCA893", "#E2734F", "#1D1613"),
)
_SERIF = "'Iowan Old Style','Palatino Linotype',Palatino,'Book Antiqua',Georgia,serif"
_SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"

# Straight-stroke capitals on a 60 by 90 grid, like letters cut in stone.
_LETTERS = {
    "K": ("M7 0V90M58 0L7 50M25 34L60 90", 72),
    "E": ("M52 7H7V83H52M7 45H44", 66),
    "R": ("M7 90V7H36L50 18V34L36 45H7M28 45L54 90", 68),
    "Y": ("M0 0L30 44L60 0M30 44V90", 72),
    "X": ("M2 0L56 90M56 0L2 90", 60),
}
_ICONS = {
    "software": "M9 7L3 14L9 21M19 7L25 14L19 21M16 4L12 24",
    "data-ai": "M4 24V14M11 24V6M18 24V11M25 24V3",
    "hardware": "M8 8H20V20H8ZM12 12H16V16H12ZM11 8V3M17 8V3M11 25V20M17 25V20M8 11H3M8 17H3"
    "M25 11H20M25 17H20",
    "engineering": "M14 3V7M14 7L5 25M14 7L23 25M8 19Q14 23 20 19",
    "quant": "M3 22L10 13L16 18L25 5M18 5H25V12",
    "product": "M14 2L18 14L14 26L10 14ZM2 14H6M22 14H26",
    "other": "M11 3H17M12 3V11L4 25H24L16 11V3M8 18H20",
    "all": "M4 7H24M4 14H24M4 21H24",
}


def _svg(width: int, height: int, title: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img"><title>{escape(title)}</title>{body}</svg>\n'
    )


def _greek_key(x: int, y: int, width: int, color: str) -> str:
    unit = 28
    path = "".join(
        f"M{left} {y + 20}V{y}H{left + 21}V{y + 14}H{left + 8}V{y + 7}H{left + 14}"
        f"M{left} {y + 20}H{left + unit}"
        for left in range(x, x + width - unit + 1, unit)
    )
    return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="3"/>'


def _wordmark(x: int, y: int, color: str) -> str:
    parts = []
    for letter in "KERYX":
        path, advance = _LETTERS[letter]
        parts.append(f'<path transform="translate({x} {y})" d="{path}"/>')
        x += advance + 20
    return (
        f'<g fill="none" stroke="{color}" stroke-width="14" stroke-linejoin="miter">'
        f"{''.join(parts)}</g>"
    )


def _herald_staff(x: int, y: int, theme: Theme) -> str:
    """The kerykeion: a staff whose two snakes meet in an open figure eight, mid-announcement."""

    calls = "".join(
        f'<path class="call" style="animation-delay:{index * 0.35:.2f}s" '
        f'd="M{-radius * 0.82:.0f} {-radius * 0.57:.0f}A{radius} {radius} 0 0 0 '
        f"{-radius * 0.82:.0f} {radius * 0.57:.0f}M{radius * 0.82:.0f} {-radius * 0.57:.0f}"
        f'A{radius} {radius} 0 0 1 {radius * 0.82:.0f} {radius * 0.57:.0f}"/>'
        for index, radius in enumerate((62, 84, 106))
    )
    return (
        "<style>.call{animation:call 4.2s ease-in-out infinite}"
        "@keyframes call{0%,60%,100%{opacity:1}30%{opacity:.25}}"
        "@media (prefers-reduced-motion:reduce){.call{animation:none}}</style>"
        f'<g transform="translate({x} {y})" fill="none" stroke-linecap="butt">'
        f'<g stroke="{theme.clay}" stroke-width="5">{calls}</g>'
        f'<g stroke="{theme.ink}" stroke-width="9"><circle r="24"/>'
        '<path d="M0 -24C-46 -34 -42 -72 -16 -80C-4 -84 -10 -98 -26 -94'
        'M0 -24C46 -34 42 -72 16 -80C4 -84 10 -98 26 -94M0 24V160"/></g></g>'
    )


def _hero(theme: Theme, internships: int, new_grad: int) -> str:
    stats = "".join(
        f'<text x="{x}" y="232" font-family="{_SERIF}" font-size="46" font-weight="700" '
        f'fill="{theme.clay}">{count:,}</text>'
        f'<text x="{x}" y="260" font-family="{_SANS}" font-size="19" fill="{theme.muted}">'
        f"{label}</text>"
        for x, count, label in (
            (52, internships, "open internships"),
            (262, new_grad, "new-grad roles"),
        )
    )
    return _svg(
        840,
        330,
        "Keryx",
        f'<defs><clipPath id="c"><rect width="840" height="330" rx="10"/></clipPath></defs>'
        f'<g clip-path="url(#c)"><rect width="840" height="330" fill="{theme.ground}"/>'
        f"{_herald_staff(672, 136, theme)}"
        f'<rect y="286" width="840" height="44" fill="{theme.clay}"/>'
        f"{_greek_key(0, 298, 840, theme.on_clay)}</g>"
        f"{_wordmark(56, 62, theme.ink)}{stats}",
    )


def _card(theme: Theme, slug: str, label: str, count: int) -> str:
    return _svg(
        200,
        112,
        f"{label}: {count:,} roles",
        f'<rect x=".75" y=".75" width="198.5" height="110.5" rx="8" fill="{theme.ground}" '
        f'stroke="{theme.edge}" stroke-width="1.5"/>'
        f'<path transform="translate(154 18)" d="{_ICONS[slug]}" fill="none" '
        f'stroke="{theme.clay}" stroke-width="2.5"/>'
        f'<text x="18" y="50" font-family="{_SERIF}" font-size="36" font-weight="700" '
        f'fill="{theme.ink}">{count:,}</text>'
        f'<text x="18" y="88" font-family="{_SANS}" font-size="15" font-weight="600" '
        f'fill="{theme.muted}">{escape(label)}</text>',
    )


def _button(theme: Theme, label: str, *, solid: bool) -> str:
    fill, text = (theme.clay, theme.on_clay) if solid else ("none", theme.clay)
    return _svg(
        76,
        28,
        label,
        f'<rect x="1" y="1" width="74" height="26" rx="5" fill="{fill}" '
        f'stroke="{theme.clay}" stroke-width="1.5"/>'
        f'<text x="38" y="18.5" text-anchor="middle" font-family="{_SANS}" font-size="13" '
        f'font-weight="600" fill="{text}">{label}</text>',
    )


def picture(name: str, alt: str, *, width: str) -> str:
    """Reference both versions so GitHub follows the reader's theme."""

    return (
        f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">'
        f'<img src="assets/{name}-light.svg" width="{width}" alt="{escape(alt)}"></picture>'
    )


def write_artwork(
    directory: Path,
    *,
    internships: int,
    new_grad: int,
    cards: Mapping[str, tuple[str, int]],
) -> None:
    for theme in THEMES:
        images = {
            "hero": _hero(theme, internships, new_grad),
            "divider": _svg(840, 24, "", _greek_key(0, 2, 840, theme.edge)),
            "apply": _button(theme, "Apply", solid=True),
            "view": _button(theme, "View", solid=False),
        }
        for slug, (label, count) in cards.items():
            images[f"field-{slug}"] = _card(theme, slug, label, count)
        for name, content in images.items():
            write_text(directory / f"{name}-{theme.name}.svg", content)
