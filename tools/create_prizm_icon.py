#!/usr/bin/env python3
"""Generate the Prizm Windows icon without image-processing dependencies."""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path


SIZE = 64
SUPERSAMPLE = 4
BACKGROUND = (15, 19, 32)
GRADIENT = ((99, 102, 241), (168, 85, 247), (236, 72, 153))


def inside_polygon(x: float, y: float, points: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    j = len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def color_at(x: float, y: float) -> tuple[int, int, int]:
    t = min(1.0, max(0.0, (x + y - 18.0) / 92.0))
    if t < 0.55:
        start, end, t = GRADIENT[0], GRADIENT[1], t / 0.55
    else:
        start, end, t = GRADIENT[1], GRADIENT[2], (t - 0.55) / 0.45
    return tuple(round(a + (b - a) * t) for a, b in zip(start, end))


def render_png() -> bytes:
    rows = bytearray()
    for y in range(SIZE):
        rows.append(0)
        for x in range(SIZE):
            samples = []
            for sy in range(SUPERSAMPLE):
                for sx in range(SUPERSAMPLE):
                    px = x + (sx + 0.5) / SUPERSAMPLE
                    py = y + (sy + 0.5) / SUPERSAMPLE
                    dx, dy = max(0.0, 12 - px, px - 52), max(0.0, 12 - py, py - 52)
                    if dx * dx + dy * dy > 12 * 12:
                        samples.append((*BACKGROUND, 0))
                        continue
                    rgb = color_at(px, py) if inside_polygon(px, py, ((32, 8), (54, 32), (32, 56), (10, 32))) else BACKGROUND
                    if inside_polygon(px, py, ((32, 16), (46, 32), (32, 48), (18, 32))):
                        alpha = 0.28
                        rgb = tuple(round(c * (1 - alpha) + b * alpha) for c, b in zip(rgb, BACKGROUND))
                    samples.append((*rgb, 255))
            rows.extend(round(sum(pixel[channel] for pixel in samples) / len(samples)) for channel in range(4))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: create_prizm_icon.py OUTPUT.ico|OUTPUT.png")
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    image = render_png()
    if output.suffix.lower() == ".png":
        output.write_bytes(image)
        return
    if output.suffix.lower() != ".ico":
        raise SystemExit("Output file must end in .ico or .png")
    directory = struct.pack("<BBBBHHII", SIZE, SIZE, 0, 0, 1, 32, len(image), 22)
    output.write_bytes(struct.pack("<HHH", 0, 1, 1) + directory + image)


if __name__ == "__main__":
    main()
