# Webfont Gaps · CSS and webfont language coverage

**Find out why a character in your translations falls outside your webfont coverage.** Check local CSS, the actual font files and the strings you ship. See which translation keys are affected and where a CSS change might help.

[**Try the browser example ↗**](https://abdallah-mosulhy.github.io/kitfold-html/examples.html#webfont-gaps) · [Downloads](https://github.com/abdallah-mosulhy/webfont-gaps/releases/latest) · No sign-in

[Download the sample HTML report](https://github.com/abdallah-mosulhy/webfont-gaps/releases/latest/download/webfont-report.html) · [العربية](README_AR.md) · [Use in CI](#check-a-build)

[![Arabic letter → Check CSS ranges → Check font glyph](walkthrough.gif)](https://abdallah-mosulhy.github.io/kitfold-html/examples.html#webfont-gaps)

<details>
<summary>View the original still image</summary>

![A euro sign excluded by CSS, a double dagger absent from the files, and a combining accent split across rules](example.svg)

</details>

The same symptom can have different causes. In the demo, adding `U+20AC` to the Latin rule would admit the euro sign already in that file. Adding `U+2021` cannot make the double dagger appear because none of the selected fonts map it.

## Try the demo

Use a Python 3.10+ virtual environment.

```sh
python -m pip install https://github.com/abdallah-mosulhy/webfont-gaps/releases/download/v1.0.0/webfont_gaps-1.0.0-py3-none-any.whl
webfont-gaps --demo --html report.html
```

Open `report.html` locally. The demo builds temporary WOFF2, WOFF and TTF files with synthetic character maps. No font download is needed after installation.

```text
Example / 400 normal / 20 of 24 distinct code points covered
ABSENT    U+2021  x1  checkout.json#/en/footnote
EXCLUDED  U+0663  x1  checkout.json#/ar/total
EXCLUDED  U+0665  x1  checkout.json#/ar/total
EXCLUDED  U+20AC  x2  checkout.json#/en/total, checkout.json#/ar/total
SPLIT     U+0061 U+0301  x1  checkout.json#/es/location
Review CSS line 1 (latin.woff2) for U+20AC
Review CSS line 6 (arabic.woff) for U+0663, U+0665
```

## Check a build

Point the tool at your built stylesheet and one or more UTF-8 files.

```sh
webfont-gaps --root public --css public/css/fonts.css --family "Store Sans" locales/en.json locales/ar.json --html coverage.html
webfont-gaps --css fonts.css --family "Store Sans" --weight 700 --style italic copy.txt --json --check
```

With `--check`, any finding exits **1**. A completed audit otherwise exits **0**. An input or output error exits **2**. Use `--ignore-range "U+1F300-1FAFF"` if your design intentionally delegates those code points to another font. Skipped points are counted separately. HTML output requires a new filename.

| Finding | What to review |
| --- | --- |
| **Excluded** | At least one selected font maps the character. Every rule using a file that maps it excludes the character. A range addition is suggested only when exactly one rule owns the mapping. |
| **Absent** | None of the selected files map this code point. Check the original font, subsetting or intended fallback. |
| **Split** | A base and one or more combining marks are separately covered but no single rule covers the sequence. Inspect a rendered sample. This counts as a finding even at 100% code point coverage. |

For each rule, the tool intersects its CSS `unicode-range` with its file's best Unicode `cmap`. It then combines those per-rule results. This ordering matters when two files have complementary ranges. See [effective character maps in CSS Fonts](https://www.w3.org/TR/css-fonts-4/#unicode-range-desc).

## What gets checked

- **Inputs** — JSON string values at any depth, including arrays. Keys appear in the report as JSON pointers. Other files are plain text, one location per line. ICU syntax, markup, template variables and whitespace count literally. Duplicate JSON keys are rejected. The tool does not normalize composed and decomposed text.
- **Font selection** — One family, normal width, normal or italic, and an exact weight within the declared interval. Defaults are normal and 400. Use one run per style. The tool does not choose the nearest weight or simulate synthetic bold.
- **CSS** — Top-level `@font-face` rules in a flattened stylesheet. Use static descriptors with the first `src` pointing to a local TTF, OTF, WOFF or WOFF2. Later URL alternatives and format hints are ignored. Selected sources beginning with `local()`, remote URLs and data URLs are rejected. Expand imports and conditional rules yourself.
- **Paths** — Relative URLs resolve beside the stylesheet. Leading slashes resolve under `--root`, which defaults to the stylesheet directory. The stylesheet and resolved fonts must be inside that root. Query strings and fragments are removed.
- **Limits** — Uses FontTools' best Unicode character map. It skips control and format characters and standard variation selectors. The split check groups a base with consecutive Unicode marks. It cannot assess contextual Arabic shaping, emoji sequences, icon ligatures, normalization by a browser, actual fallback, glyph design or layout. The report's visible samples use system fonts.
- **Privacy** — Analysis runs locally without fetching resources. The output contains code points, up to five locations per finding, file names and translation key paths. These can reveal sensitive information. Inspect reports before sharing them. Input files are never rewritten.

## Python API

```python
from webfont_gaps import audit

result = audit("fonts.css", ["en.json", "ar.json"], family="Store Sans")
for face in result["faces"]:
    if face["consider_adding"]:
        print(face["line"], face["file"], face["consider_adding"])
```

## Development

```sh
git clone https://github.com/abdallah-mosulhy/webfont-gaps.git
cd webfont-gaps
python -m pip install .
python -W error -m unittest
```

The tests generate their own font files and compare 180 randomized sets of mappings and descriptors with an independent coverage calculation.

[MIT license](LICENSE) · [FontTools](https://fonttools.readthedocs.io/) · [tinycss2](https://doc.courtbouillon.org/tinycss2/stable/)

## Related tools

- [ARB Atlas](https://github.com/abdallah-mosulhy/arb-atlas) — Find missing Flutter translations and trace fallbacks to source files.
- [Bidi Assert](https://github.com/abdallah-mosulhy/bidi-assert) — Check how mixed Arabic and Latin text actually reads on screen.
