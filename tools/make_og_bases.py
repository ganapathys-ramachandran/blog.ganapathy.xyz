#!/usr/bin/env python3
"""Generate the 1200x630 base images for link-preview cards (stdlib only).

    python3 tools/make_og_bases.py assets/og

Each base is the dark page background with a section-colored bar on the left and top.
Hugo draws the post title and byline on top at build time (layouts/_partials/og-image.html).
"""
import struct, sys, zlib
from pathlib import Path

W, H = 1200, 630
BG = (20, 21, 23)
RULE = (44, 46, 49)
COLORS = {"default": (138, 180, 248), "stack-traces": (251, 146, 60), "learnings": (138, 180, 248), "experiments": (95, 211, 154)}


def png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + r for r in rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def base(color: tuple[int, int, int]) -> bytes:
    rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            if y < 12 or x < 24:
                px = color
            elif y == H - 110:
                px = RULE
            else:
                px = BG
            row += bytes(px)
        rows.append(bytes(row))
    return png(W, H, rows)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "assets/og")
    out.mkdir(parents=True, exist_ok=True)
    for name, color in COLORS.items():
        (out / f"{name}.png").write_bytes(base(color))
        print("wrote", out / f"{name}.png")
