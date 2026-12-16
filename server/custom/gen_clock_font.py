"""Generate LVF1 binary glyph pack for Lev Neo partial clock updates."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from paperwhite_weather.fonts import load_font

CHARS = "0123456789: APM"
HEIGHT = 86


def build_font_bin(out_path: Path) -> None:
    font = load_font("display", 92)
    dummy = Image.new("L", (1, 1), 255)
    ddraw = ImageDraw.Draw(dummy)
    ref_top = ddraw.textbbox((0, 0), "0123456789:", font=font)[1]
    y_off = 4 - ref_top

    glyphs: list[tuple[int, int, int, bytes]] = []
    for ch in CHARS:
        adv = max(1, round(ddraw.textlength(ch, font=font)))
        bb = ddraw.textbbox((0, y_off), ch, font=font)
        w = max(1, adv, bb[2] + 1)
        img = Image.new("L", (w, HEIGHT), 255)
        draw = ImageDraw.Draw(img)
        draw.text((0, y_off), ch, fill=0, font=font)
        glyphs.append((ord(ch), w, adv, img.tobytes()))

    table_size = len(glyphs) * 8
    offset = 8 + table_size
    header = struct.pack("<4sHH", b"LVF1", HEIGHT, len(glyphs))

    table_bytes = bytearray()
    pixel_bytes = bytearray()
    for code, w, adv, data in glyphs:
        table_bytes.extend(struct.pack("<BBHI", code, w, adv, offset))
        pixel_bytes.extend(data)
        offset += len(data)

    out_path.write_bytes(header + table_bytes + pixel_bytes)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/clock-font.bin")
    build_font_bin(out)
    print(f"Wrote {out} ({out.stat().st_size} bytes)", file=sys.stderr)


if __name__ == "__main__":
    main()
