"""Check product text against a specific set of local CSS webfont faces."""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata as ud
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

import tinycss2 as css
from fontTools.ttLib import TTFont

from webfont_report import html_report, text_report


def code(point):
    return f"U+{point:04X}"


def _merge(spans):
    out = []
    for lo, hi in sorted(spans):
        if lo > hi or hi > 0x10FFFF:
            raise ValueError("unicode-range must be ordered within U+0000–U+10FFFF")
        if out and lo <= out[-1][1] + 1:
            out[-1] = out[-1][0], max(hi, out[-1][1])
        else:
            out.append((lo, hi))
    return tuple(out)


def ranges(tokens):
    if tokens is None:
        return ((0, 0x10FFFF),)
    if not len(tokens) % 2 or any(
        t.type != "unicode-range" if i % 2 == 0 else t != ","
        for i, t in enumerate(tokens)
    ):
        raise ValueError("expected comma-separated unicode-range values")
    return _merge((t.start, t.end) for t in tokens[::2])


def additions(points):
    return ", ".join(
        code(a) if a == b else f"{code(a)}-{b:04X}"
        for a, b in _merge((p, p) for p in points)
    )


@dataclass(frozen=True)
class Face:
    line: int
    file: str
    cmap: frozenset
    ranges: tuple

    def permits(self, point):
        return in_ranges(point, self.ranges)


def in_ranges(point, spans):
    index = bisect_right(spans, (point, 0x110000)) - 1
    return index >= 0 and point <= spans[index][1]


def clean(tokens):
    return [t for t in tokens if t.type not in ("comment", "whitespace")]


def family_name(tokens):
    if len(tokens) == 1 and tokens[0].type == "string":
        return tokens[0].value
    if tokens and all(t.type == "ident" for t in tokens):
        return " ".join(t.value for t in tokens)
    raise ValueError("expected one static font-family")


def weights(tokens):
    if tokens is None:
        return (400, 400)
    values = []
    for token in tokens:
        if token.type == "number":
            values.append(token.value)
        elif token.type == "ident" and token.lower_value in ("normal", "bold"):
            values.append(400 if token.lower_value == "normal" else 700)
        else:
            raise ValueError("unsupported font-weight descriptor")
    if len(values) not in (1, 2) or not 1 <= values[0] <= values[-1] <= 1000:
        raise ValueError("invalid weight or weight interval")
    return values[0], values[-1]


def first_url(tokens):
    if not tokens:
        raise ValueError("missing src")
    token = tokens[0]
    if token.type == "url":
        return token.value
    if token.type == "function" and token.lower_name == "url":
        args = clean(token.arguments)
        if len(args) == 1 and args[0].type == "string":
            return args[0].value
    raise ValueError("the first src must be a local file URL, without local()")


def resolve_font(url, folder, root):
    parts = urlsplit(url)
    name = unquote(parts.path)
    if (
        parts.scheme
        or parts.netloc
        or not name
        or "\\" in name
        or ":" in name
        or "\0" in name
    ):
        raise ValueError("only local font paths are accepted")
    if name.startswith("/"):
        path = (root / name.lstrip("/")).resolve()
    else:
        path = (folder / name).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in (
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
    ):
        raise ValueError("expected a TTF, OTF, WOFF or WOFF2 inside --root")
    return path


def font_map(path):
    if not path.is_file():
        raise ValueError(f"font file not found: {path.name}")
    try:
        with path.open("rb") as stream, TTFont(stream, lazy=True) as font:
            cmap = font.getBestCmap()
            if cmap is None:
                raise ValueError("no Unicode cmap")
            return frozenset(p for p, name in cmap.items() if name != ".notdef")
    except Exception as exc:
        raise ValueError(f"could not read the Unicode cmap in {path.name}") from exc


def load_faces(stylesheet, family, weight=400, style="normal", root=None):
    path = Path(stylesheet).resolve()
    root = path.parent if root is None else Path(root).resolve()
    if not path.is_relative_to(root):
        raise ValueError("stylesheet must be inside --root")
    if not 1 <= weight <= 1000 or style not in ("normal", "italic"):
        raise ValueError("choose weight 1–1000 and style normal or italic")
    tokens = css.parse_stylesheet(
        path.read_text(encoding="utf-8-sig"), skip_comments=True, skip_whitespace=True
    )
    faces = []
    cache = {}
    for rule in tokens:
        line = rule.source_line
        if rule.type == "error":
            raise ValueError(f"CSS parse error at line {line}")
        if rule.type != "at-rule":
            continue
        if rule.lower_at_keyword == "import":
            raise ValueError("provide a flattened stylesheet without @import")
        if rule.lower_at_keyword != "font-face":
            if rule.content and "@font-face" in css.serialize(rule.content).lower():
                raise ValueError(
                    "provide top-level @font-face rules without conditional wrappers"
                )
            continue
        if rule.content is None:
            raise ValueError(f"missing @font-face block on line {line}")
        descriptors = {}
        for entry in css.parse_declaration_list(
            rule.content, skip_comments=True, skip_whitespace=True
        ):
            if entry.type != "declaration" or entry.important:
                raise ValueError(f"unsupported declaration at line {entry.source_line}")
            descriptors[entry.lower_name] = clean(entry.value)
        try:
            if (
                family_name(descriptors.get("font-family", [])).casefold()
                != family.casefold()
            ):
                continue
            face_style = (
                css.serialize(descriptors.get("font-style", [])).lower() or "normal"
            )
            if face_style != style:
                continue
            low, high = weights(descriptors.get("font-weight"))
            if not low <= weight <= high:
                continue
            for key in ("font-stretch", "font-width"):
                if key in descriptors and css.serialize(
                    descriptors[key]
                ).lower() not in ("normal", "100%"):
                    raise ValueError("use only normal-width faces")
            font = resolve_font(first_url(descriptors.get("src")), path.parent, root)
            if font not in cache:
                cache[font] = font_map(font)
            faces.append(
                Face(
                    line,
                    font.relative_to(root).as_posix(),
                    cache[font],
                    ranges(descriptors.get("unicode-range")),
                )
            )
        except ValueError as exc:
            raise ValueError(f"@font-face line {line}: {exc}") from exc
    if not faces:
        raise ValueError(
            "no local @font-face matches this exact family, weight and style"
        )
    return faces


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate translation key")
        obj[key] = value
    return obj


def walk(value, location):
    if isinstance(value, str):
        yield location, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from walk(
                item, location + "/" + key.replace("~", "~0").replace("/", "~1")
            )
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from walk(item, location + "/" + str(i))


def labels(paths):
    """Use just enough path components to distinguish similar translation files."""
    parts = [p.absolute().parts[1:] for p in paths]
    counts = Counter(s[-i:] for s in parts for i in range(1, len(s) + 1))
    for index, s in enumerate(parts, 1):
        suffix = next(
            (s[-i:] for i in range(1, len(s) + 1) if counts[s[-i:]] == 1), None
        )
        yield "/".join(suffix) if suffix else f"input-{index}/{s[-1] if s else 'root'}"


def strings(paths):
    paths = [Path(p) for p in paths]
    for path, label in zip(paths, labels(paths)):
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".json":
            yield from walk(json.loads(text, object_pairs_hook=_unique), label + "#")
        else:
            for i, line in enumerate(text.splitlines(), 1):
                yield f"{label}:{i}", line


def ignored(p):
    return (
        ud.category(chr(p)) in ("Cc", "Cf")
        or 0xFE00 <= p <= 0xFE0F
        or 0xE0100 <= p <= 0xE01EF
    )


def analyze(faces, texts, *, ignore=()):
    """Intersect ranges with cmap per face, before unioning across CSS rules."""
    total = skipped = units = 0
    points = set()
    mapped = {}
    kinds = {}
    groups = {}
    suggested = defaultdict(set)

    def coverage(p):
        if p not in mapped:
            owners = {i for i, f in enumerate(faces) if p in f.cmap}
            allowed = {i for i in owners if faces[i].permits(p)}
            mapped[p] = allowed
            if not allowed:
                kinds[p] = ("excluded" if owners else "absent", sorted(owners))
                if len(owners) == 1:
                    suggested[next(iter(owners))].add(p)
        return mapped[p]

    def record(kind, sequence, rules, location):
        key = (kind, sequence)
        item = groups.setdefault(
            key,
            {
                "reason": kind,
                "codes": [code(c) for c in sequence],
                "names": [ud.name(chr(c), "UNNAMED") for c in sequence],
                "faces": [i + 1 for i in rules],
                "count": 0,
                "locations": [],
            },
        )
        item["count"] += 1
        if len(item["locations"]) < 5 and location not in item["locations"]:
            item["locations"].append(location)

    def check_marks(seq, where):
        if len(seq) < 2 or any(not mapped[p] for p in seq):
            return
        common = mapped[seq[0]].copy()
        for p in seq[1:]:
            common.intersection_update(mapped[p])
        if not common:
            record(
                "split",
                tuple(seq),
                sorted({i for p in seq for i in mapped[p]}),
                where,
            )

    for location, text in texts:
        units += 1
        cluster = []

        for char in text:
            p = ord(char)
            if 0xD800 <= p <= 0xDFFF:
                raise ValueError("input contains an unpaired surrogate")
            if ignored(p) or in_ranges(p, ignore):
                skipped += 1
                check_marks(cluster, location)
                cluster = []
                continue
            total += 1
            points.add(p)
            if not coverage(p):
                reason, rules = kinds[p]
                record(reason, (p,), rules, location)
            if ud.category(char).startswith("M"):
                if cluster:
                    cluster.append(p)
            else:
                check_marks(cluster, location)
                cluster = [p]
        check_marks(cluster, location)
    if not total:
        raise ValueError("no checkable characters in the supplied files")
    return {
        "strings": units,
        "occurrences": total,
        "ignored": skipped,
        "unique": len(points),
        "covered": len(points) - len(kinds),
        "faces": [
            {
                "id": i + 1,
                "file": f.file,
                "line": f.line,
                "consider_adding": additions(suggested[i]),
            }
            for i, f in enumerate(faces)
        ],
        "findings": [groups[key] for key in sorted(groups)],
    }


def audit(
    stylesheet,
    paths,
    *,
    family,
    weight=400,
    style="normal",
    root=None,
    ignore_range=None,
):
    skip = (
        ()
        if ignore_range is None
        else ranges(clean(css.parse_component_value_list(ignore_range)))
    )
    faces = load_faces(stylesheet, family, weight, style, root)
    return {
        "family": family,
        "style": style,
        "weight": weight,
        "ignore_range": ignore_range,
        **analyze(faces, strings(paths), ignore=skip),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="*", help="UTF-8 plain text or translation JSON")
    p.add_argument(
        "--css", type=Path, help="local stylesheet with top-level @font-face rules"
    )
    p.add_argument(
        "--root",
        type=Path,
        help="project root for font URLs, defaults to CSS directory",
    )
    p.add_argument("--family")
    p.add_argument("--weight", type=int)
    p.add_argument(
        "--ignore-range", help="intentional fallback code points in CSS range syntax"
    )
    p.add_argument("--style", choices=("normal", "italic"))
    p.add_argument(
        "--demo", action="store_true", help="run the built-in multilingual example"
    )
    p.add_argument("--html", type=Path, help="create a new standalone HTML report")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--check", action="store_true", help="exit 1 if any findings need review"
    )
    args = p.parse_args(argv)
    if args.demo and (
        args.files
        or any(
            v is not None
            for v in (
                args.css,
                args.root,
                args.family,
                args.weight,
                args.style,
                args.ignore_range,
            )
        )
    ):
        p.error("use --demo without inputs or font selection")
    if not args.demo and not (args.files and args.css and args.family):
        p.error("use --demo or provide --css, --family and at least one input file")
    try:
        if args.demo:
            from webfont_demo import demo

            result = demo(audit)
        else:
            result = audit(
                args.css,
                args.files,
                family=args.family,
                weight=args.weight if args.weight is not None else 400,
                style=args.style or "normal",
                root=args.root,
                ignore_range=args.ignore_range,
            )
        if args.html:
            page = html_report(result)
            with args.html.open("x", encoding="utf-8", newline="\n") as f:
                f.write(page)
    except (OSError, ValueError, RuntimeError) as exc:
        print("webfont-gaps: " + ascii(str(exc)), file=sys.stderr)
        return 2
    print(json.dumps(result) if args.json else text_report(result))
    return int(args.check and bool(result["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())
