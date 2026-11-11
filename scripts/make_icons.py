"""Draw the app icons (PNG) with Pillow: teal rounded tile, white clipboard, pulse line. Run once; outputs are committed."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "docs" / "icons"
TEAL_TOP, TEAL_BOTTOM = (20, 140, 130), (11, 94, 88)


def draw(size: int, maskable: bool = False, rounded: bool = True) -> Image.Image:
    s = 4 * size  # supersample for smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    for y in range(s):
        t = y / (s - 1)
        gd.line([(0, y), (s, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(TEAL_TOP, TEAL_BOTTOM)) + (255,))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22) if rounded else 0, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    k = 0.72 if maskable else 1.0  # keep the glyph inside the maskable safe zone
    c = s / 2
    u = lambda v: c + (v - 0.5) * s * k  # map 0..1 glyph space to pixels
    w = max(2, int(s * 0.045 * k))
    d.rounded_rectangle([u(0.24), u(0.20), u(0.76), u(0.84)], radius=int(s * 0.07 * k), fill=(255, 255, 255, 255))
    d.rounded_rectangle([u(0.37), u(0.13), u(0.63), u(0.27)], radius=int(s * 0.04 * k), fill=(232, 246, 244, 255),
                        outline=TEAL_BOTTOM + (255,), width=max(2, int(s * 0.018 * k)))
    pts = [(0.30, 0.56), (0.41, 0.56), (0.46, 0.44), (0.53, 0.68), (0.58, 0.52), (0.70, 0.52)]
    d.line([(u(x), u(y)) for x, y in pts], fill=TEAL_BOTTOM + (255,), width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):
        r = w / 2
        d.ellipse([u(x) - r, u(y) - r, u(x) + r, u(y) + r], fill=TEAL_BOTTOM + (255,))
    d.rounded_rectangle([u(0.32), u(0.73), u(0.58), u(0.765)], radius=int(s * 0.01), fill=(180, 214, 210, 255))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192).save(OUT / "icon-192.png")
    draw(512).save(OUT / "icon-512.png")
    draw(512, maskable=True, rounded=False).save(OUT / "icon-maskable-512.png")
    draw(180, rounded=False).convert("RGB").save(OUT / "apple-touch-icon.png")  # iOS rounds corners itself
    draw(32).save(OUT / "favicon-32.png")
    print(f"[icons] wrote {len(list(OUT.glob('*.png')))} icons to {OUT}")


if __name__ == "__main__":
    main()
