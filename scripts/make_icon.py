"""Draws the brand images in custom_components/vitocal_optolink/brand/ (needs Pillow).

    python scripts/make_icon.py

Outdoor unit of a heat pump: housing with fan on the left, heat waves on the right.
Own drawing, no manufacturer logo.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "custom_components" / "vitocal_optolink" / "brand"
SS = 4  # supersampling


def draw(size: int, dark: bool) -> Image.Image:
    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 256  # design grid 256 x 256

    housing = (62, 74, 89) if not dark else (205, 214, 224)
    grille = (255, 255, 255) if not dark else (36, 44, 54)
    blade = housing
    heat = (242, 110, 34)

    # housing
    d.rounded_rectangle([8 * u, 40 * u, 248 * u, 216 * u], radius=26 * u, fill=housing)
    # fan
    cx, cy, r = 90 * u, 128 * u, 60 * u
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=grille)
    for k in range(3):
        a = math.radians(k * 120 - 90)
        pts = []
        for t in range(0, 61, 4):
            ang = a + math.radians(t)
            rad = (11 + 42 * t / 60) * u
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        for t in range(60, -1, -4):
            ang = a + math.radians(t) + math.radians(34 * t / 60)
            rad = (11 + 42 * t / 60) * u
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        d.polygon(pts, fill=blade)
    hub = 13 * u
    d.ellipse([cx - hub, cy - hub, cx + hub, cy + hub], fill=blade)
    # heat waves
    for x0 in (184, 214):
        pts = [((x0 + 9 * math.sin((y - 70) / 58 * 2 * math.pi)) * u, y * u) for y in range(70, 187, 2)]
        d.line(pts, fill=heat, width=int(13 * u), joint="curve")
        for px, py in (pts[0], pts[-1]):
            w = 6.5 * u
            d.ellipse([px - w, py - w, px + w, py + w], fill=heat)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for dark in (False, True):
        prefix = "dark_" if dark else ""
        draw(256, dark).save(OUT / f"{prefix}icon.png", optimize=True)
        draw(512, dark).save(OUT / f"{prefix}icon@2x.png", optimize=True)
    print("written:", *sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
