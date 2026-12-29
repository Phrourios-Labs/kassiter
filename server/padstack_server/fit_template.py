"""True-scale board drawing: an instant preview and a paper fit check.

The page versions print at 100% scale, so a person can lay a real Uno on the
paper and compare holes, headers and connectors before ordering anything.
"""

from __future__ import annotations

from html import escape
from typing import Any

from .geometry import UNO_R3

PAGES_MM: dict[str, tuple[float, float]] = {
    "letter": (215.9, 279.4),
    "a4": (210.0, 297.0),
}
VIEWS = ("board", *PAGES_MM)

_PRINT = {
    "bg": "#ffffff", "board": "#ffffff", "line": "#111111", "ink": "#111111",
    "muted": "#555555", "pad": "#111111", "hole": "#ffffff", "part": "#777777",
}
_SCREEN = {
    "bg": "#0b0f0e", "board": "#1f6b4a", "line": "#6fc49a", "ink": "#eae6da",
    "muted": "#a9b8b0", "pad": "#e8aa6f", "hole": "#0b0f0e", "part": "#eae6da",
}
_PART_SIZE_MM = {"resistor": (5.0, 3.0), "led": (5.0, 5.0), "button": (6.5, 6.5)}


def _n(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _text(
    x: float, y: float, label: str, size: float, fill: str,
    anchor: str = "middle", rotate: float | None = None,
) -> str:
    turn = f' transform="rotate({_n(rotate)} {_n(x)} {_n(y)})"' if rotate is not None else ""
    return (
        f'<text x="{_n(x)}" y="{_n(y)}" font-size="{_n(size)}" fill="{fill}" '
        f'text-anchor="{anchor}" dominant-baseline="central"{turn}>{escape(label)}</text>'
    )


def _board(spec: dict[str, Any], color: dict[str, str]) -> list[str]:
    """Draw the board around 0,0. SVG y points down, so board y is negated."""
    width = float(spec["width_mm"])
    height = float(spec["height_mm"])
    out = [
        f'<rect x="{_n(-width / 2)}" y="{_n(-height / 2)}" width="{_n(width)}" '
        f'height="{_n(height)}" rx="0.6" fill="{color["board"]}" '
        f'stroke="{color["line"]}" stroke-width="0.25"/>'
    ]
    outline = " ".join(f"{_n(x)},{_n(-y)}" for x, y in UNO_R3["outline"])
    out.append(
        f'<polygon class="uno-outline" points="{outline}" fill="none" '
        f'stroke="{color["muted"]}" stroke-width="0.2" stroke-dasharray="1 0.8"/>'
    )
    for name, label in (("usb", "USB"), ("power", "DC")):
        body = UNO_R3["connectors"][name]
        x_min, x_max = body["x_min_mm"], body["x_max_mm"]
        out.append(
            f'<rect class="connector" x="{_n(x_min)}" '
            f'y="{_n(-body["y_mm"] - body["width_mm"] / 2)}" width="{_n(x_max - x_min)}" '
            f'height="{_n(body["width_mm"])}" fill="none" stroke="{color["muted"]}" '
            f'stroke-width="0.25" stroke-dasharray="1.4 0.8"/>'
        )
        board_edge = max(x_min, -width / 2)
        out.append(_text((board_edge + x_max) / 2, -body["y_mm"], label, 2.2, color["muted"]))
    for hole in spec["mounting_holes"]:
        x, y, r = hole["x_mm"], -hole["y_mm"], hole["diameter_mm"] / 2
        out.append(
            f'<circle class="hole" cx="{_n(x)}" cy="{_n(y)}" r="{_n(r)}" '
            f'fill="{color["hole"]}" stroke="{color["line"]}" stroke-width="0.25"/>'
        )
        out.append(
            f'<path d="M{_n(x - r - 0.8)} {_n(y)}H{_n(x + r + 0.8)}'
            f'M{_n(x)} {_n(y - r - 0.8)}V{_n(y + r + 0.8)}" '
            f'stroke="{color["line"]}" stroke-width="0.12"/>'
        )
    for part in spec["parts"]:
        w, h = _PART_SIZE_MM.get(part["kind"], (5.0, 5.0))
        x, y = part["x_mm"], -part["y_mm"]
        out.append(
            f'<rect class="part" x="{_n(x - w / 2)}" y="{_n(y - h / 2)}" width="{_n(w)}" '
            f'height="{_n(h)}" rx="0.5" fill="none" stroke="{color["part"]}" stroke-width="0.25"/>'
        )
        out.append(_text(x, y, str(part["ref"])[:8], 1.7, color["ink"]))
    for header in spec["headers"]:
        for pin in header["pins"]:
            x, y = pin["x_mm"], -pin["y_mm"]
            if pin["pin"] == 1:
                out.append(
                    f'<rect class="pin" x="{_n(x - 0.8)}" y="{_n(y - 0.8)}" width="1.6" '
                    f'height="1.6" fill="{color["pad"]}"/>'
                )
            else:
                out.append(
                    f'<circle class="pin" cx="{_n(x)}" cy="{_n(y)}" r="0.8" fill="{color["pad"]}"/>'
                )
            top = y < 0
            out.append(
                _text(
                    x, y + (1.5 if top else -1.5), pin["name"], 1.35, color["ink"],
                    anchor="start", rotate=90 if top else -90,
                )
            )
    return out


def render_fit_template(spec: dict[str, Any], view: str = "board") -> str:
    """Return an SVG in millimetres: a cropped board view or a printable page."""
    if view not in VIEWS:
        raise ValueError(f"Unknown view {view!r}. Use one of: {', '.join(VIEWS)}.")
    font = 'font-family="ui-monospace, Menlo, Consolas, monospace"'
    if view == "board":
        color = _SCREEN
        left, top, width, height = -43.0, -29.5, 80.0, 59.0
        body = _board(spec, color)
    else:
        color = _PRINT
        left, top = 0.0, 0.0
        width, height = PAGES_MM[view]
        cx, cy = width / 2, 116.0
        name = str(spec.get("project", {}).get("name") or "Padstack")[:48]
        body = [
            _text(20, 20, f"{name}: fit check", 5, color["ink"], "start"),
            _text(20, 28, "Print at 100% (Actual size). Turn off Fit to page.", 3.4, color["ink"], "start"),
            _text(20, 48, "1. Measure this bar. It must be exactly 50 mm long.", 3.4, color["ink"], "start"),
            f'<path class="scale-bar" d="M20 55H70M20 53V57M70 53V57" stroke="{color["ink"]}" stroke-width="0.3" fill="none"/>',
            _text(45, 60, "50 mm", 3, color["ink"]),
            _text(20, 68, "2. Cut out the drawing and lay it on top of your board, USB on the left.", 3.4, color["ink"], "start"),
            _text(20, 74, "3. Push a pin through the corner pads. It must go into the headers.", 3.4, color["ink"], "start"),
            f'<g transform="translate({_n(cx)} {_n(cy)})">',
            *_board(spec, color),
            "</g>",
            _text(20, 154, "Dashed line: Uno outline and sockets. Solid line: shield outline.", 3, color["muted"], "start"),
            _text(20, 160, "Square pad: pin 1 of each header.", 3, color["muted"], "start"),
            _text(20, 166, "A match checks position only. It does not check the circuit or part heights.", 3, color["muted"], "start"),
        ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_n(width)}mm" height="{_n(height)}mm" '
        f'viewBox="{_n(left)} {_n(top)} {_n(width)} {_n(height)}" {font}>'
        f'<rect x="{_n(left)}" y="{_n(top)}" width="{_n(width)}" height="{_n(height)}" fill="{color["bg"]}"/>'
        + "".join(body)
        + "</svg>\n"
    )
