"""Plain terminal and offline HTML output. Only diagnostic metadata is included."""

from html import escape

TITLES = {
    "excluded": (
        "CSS exclusions",
        "The character is mapped in a selected font file, but no matching CSS rule admits it.",
    ),
    "absent": (
        "Absent from fonts",
        "No selected file maps this character. A broader CSS range alone cannot add it.",
    ),
    "split": (
        "Split marks",
        "Individual characters are covered, but no single rule covers this base and all its marks. Check actual shaping.",
    ),
}


def safe(s):
    return ascii(s)[1:-1]


def text_report(r):
    lines = [
        f"{safe(r['family'])} / {r['weight']} {r['style']} / {r['covered']} of {r['unique']} distinct code points covered"
    ]
    for issue in r["findings"]:
        points = " ".join(issue["codes"])
        places = ", ".join(map(safe, issue["locations"]))
        lines.append(
            f"{issue['reason'].upper():9} {points}  x{issue['count']}  {places}"
        )
    for face in r["faces"]:
        if face["consider_adding"]:
            lines.append(
                f"Review CSS line {face['line']} ({safe(face['file'])}) for {face['consider_adding']}"
            )
    if not r["findings"]:
        lines.append("No gaps detected for this selection.")
    return "\n".join(lines)


CSS = """
*{box-sizing:border-box}
body{background:#f9f7f2;color:#282930;margin:0;font:15px/1.55 system-ui,sans-serif}
main{width:min(990px,91%);margin:auto;padding:30px 0 60px}
header,article,.heading,.rule{display:flex;align-items:center;gap:18px}
header{border-bottom:1px solid #cbc8bd;padding-bottom:17px;font-weight:680}
header b,.glyph{display:grid;place-items:center;background:#222e58;color:#fff;border-radius:10px;font:28px Georgia,serif;min-width:46px;height:46px}
header small{margin-left:auto;font:12px monospace;letter-spacing:1px}
h1{font:clamp(32px,5vw,54px)/1.15 Georgia,serif;letter-spacing:-.04em;overflow-wrap:anywhere;margin:34px 0 8px}
p{margin:4px 0;color:#575861;max-width:78ch}
nav{display:grid;grid-template-columns:repeat(3,1fr);gap:15px;margin:26px 0}
a{text-decoration:none;color:inherit}
nav a{border:1px solid #d6d3ca;padding:17px;border-radius:12px;background:white;font-size:14px;border-top:4px solid var(--c);font-weight:600}
nav strong{display:block;font-size:30px;line-height:1.2;color:var(--c)}
.excluded{--c:#894312}.absent{--c:#a3254a}.split{--c:#5841a6}
section{border:1px solid #d6d3ca;background:white;border-radius:13px;padding:22px 25px;margin-top:17px;scroll-margin:14px}
section:target,nav a:hover,nav a:focus-visible{outline:2px solid var(--c);outline-offset:2px}
h2{font-size:19px;letter-spacing:-.02em;color:var(--c,#222e58);margin:0}
article,.rule{border-top:1px solid #e0dfdb;margin-top:15px;padding-top:14px;overflow-wrap:anywhere}
.glyph{background:#f0efe9;color:#18223d;width:60px;min-width:60px;font-size:25px;overflow:hidden}
article div,.rule div{min-width:0}
article small,.rule small{display:block;font-size:13px;color:#575861}
.key{margin-left:auto;width:min(48%,380px)}
code{font:14px/1.6 ui-monospace,Consolas,monospace}
.rule strong{color:#15523c;background:#e0f4e7;padding:5px 9px;border-radius:6px;margin-left:auto}
.rule .id{color:#222e58;font-weight:bold;font-size:18px}
footer{color:#575861;font-size:13px;margin:19px 0}
@media(max-width:670px){
  main{padding-top:15px}header small{display:none}
  nav{gap:7px}nav a{padding:10px;font-size:12px}
  section{padding:16px}
  article,.rule{flex-wrap:wrap;gap:12px}
  article .description{flex:1}
  .key{margin:0;width:100%}
  .rule strong{margin:0}
}
@media print{body{background:white}article,.rule{break-inside:avoid}}
"""


def html_report(r):
    nav = []
    sections = []
    for reason, (title, detail) in TITLES.items():
        issues = [v for v in r["findings"] if v["reason"] == reason]
        nav.append(
            f'<a class="{reason}" href="#{reason}"><strong>{len(issues)}</strong>{title}</a>'
        )
        sections.append(
            f'<section class="{reason}" id="{reason}"><h2>{title}</h2><p>{detail if issues else "Nothing to review."}</p>'
        )
        for issue in issues:
            glyph = escape(
                "".join(chr(int(x.removeprefix("U+"), 16)) for x in issue["codes"])
            )
            points = " ".join(issue["codes"])
            name = escape(" + ".join(issue["names"]))
            places = "<br>".join(f"<bdi>{escape(s)}</bdi>" for s in issue["locations"])
            rules = ", ".join(f"#{i}" for i in issue["faces"])
            references = f" · Rules {rules}" if rules else ""
            count = issue["count"]
            sections.append(f"""<article>
<bdi class="glyph" aria-hidden="true">{glyph}</bdi>
<div class="description"><code>{points}</code><small>{name}</small></div>
<div class="key"><code>{places}</code><small>Occurrences {count}{references}</small></div>
</article>""")
        sections.append("</section>")
    actions = []
    for face in r["faces"]:
        hint = face["consider_adding"]
        change = f"<strong><code>Review {hint}</code></strong>" if hint else ""
        actions.append(f"""<div class="rule"><code class="id">#{face["id"]}</code>
<div><code><bdi>{escape(face["file"])}</bdi></code><small>CSS line {face["line"]}</small></div>{change}</div>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Webfont Gaps · Coverage report</title><style>{CSS}</style></head>
<body><main><header><b aria-hidden="true">Å</b> Webfont Gaps <small>CHARACTER COVERAGE</small></header>
<h1><bdi>{escape(r["family"])}</bdi> · {r["weight"]} {r["style"]}</h1>
<p>{r["covered"]} of {r["unique"]} distinct code points covered across {r["strings"]} text entries. Skipped {r["ignored"]} code points.</p>
<nav aria-label="Findings">{"".join(nav)}</nav>
<section><h2>Font rules</h2><p>Review these additions to the existing unicode-range when only one selected rule owns a missing character. Check for intentional fallbacks first.</p>
{"".join(actions)}</section>{"".join(sections)}
<footer>Up to five locations per finding. Character samples use your system font. This check cannot predict rendering, shaping or fallback.</footer>
</main></body></html>"""
