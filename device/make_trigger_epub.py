#!/usr/bin/env python3
"""Generate Weather Display.epub trigger book for the Lev Neo / Bookeen library."""

import io
import sys
import zipfile
from PIL import Image, ImageDraw, ImageFont


def make_epub(out_path: str = "Weather Display.epub", subtitle: str = "Tap to open weather mode") -> None:
    img = Image.new("L", (600, 800), 255)
    d = ImageDraw.Draw(img)
    d.rectangle([28, 28, 572, 772], outline=40, width=3)
    d.ellipse([235, 160, 325, 250], outline=0, width=4)
    d.rounded_rectangle([240, 220, 390, 290], radius=30, fill=245, outline=0, width=4)

    font = ImageFont.load_default()
    for text, y, fill in [
        ("Weather Display", 360, 0),
        (subtitle, 430, 80),
        ("Home button to return", 675, 120),
    ]:
        bb = d.textbbox((0, 0), text, font=font)
        d.text(((600 - (bb[2] - bb[0])) // 2, y), text, fill=fill, font=font)

    png_buf = io.BytesIO()
    img.save(png_buf, format="PNG", optimize=True)

    with zipfile.ZipFile(out_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0" encoding="UTF-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", '<?xml version="1.0" encoding="UTF-8"?><package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="2.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Weather Display</dc:title><dc:creator>Weather Dashboard</dc:creator><dc:language>en</dc:language><dc:identifier id="uid">lev-neo-weather-001</dc:identifier><meta name="cover" content="cover-img"/></metadata><manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/><item id="cover-img" href="cover.png" media-type="image/png"/></manifest><spine toc="ncx"><itemref idref="cover"/></spine><guide><reference type="cover" title="Cover" href="cover.xhtml"/></guide></package>')
        z.writestr("OEBPS/toc.ncx", '<?xml version="1.0" encoding="UTF-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="lev-neo-weather-001"/></head><docTitle><text>Weather Display</text></docTitle><navMap><navPoint id="p1" playOrder="1"><navLabel><text>Weather Display</text></navLabel><content src="cover.xhtml"/></navPoint></navMap></ncx>')
        z.writestr("OEBPS/cover.xhtml", '<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>Weather Display</title></head><body style="text-align:center;margin:0;padding:0;"><img src="cover.png" alt="Weather Display" style="max-width:100%;max-height:100%;"/></body></html>')
        z.writestr("OEBPS/cover.png", png_buf.getvalue())


if __name__ == "__main__":
    make_epub(sys.argv[1] if len(sys.argv) > 1 else "Weather Display.epub")
