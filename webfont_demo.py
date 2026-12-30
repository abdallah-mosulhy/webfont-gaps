"""Generate small artificial fonts for testing character maps, never for display."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def make_font(path, chars):
    # All test characters map to a single rectangular placeholder.
    pen = TTGlyphPen(None)
    blank = pen.glyph()
    pen.moveTo((50, 0))
    pen.lineTo((50, 500))
    pen.lineTo((450, 500))
    pen.lineTo((450, 0))
    pen.closePath()
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "box"])
    builder.setupCharacterMap({ord(c): "box" for c in chars})
    builder.setupGlyf({".notdef": blank, "box": pen.glyph()})
    builder.setupHorizontalMetrics({".notdef": (500, 0), "box": (500, 50)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Example", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    if path.suffix in (".woff", ".woff2"):
        builder.font.flavor = path.suffix[1:]
    builder.font.save(path)


def demo(audit):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        make_font(root / "latin.woff2", "".join(chr(p) for p in range(32, 127)) + "€")
        make_font(root / "arabic.woff", "السعر٣٥")
        make_font(root / "marks.ttf", "\u0301")
        sheet = root / "shop.css"
        sheet.write_text(
            """@font-face {
  font-family: Example;
  src: url("latin.woff2") format("woff2");
  unicode-range: U+0020-007E;
}
@font-face {
  font-family: Example;
  src: url(arabic.woff);
  unicode-range: U+0600-065F;
}
@font-face {
  font-family: Example;
  src: url(marks.ttf);
  unicode-range: U+03??;
}
""",
            encoding="utf-8",
        )
        copy = root / "checkout.json"
        copy.write_text(
            json.dumps(
                {
                    "en": {"total": "Total 35 €", "footnote": "Terms‡"},
                    "ar": {"total": "السعر ٣٥ €"},
                    "es": {"location": "Ma\u0301laga"},
                }
            ),
            encoding="utf-8",
        )
        return audit(sheet, [copy], family="Example")
