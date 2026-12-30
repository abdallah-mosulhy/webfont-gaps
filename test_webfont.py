import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import tinycss2

from webfont_demo import demo, make_font
from webfont_gaps import (
    Face,
    additions,
    analyze,
    audit,
    clean,
    load_faces,
    main,
    ranges,
    strings,
)
from webfont_report import html_report, text_report


def span(value):
    return ranges(clean(tinycss2.parse_component_value_list(value)))


def f(chars, r="U+0-10FFFF"):
    return Face(1, "example.ttf", frozenset(map(ord, chars)), span(r))


class CoverageTests(unittest.TestCase):
    def test_intersection_before_union(self):
        # Each code point is allowed by a rule and mapped by a file.
        # No single rule has both for the same code point.
        result = analyze([f("a", "U+62"), f("b", "U+61")], [("en", "ab")])
        self.assertEqual(result["covered"], 0)
        self.assertEqual([x["reason"] for x in result["findings"]], ["excluded"] * 2)

    def test_multiple_candidates_no_guess(self):
        result = analyze([f("ab", "U+61"), f("bc", "U+63")], [("en", "b")])
        self.assertEqual(result["findings"][0]["faces"], [1, 2])
        self.assertFalse(any(x["consider_adding"] for x in result["faces"]))

    def test_effective_second_face(self):
        result = analyze([f("ab", "U+61"), f("bc", "U+62")], [("en", "ab")])
        self.assertEqual(result["findings"], [])

    def test_marks_need_common_owner(self):
        text = "م\u064e\u0651"
        faces = [f(text[:2]), f(text[1:]), f(text[0] + text[2])]
        result = analyze(faces, [("ar", text)])
        self.assertEqual(result["covered"], 3)
        self.assertEqual(result["findings"][0]["reason"], "split")
        self.assertEqual(analyze(faces + [f(text)], [("ar", text)])["findings"], [])

    def test_absent_mark_not_split(self):
        r = analyze([f("e")], [("first", "e\u0301")])
        self.assertEqual(len(r["findings"]), 1)
        self.assertEqual(r["findings"][0]["reason"], "absent")

    def test_controls_selector_and_intentional_fallback(self):
        r = analyze([f("a")], [("x", "a\u200d\ufe0f🟦\n")], ignore=span("U+1F???"))
        self.assertEqual((r["unique"], r["ignored"]), (1, 4))

    def test_no_implicit_normalization(self):
        r = analyze([f("é")], [("a", "ée\u0301")])
        self.assertEqual((r["unique"], r["covered"]), (3, 1))

    def test_no_data_and_surrogates(self):
        for s in ["", "\n", "\ud800"]:
            with self.assertRaises(ValueError):
                analyze([f("X")], [("x", s)])

    def test_locations_are_bounded_not_counts(self):
        r = analyze([f("a")], [(str(i), "bb") for i in range(8)])
        self.assertEqual(r["findings"][0]["count"], 16)
        self.assertEqual(len(r["findings"][0]["locations"]), 5)

    def test_ranges(self):
        self.assertEqual(
            span("u+0061, U+60, U+0062-006F,U+0??,U+10FFFF"),
            ((0, 255), (0x10FFFF, 0x10FFFF)),
        )
        self.assertEqual(
            additions([0x0602, 0x0601, 0x0602, 0x20AC]), "U+0601-0602, U+20AC"
        )
        for bad in [
            "U+??????",
            "U+45-41",
            "U+123456",
            "U+12,",
            "U+12 U+13",
            "U+12,,U+13",
            "",
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                span(bad)

    def test_seeded_coverage_oracle(self):
        rng = random.Random(951)
        alphabet = "ABCDEFGH"
        for _ in range(180):
            union = set()
            faces = []
            for _ in range(4):
                chars = set(rng.sample(alphabet, 4))
                lo, hi = sorted(rng.sample(range(65, 73), 2))
                union.update(c for c in chars if lo <= ord(c) <= hi)
                faces.append(f(chars, f"U+{lo:x}-{hi:x}"))
            r = analyze(faces, [("x", alphabet)])
            actual = {int(x["codes"][0].removeprefix("U+"), 16) for x in r["findings"]}
            self.assertEqual(actual, {ord(c) for c in alphabet if c not in union})


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.css = self.root / "font.css"
        self.text = self.root / "copy.txt"
        self.text.write_text("ab", encoding="utf-8")
        make_font(self.root / "demo.ttf", "abc€م")

    def sheet(self, desc="", url="demo.ttf"):
        self.css.write_text(
            '@font-face {font-family: My Font; src: url("'
            + url
            + '") format("truetype");'
            + desc
            + "}",
            encoding="utf-8",
        )

    def read(self, **kwargs):
        return audit(self.css, [self.text], family="my font", **kwargs)

    def test_weight_range_and_style(self):
        self.sheet("font-weight:100 650;font-style:italic")
        self.assertEqual(self.read(weight=625, style="italic")["covered"], 2)
        for opts in [
            {"weight": 700, "style": "italic"},
            {"style": "normal"},
            {"weight": 0},
        ]:
            with self.assertRaises(ValueError):
                self.read(**opts)

    def test_nonselected_remote_ignored(self):
        self.sheet("font-weight:bold;")
        with self.css.open("a", encoding="utf-8") as out:
            out.write(
                '@font-face{font-family:"My Font";src:url(https://example.test/abc.ttf)}'
            )
        self.assertEqual(self.read(weight=700)["covered"], 2)
        with self.assertRaisesRegex(ValueError, "local"):
            self.read()

    def test_root_mappings(self):
        (self.root / "css").mkdir()
        self.css = self.root / "css" / "style.css"
        for url in ["../demo.ttf?v=1#demo", "/demo.ttf", "../d%65mo.ttf"]:
            self.sheet(url=url)
            self.assertEqual(self.read(root=self.root)["covered"], 2)
        with self.assertRaisesRegex(ValueError, "inside"):
            self.read()

    def test_missing_remote_and_unreadable_fonts(self):
        (self.root / "bad.ttf").write_bytes(b"invalid")
        for url in [
            "bad.ttf",
            "unknown.ttf",
            "https://example.test/x.woff2",
            "//example.test/y.ttf",
            "data:text/plain;base64,QQ==",
            "../demo.ttf",
            "wrong.css",
        ]:
            self.sheet(url=url)
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.read()

    def test_refuse_conditional_import_and_local_src(self):
        for css in [
            '@import "fonts.css";',
            "@media screen {@font-face{font-family: My Font;src:url(foo.ttf)}}",
            '@font-face{font-family:My Font;src:local("My Font"),url(demo.ttf)}',
        ]:
            self.css.write_text(css, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_faces(self.css, "My Font")

    def test_json_keys_arrays_and_shared_basename(self):
        paths = []
        for lang in ["en", "ar"]:
            folder = self.root / lang
            folder.mkdir()
            path = folder / "a.json"
            path.write_text('{"x/y~1":["a",null,4,true]}', encoding="utf-8-sig")
            paths.append(path)
        self.assertEqual(
            list(strings(paths)),
            [("en/a.json#/x~1y~01/0", "a"), ("ar/a.json#/x~1y~01/0", "a")],
        )

    def test_duplicate_keys(self):
        path = self.root / "copy.json"
        path.write_text('{"a":"x","a":"y"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(strings([path]))

    def test_supplementary_plane_and_literal_space(self):
        make_font(self.root / "emoji.woff2", "😀")
        self.sheet("unicode-range:U+1F???;", "emoji.woff2")
        self.text.write_text("😀 \n😀", encoding="utf-8")
        r = self.read()
        self.assertEqual(r["covered"], 1)
        self.assertEqual(r["findings"][0]["codes"], ["U+0020"])
        self.assertEqual(r["findings"][0]["locations"], ["copy.txt:1"])
        self.assertEqual(self.read(ignore_range="U+0020")["findings"], [])

    def test_demo_runs_real_font_readers(self):
        with patch("tempfile.tempdir", str(self.root)):
            r = demo(audit)
        self.assertEqual((r["unique"], r["covered"]), (24, 20))
        self.assertEqual(r["faces"][0]["consider_adding"], "U+20AC")
        self.assertEqual([x["reason"] for x in r["findings"]].count("split"), 1)

    def test_cli_and_exclusive_output(self):
        self.sheet("unicode-range:U+61;")
        page = self.root / "index.html"
        args = [
            str(self.text),
            "--family",
            "My Font",
            "--css",
            str(self.css),
            "--json",
            "--check",
        ]
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([*args, "--html", str(page)]), 1)
        report = json.loads(out.getvalue())
        self.assertEqual(report["covered"], 1)
        self.assertEqual(page.read_text(encoding="utf-8"), html_report(report))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main([*args, "--html", str(page)]), 2)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*args, "--ignore-range", "U+62"]), 0)

    def test_report_escapes_keys_and_omits_sentences(self):
        self.sheet()
        path = self.root / "a.json"
        path.write_text('{"<hello>":"aaabbbc"}', encoding="utf-8")
        self.sheet("unicode-range:U+61;")
        r = audit(self.css, [path], family="My Font")
        self.assertIn("&lt;hello&gt;", html_report(r))
        self.assertNotIn("<hello>", html_report(r))
        for text in [html_report(r), text_report(r), json.dumps(r)]:
            self.assertNotIn("aaabbbc", text)


if __name__ == "__main__":
    unittest.main()
