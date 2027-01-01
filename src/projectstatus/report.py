"""Writes reports to files: HTML, Markdown, JSON, CSV and an SVG badge."""
import csv
import io
import json
from datetime import datetime
from html import escape

from . import git, imports, past, quality

COLORS = ["#2f6fed", "#e8833a", "#2a9d6f", "#c2417c", "#8a63d2", "#c9a227", "#3aa6b9", "#8d99ae"]


def gather(project):
    """Everything the reports show, as plain data."""
    functions = quality.functions(project)
    links = imports.graph(project)
    docs = quality.documentation(project)
    tests = sum(f.code for f in project.files if f.is_test)
    return {
        "name": project.name,
        "date": datetime.now().isoformat(timespec="minutes"),
        "files": len(project.files),
        "code": project.code,
        "test_code": tests,
        "languages": project.languages(),
        "largest": [f.as_dict() for f in sorted(project.files, key=lambda f: -f.code)[:15]],
        "functions": [vars(f) for f in functions[:15]],
        "issues": [vars(i) for i in quality.issues(project)],
        "copies": [vars(c) for c in quality.copies(project)],
        "documented": sum(d for d, _ in docs.values()),
        "public": sum(t for _, t in docs.values()),
        "circular_imports": imports.circles(links),
        "git": git.activity(project.root),
        "growth": [{"date": date.date().isoformat(), "files": len(p.files), "code": p.code}
                   for date, p in past.timeline(project.root, 40)],
    }


def to_json(project):
    data = gather(project)
    data["all_files"] = [f.as_dict() for f in project.files]
    return json.dumps(data, indent=2, ensure_ascii=False)


def to_csv(project):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["File", "Language", "Code", "Comments", "Blank", "Lines"])
    for f in project.files:
        writer.writerow([f.path, f.language, f.code, f.comments, f.blank, f.lines])
    return out.getvalue()


def _facts(data):
    facts = [("Lines of code", f"{data['code']:,}"), ("Files", f"{data['files']:,}"),
             ("In tests", f"{data['test_code'] / data['code']:.0%}" if data["code"] else "0%")]
    if data["public"]:
        facts.append(("Documented", f"{data['documented'] / data['public']:.0%}"))
    if data["git"]:
        facts.append(("Commits", f"{data['git']['commits']:,}"))
        facts.append(("People", f"{len(data['git']['people']):,}"))
    return facts


def _tables(data):
    """(title, columns, rows) for each table with something in it."""
    tables = [
        ("Largest files", ["File", "Language", "Code"],
         [[f["path"], f["language"], f"{f['code']:,}"] for f in data["largest"]]),
        ("Most complex functions", ["Function", "Where", "Lines", "Complexity"],
         [[f["name"], f"{f['file']}:{f['line']}", f["lines"], f["complexity"]]
          for f in data["functions"]]),
        ("Worth a second look", ["Where", "What", "Idea"],
         [[f"{i['file']}:{i['line']}", i["message"], i["advice"]] for i in data["issues"][:25]]),
        ("Copied code", ["Lines", "First", "Again in"],
         [[c["lines"], f"{c['first']}:{c['first_line']}", f"{c['second']}:{c['second_line']}"]
          for c in data["copies"][:15]]),
        ("Files that import each other", ["Files"],
         [[", ".join(group)] for group in data["circular_imports"]]),
    ]
    if data["git"]:
        tables.append(("Most changed files", ["File", "Commits"],
                       [[n, c] for n, c in list(data["git"]["files"].items())[:10]]))
    return [t for t in tables if t[2]]


def to_markdown(project):
    data = gather(project)

    def rows(columns, lines):
        def cell(value):
            return str(value).replace("|", "\\|")
        made = ["| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)]
        return "\n".join(made + ["| " + " | ".join(map(cell, r)) + " |" for r in lines])

    parts = [f"# {data['name']}", ", ".join(f"{v} {k.lower()}" for k, v in _facts(data)) + ".",
             "## Languages",
             rows(["Language", "Files", "Code", "Comments", "Blank"],
                  [[n, *(f"{t[k]:,}" for k in ("files", "code", "comments", "blank"))]
                   for n, t in data["languages"].items()])]
    for title, columns, lines in _tables(data):
        parts += [f"## {title}", rows(columns, lines)]
    return "\n\n".join(parts) + "\n"


def to_html(project):
    data = gather(project)
    total = data["code"] or 1
    shown = list(zip(data["languages"].items(), COLORS))
    strip = "".join(
        f'<i style="width:{t["code"] / total:.2%};background:{c}" title="{escape(n)}"></i>'
        for (n, t), c in shown)
    legend = "".join(
        f'<li><b style="background:{c}"></b>{escape(n)} <span>{t["code"]:,} lines, '
        f'{t["code"] / total:.0%}</span></li>' for (n, t), c in shown)
    facts = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in _facts(data))
    return PAGE.format(name=escape(data["name"]), date=data["date"].replace("T", " "), facts=facts,
                       strip=strip, legend=legend, growth=_growth_chart(data["growth"]),
                       weeks=_week_bars(data["git"]["weeks"]) if data["git"] else "",
                       tables="".join(_html_table(*t) for t in _tables(data)))


def _html_table(title, columns, lines):
    number = [str(v).replace(",", "").isdigit() for v in lines[0]]

    def row(tag, values):
        return "<tr>" + "".join(f'<{tag}{" class=n" if n else ""}>{escape(str(v))}</{tag}>'
                                for v, n in zip(values, number)) + "</tr>"

    body = "".join(row("td", line) for line in lines)
    return (f"<section><h2>{title}</h2><div class=wide><table><thead>{row('th', columns)}</thead>"
            f"<tbody>{body}</tbody></table></div></section>")


def _growth_chart(points):
    """Lines of code over time. Each point shows its numbers when the mouse is near."""
    points = list({p["date"]: p for p in points}.values())  # the last one of each day
    days = [datetime.fromisoformat(p["date"]).toordinal() for p in points]
    if len(points) < 3 or days[0] == days[-1]:
        return ""
    most = max(p["code"] for p in points) or 1
    at = [((d - days[0]) / (days[-1] - days[0]) * 860, 170 - p["code"] / most * 160)
          for d, p in zip(days, points)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in at)
    marks = ""
    for i, ((x, y), p) in enumerate(zip(at, points)):
        left = (at[i - 1][0] + x) / 2 if i else 0
        right = (at[i + 1][0] + x) / 2 if i + 1 < len(at) else 860
        marks += (f'<g class="point"><rect x="{left:.1f}" width="{right - left:.1f}" height="170"/>'
                  f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4"/><title>{p["date"]}: {p["code"]:,} '
                  f'lines in {p["files"]:,} files</title></g>')
    return (f'<section><h2>Lines of code over time</h2><svg viewBox="-5 0 870 176" role="img" '
            f'aria-label="From {points[0]["code"]:,} to {points[-1]["code"]:,} lines">'
            f'<polygon points="0,170 {line} 860,170"/><polyline points="{line}"/>{marks}</svg>'
            f'<div class="ends"><span>{points[0]["date"]}: {points[0]["code"]:,}</span>'
            f'<span>{points[-1]["date"]}: {points[-1]["code"]:,}</span></div></section>')


def _week_bars(weeks):
    most = max(weeks) or 1
    bars = "".join(
        f'<rect x="{i * 20}" y="{80 - n / most * 76:.1f}" width="16" rx="2" '
        f'height="{n / most * 76:.1f}"><title>{n} commits</title></rect>'
        for i, n in enumerate(weeks))
    return (f"<section><h2>Commits each week, last {len(weeks)} weeks</h2>"
            f'<svg viewBox="0 0 {len(weeks) * 20} 80" role="img" '
            f'aria-label="Commits for each week">{bars}</svg></section>')


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{name}</title>
<style>
:root {{ color-scheme: light dark; --line: light-dark(#dfe3e8, #30363d);
  --soft: light-dark(#5c6773, #9aa5b1); --back: light-dark(#fff, #14181d);
  --text: light-dark(#1b2127, #e6e9ed); --bar: light-dark(#2f6fed, #6b9bff) }}
body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 900px; margin: 0 auto;
  padding: 40px 20px 80px; color: var(--text); background: var(--back) }}
h1 {{ font-size: 30px; margin: 0 }} h2 {{ font-size: 17px; margin: 44px 0 12px }}
p, dt, .legend span {{ color: var(--soft) }} p {{ margin: 4px 0 28px }}
dl {{ display: flex; flex-wrap: wrap; gap: 16px 44px; margin: 0 0 32px }}
dd {{ margin: 0; font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums }}
.strip {{ display: flex; gap: 2px; height: 12px }} .strip i {{ border-radius: 2px; min-width: 2px }}
.legend {{ list-style: none; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 24px }}
.legend b {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px;
  margin-right: 8px }}
svg {{ width: 100% }} rect {{ fill: var(--bar) }}
polygon {{ fill: var(--bar); opacity: .12 }} .point rect {{ fill: transparent }}
polyline {{ fill: none; stroke: var(--bar); stroke-width: 2; stroke-linejoin: round }}
circle {{ fill: var(--bar); stroke: var(--back); stroke-width: 2; opacity: 0 }}
.point:hover circle {{ opacity: 1 }}
.ends {{ display: flex; justify-content: space-between; color: var(--soft) }}
.wide {{ overflow-x: auto }} table {{ border-collapse: collapse; width: 100% }}
th {{ text-align: left; font-weight: 500; color: var(--soft) }}
th, td {{ padding: 7px 16px 7px 0; border-bottom: 1px solid var(--line) }}
.n {{ text-align: right; font-variant-numeric: tabular-nums }}
</style>
<h1>{name}</h1><p>Measured {date}</p>
<dl>{facts}</dl>
<div class="strip">{strip}</div><ul class="legend">{legend}</ul>
{growth}{weeks}{tables}
</html>
"""


def to_badge(project):
    label, value = "lines of code", f"{project.code:,}"
    left, right = len(label) * 6.2 + 12, len(value) * 7 + 12
    width = left + right
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="20" role="img" \
aria-label="{label}: {value}"><clipPath id="r"><rect width="{width:.0f}" height="20" rx="3"/>\
</clipPath><g clip-path="url(#r)"><rect width="{left:.0f}" height="20" fill="#555"/>\
<rect x="{left:.0f}" width="{right:.0f}" height="20" fill="#2f6fed"/></g>\
<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,sans-serif" font-size="11">\
<text x="{left / 2:.0f}" y="14">{label}</text>\
<text x="{left + right / 2:.0f}" y="14">{value}</text></g></svg>
"""


FORMATS = {".html": to_html, ".md": to_markdown, ".json": to_json, ".csv": to_csv,
           ".svg": to_badge}
