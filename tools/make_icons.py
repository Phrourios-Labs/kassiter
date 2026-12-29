"""Generate the Padstack PWA icons.

Run from anywhere: python3 tools/make_icons.py
Keeps one vector-ish source of truth in code; no external assets.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public" / "icons"
MASTER = 1024
SIZES = (512, 192, 180)


def lerp(a: int, b: int, t: float) -> int:
    return round(a + (b - a) * t)


def vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(image)
    for y in range(size):
        color = tuple(lerp(top[i], bottom[i], y / (size - 1)) for i in range(3))
        draw.line([(0, y), (size, y)], fill=color)
    return image


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def make_master() -> Image.Image:
    s = MASTER
    background = vertical_gradient(s, (22, 32, 28), (9, 14, 12)).convert("RGBA")
    mask = rounded_mask(s, 112 * s // 512)
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    canvas.paste(background, (0, 0), mask)

    draw = ImageDraw.Draw(canvas)
    stroke = max(2, 4 * s // 512)
    draw.rounded_rectangle(
        [10 * s // 512, 10 * s // 512, s - 10 * s // 512, s - 10 * s // 512],
        radius=104 * s // 512,
        outline=(36, 49, 44, 255),
        width=stroke,
    )

    scale = s / 512
    draw.rounded_rectangle(
        [244 * scale, 140 * scale, 268 * scale, 372 * scale],
        radius=8 * scale,
        fill=(184, 116, 63, 255),
    )
    pads = [
        (115, "#e8aa6f"),
        (221, "#d98a54"),
        (327, "#c47b47"),
    ]
    for top, color in pads:
        top_px = round(top * scale)
        bottom_px = round((top + 70) * scale)
        draw.rounded_rectangle(
            [round(131 * scale), top_px, round(381 * scale), bottom_px],
            radius=round(35 * scale),
            fill=color,
        )
        cy = round((top + 35) * scale)
        r = round(18 * scale)
        cx = round(256 * scale)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(11, 15, 14, 255))

    return canvas


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    master = make_master()
    for size in SIZES:
        image = master.resize((size, size), Image.Resampling.LANCZOS)
        image.save(OUT / f"icon-{size}.png")
    print("wrote", ", ".join(f"icon-{size}.png" for size in SIZES), "to", OUT)


if __name__ == "__main__":
    main()
