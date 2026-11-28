"""Иконка OrionDrivers: созвездие Ориона.

Каждый размер рисуется отдельно, а все штрихи задаются в пикселях итоговой
иконки — поэтому в 16×16 и 32×32 созвездие остаётся читаемым.
"""

from __future__ import annotations

import io
import random
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "app" / "assets"
DOCS = ROOT / "docs"
ASSETS.mkdir(parents=True, exist_ok=True)
DOCS.mkdir(parents=True, exist_ok=True)

STARS = {
    "meissa": (0.50, 0.09),
    "betelgeuse": (0.23, 0.30),
    "bellatrix": (0.77, 0.29),
    "alnitak": (0.39, 0.54),
    "alnilam": (0.51, 0.51),
    "mintaka": (0.63, 0.48),
    "saiph": (0.32, 0.87),
    "rigel": (0.72, 0.85),
}
LINES = [
    ("meissa", "betelgeuse"), ("meissa", "bellatrix"),
    ("betelgeuse", "alnitak"), ("bellatrix", "mintaka"),
    ("alnitak", "alnilam"), ("alnilam", "mintaka"),
    ("alnitak", "saiph"), ("mintaka", "rigel"),
]
WEIGHT = {"meissa": 0.8, "betelgeuse": 1.7, "bellatrix": 1.15,
          "alnitak": 1.4, "alnilam": 1.55, "mintaka": 1.3,
          "saiph": 1.0, "rigel": 1.8}
COLOR = {"betelgeuse": (255, 190, 150), "rigel": (198, 226, 255)}
MARGIN = 0.10


def render_micro(out: int) -> Image.Image:
    """16–24 px: только пояс Ориона в кольце — иначе созвездие превращается в кашу."""
    ss = 8
    S = out * ss
    unit = float(ss)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    top, bottom = (10, 14, 34), (30, 42, 104)
    for y in range(S):
        t = y / (S - 1)
        draw.line([(0, y), (S, y)],
                  fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))

    pad = 0.05 * S
    draw.ellipse([pad, pad, S - pad, S - pad], outline=(125, 211, 252, 150),
                 width=max(1, round(0.9 * unit)))

    y = 0.52 * S
    xs = [0.26 * S, 0.50 * S, 0.74 * S]
    draw.line([(xs[0], y), (xs[2], y)], fill=(206, 238, 255, 235), width=max(1, round(0.9 * unit)))
    for i, x in enumerate(xs):
        r = (1.55 if i == 1 else 1.3) * unit
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(0.22 * S), fill=255)
    result = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    result.paste(img, (0, 0), mask)
    return result.resize((out, out), Image.LANCZOS)


def render(out: int) -> Image.Image:
    if out <= 24:
        return render_micro(out)
    detail = out >= 48
    ss = 4 if out <= 64 else 2
    S = out * ss
    unit = float(ss)  # пикселей холста на пиксель иконки

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    top, bottom = (8, 11, 28), (26, 36, 92)
    for y in range(S):
        t = y / (S - 1)
        draw.line([(0, y), (S, y)],
                  fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))

    if detail:
        neb = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        nd = ImageDraw.Draw(neb)
        nd.ellipse([0.06 * S, 0.10 * S, 0.62 * S, 0.68 * S], fill=(56, 120, 255, 44))
        nd.ellipse([0.40 * S, 0.36 * S, 0.96 * S, 0.94 * S], fill=(147, 51, 234, 36))
        img = Image.alpha_composite(img, neb.filter(ImageFilter.GaussianBlur(S * 0.10)))
        draw = ImageDraw.Draw(img)

        random.seed(7)
        dust = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        dd = ImageDraw.Draw(dust)
        for _ in range(120):
            x, y = random.uniform(0, S), random.uniform(0, S)
            r = random.choice([0.5, 0.7, 0.9, 1.1]) * unit
            dd.ellipse([x - r, y - r, x + r, y + r],
                       fill=(255, 255, 255, random.randint(18, 62)))
        img = Image.alpha_composite(img, dust)
        draw = ImageDraw.Draw(img)

    def pos(name: str):
        x, y = STARS[name]
        m = MARGIN * S
        return m + x * (S - 2 * m), m + y * (S - 2 * m)

    line_px = 2.0 if out >= 128 else (1.6 if out >= 48 else 1.0)
    star_px = 2.7 if out >= 128 else (2.1 if out >= 48 else 1.35)
    line_w = max(1, round(line_px * unit))
    ring_w = max(1, round(max(1.0, out * 0.010) * unit))

    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    pad = 0.055 * S
    rd.ellipse([pad, pad, S - pad, S - pad], outline=(125, 211, 252, 100), width=ring_w)
    img = Image.alpha_composite(img, ring.filter(ImageFilter.GaussianBlur(unit)))
    draw = ImageDraw.Draw(img)

    if detail:
        glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for a, b in LINES:
            gd.line([pos(a), pos(b)], fill=(125, 211, 252, 185), width=line_w * 3)
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(2.4 * unit)))
        draw = ImageDraw.Draw(img)

    for a, b in LINES:
        draw.line([pos(a), pos(b)], fill=(206, 238, 255, 245), width=line_w)

    if detail:
        halo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        hd = ImageDraw.Draw(halo)
        for name in STARS:
            x, y = pos(name)
            r = WEIGHT[name] * 3.4 * unit
            hd.ellipse([x - r, y - r, x + r, y + r], fill=COLOR.get(name, (255,) * 3) + (110,))
        img = Image.alpha_composite(img, halo.filter(ImageFilter.GaussianBlur(2.8 * unit)))
        draw = ImageDraw.Draw(img)

    for name in STARS:
        x, y = pos(name)
        r = WEIGHT[name] * star_px * unit
        draw.ellipse([x - r, y - r, x + r, y + r], fill=COLOR.get(name, (255, 255, 255)) + (255,))

    if detail:
        for name in ("betelgeuse", "rigel", "alnilam"):
            x, y = pos(name)
            tone = COLOR.get(name, (255, 255, 255))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                draw.line([(x, y), (x + dx * WEIGHT[name] * 6.0 * unit,
                                    y + dy * WEIGHT[name] * 6.0 * unit)],
                          fill=tone + (100,), width=max(1, round(0.8 * unit)))

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(0.22 * S), fill=255)
    result = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    result.paste(img, (0, 0), mask)
    return result.resize((out, out), Image.LANCZOS)


def save_ico(path: Path, images: list[Image.Image]) -> None:
    """ICO с PNG-сжатием внутри (Windows Vista и новее)."""
    pngs = []
    for image in images:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        pngs.append(buffer.getvalue())

    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for image, png in zip(images, pngs):
        side = image.width if image.width < 256 else 0
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    path.write_bytes(header + entries + blobs)


def main() -> None:
    big = render(256)
    big.save(DOCS / "icon.png")
    big.save(ASSETS / "app_256.png")
    save_ico(ASSETS / "app.ico", [render(s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print("готово:", ASSETS / "app.ico")


if __name__ == "__main__":
    main()
