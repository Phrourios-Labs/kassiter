"""Generate the Padstack PWA icons.

Run from anywhere: python3 tools/make_icons.py
Keeps one vector-ish source of truth in code; no external assets.
PNG icons are opaque and full-bleed so iOS and Android never add a black backing,
with the mark scaled inside the maskable safe zone (a circle of radius 40%).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public" / "icons"
MASTER = 1024
SIZES = (512, 192, 180)
MASKABLE_SIZES = (512, 192)

# Mark bounds in the 512 grid reach 188 px from center; the maskable safe circle
# is 205 px in that grid. Regular icons keep the mark at 0.86, maskable at 0.72.
REGULAR_SCALE = 0.86
MASKABLE_SCALE = 0.72


def lerp(a: int, b: int, t: float) -> int:
    return round(a + (b - a) * t)


def vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(image)
    for y in range(size):
        color = tuple(lerp(top[i], bottom[i], y / (size - 1)) for i in range(3)) + (255,)
        draw.line([(0, y), (size, y)], fill=color)
    return image


def draw_mark(draw: ImageDraw.ImageDraw, size: int, scale: float) -> None:
    unit = size / 512 * scale
    center = size / 2

    def x(value: float) -> float:
        return center + (value - 256) * unit

    def y(value: float) -> float:
        return center + (value - 256) * unit

    draw.rounded_rectangle(
        [x(244), y(140), x(268), y(372)],
        radius=max(1, round(8 * unit)),
        fill=(184, 116, 63, 255),
    )
    pads = [
        (115, (232, 170, 111)),
        (221, (217, 138, 84)),
        (327, (196, 123, 71)),
    ]
    for top, color in pads:
        draw.rounded_rectangle(
            [x(131), y(top), x(381), y(top + 70)],
            radius=round(35 * unit),
            fill=color + (255,),
        )
        cy = y(top + 35)
        r = 18 * unit
        cx = x(256)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(11, 15, 14, 255))


def make_master(scale: float) -> Image.Image:
    canvas = vertical_gradient(MASTER, (22, 32, 28), (9, 14, 12))
    draw = ImageDraw.Draw(canvas)
    draw_mark(draw, MASTER, scale)
    return canvas


def save_icon(master: Image.Image, size: int, name: str) -> None:
    image = master.resize((size, size), Image.Resampling.LANCZOS)
    assert image.getchannel("A").getextrema() == (255, 255), f"{name} must be opaque"
    image.save(OUT / name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    regular = make_master(REGULAR_SCALE)
    maskable = make_master(MASKABLE_SCALE)
    names = []
    for size in SIZES:
        name = f"icon-{size}.png"
        save_icon(regular, size, name)
        names.append(name)
    for size in MASKABLE_SIZES:
        name = f"icon-maskable-{size}.png"
        save_icon(maskable, size, name)
        names.append(name)
    print("wrote", ", ".join(names), "to", OUT)


if __name__ == "__main__":
    main()
