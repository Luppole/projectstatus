"""The command line."""
import argparse
import re
import sys
import time
from pathlib import Path

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.prompt import Prompt
from rich.table import Table
from rich.tree import Tree

from . import __version__, git, history, imports, past, quality, report, secrets
from .scan import scan

COLORS = ["blue", "yellow", "green", "magenta", "cyan", "red", "white"]
console = Console(highlight=False)


def table(title, *columns):
    """Columns whose name starts with > are numbers, set on the right."""
    made = Table(title=title, title_justify="left", title_style="bold", box=box.SIMPLE_HEAD,
                 header_style="bright_black")
    for name in columns:
        made.add_column(name.lstrip(">"), justify="right" if name[:1] == ">" else "left",
                        overflow="fold")
    return made


def level(value, limit):
    color = "green" if value <= limit / 2 else "yellow" if value <= limit else "red"
    return f"[{color}]{value}[/]"


def overview(project, args):
    """Languages, tests, commits and the files that matter most"""
    languages = project.languages()
    total = project.code or 1
    console.print(f"\n[bold]{escape(project.name)}[/]  {project.code:,} lines of code "
                  f"in {len(project.files):,} files\n")
    bar = ""
    for (_, t), color in zip(languages.items(), COLORS):
        bar += f"[{color}]{'█' * round(t['code'] / total * 60)}[/]"
    console.print(bar)
    show = table(None, "Language", ">Files", ">Code", ">Comments", ">Blank", ">Share")
    for i, (name, t) in enumerate(list(languages.items())[:args.top]):
        color = COLORS[i] if i < len(COLORS) else "bright_black"
        show.add_row(f"[{color}]■[/] {name}", *(f"{t[k]:,}" for k in
                     ("files", "code", "comments", "blank")), f"{t['code'] / total:.0%}")
    console.print(show)

    tests = sum(f.code for f in project.files if f.is_test)
    lines = [("Tests", f"{tests:,} lines, {tests / total:.0%} of the code")]
    functions = quality.functions(project)
    if functions:
        worst = functions[0]
        lines.append(("Most complex", (f"{worst.name} in {worst.file}, "
                      f"{level(worst.complexity, quality.LIMITS['complexity'])} paths")))
        lines.append(("To look at", f"{len(quality.issues(project))} (projectstatus issues)"))
    story = git.activity(project.root)
    if story:
        lines.append(("Git", (f"{story['commits']:,} commits by {len(story['people'])} people, "
                      f"last on {story['last']}")))
        lines.append(("26 weeks", f"[green]{sparkline(story['weeks'])}[/]"))
    for name, value in lines:
        console.print(f" [bright_black]{name:<13}[/] {value}")
    console.print()


def sparkline(values):
    most = max(values) or 1
    return "".join("▁▂▃▄▅▆▇█"[round(v / most * 7)] for v in values)


def files(project, args):
    """Every file, by its number of lines"""
    show = table(None, "File", "Language", ">Code", ">Comments", ">Blank")
    ordered = sorted(project.files, key=lambda f: getattr(f, args.sort), reverse=True)
    for f in ordered[:args.top]:
        show.add_row(escape(f.path), f.language, f"{f.code:,}", f"{f.comments:,}", f"{f.blank:,}")
    console.print(show)


def tree(project, args):
    """The folders, with the lines of code in each"""
    root = {}
    for file in project.files:
        node = root
        *folders, name = file.path.split("/")
        for folder in folders:
            node = node.setdefault(folder + "/", {})
        node[name] = file.code

    def size(node):
        return node if isinstance(node, int) else sum(map(size, node.values()))

    def add(branch, node, depth):
        for name, child in sorted(node.items(), key=lambda n: -size(n[1])):
            style = "cyan" if name.endswith("/") else "default"
            made = branch.add(f"[{style}]{escape(name)}[/]  [bright_black]{size(child):,}[/]")
            if isinstance(child, dict) and depth < args.depth:
                add(made, child, depth + 1)

    drawn = Tree(f"[bold]{escape(project.name)}[/]  [bright_black]{project.code:,}[/]")
    add(drawn, root, 1)
    console.print(drawn)


def complexity(project, args):
    """Python functions, most complex first"""
    show = table(None, "Function", "Where", ">Paths", ">Lines", ">Nesting")
    limits = quality.LIMITS
    for f in quality.functions(project)[:args.top]:
        show.add_row(f.name, escape(f"{f.file}:{f.line}"), level(f.complexity, limits["complexity"]),
                     level(f.lines, limits["lines"]), level(f.nesting, limits["nesting"]))
    console.print(show if show.rows else "No Python functions here.")


def issues(project, args):
    """Python code worth a second look, and what to do about it"""
    found = quality.issues(project)
    for i in found[:args.top]:
        console.print(f"[cyan]{escape(i.file)}:{i.line}[/]  {escape(i.message)}\n"
                      f"  [bright_black]{i.advice}[/]")
    console.print(f"\n{len(found)} found." if found else "Nothing stands out.")


def copies(project, args):
    """Blocks of code that appear more than once"""
    found = quality.copies(project, args.lines)
    show = table(None, ">Lines", "First", "Again in")
    for c in found[:args.top]:
        show.add_row(str(c.lines), escape(f"{c.first}:{c.first_line}"),
                     escape(f"{c.second}:{c.second_line}"))
    console.print(show if found else "No copied code.")


def docs(project, args):
    """How much of the public Python code has docstrings"""
    result = quality.documentation(project)
    if not result:
        console.print("No public Python code here.")
        return
    show = table(None, "File", ">Documented", ">Of")
    for path, (done, total) in list(result.items())[:args.top]:
        show.add_row(escape(path), str(done), str(total))
    console.print(show)
    done, total = (sum(r[i] for r in result.values()) for i in (0, 1))
    console.print(f"{done / total:.0%} documented.")


def dependencies(project, args):
    """Which Python files the others depend on, and circular imports"""
    links = imports.graph(project)
    show = table(None, "File", ">Used by", ">Uses")
    for path, count in list(imports.used_by(links).items())[:args.top]:
        show.add_row(escape(path), str(count), str(len(links.get(path, ()))))
    console.print(show if show.rows else "No Python imports between these files.")
    for group in imports.circles(links):
        console.print(f"[yellow]These import each other:[/] {escape(', '.join(group))}")


def find_secrets(project, args):
    """Passwords and keys that should not be here"""
    found = secrets.find(project)
    show = table(None, "Where", "What", "Starts with")
    for s in found[:args.top]:
        show.add_row(escape(f"{s.file}:{s.line}" if s.line else s.file), escape(s.kind),
                     escape(s.shown))
    console.print(show if found else "No secrets found.")
    if found:
        console.print("Some may be harmless. If one is real, replace it at the service: "
                      "deleting the line leaves it in the git history.")


def git_activity(project, args):
    """People, commits for each week and the files that change most"""
    story = git.activity(project.root)
    if not story:
        console.print("This folder has no git history.")
        return
    console.print(f"\n{story['commits']:,} commits on {story['branch']}, {story['first']} to "
                  f"{story['last']}\n[green]{sparkline(story['weeks'])}[/] last 26 weeks")
    people = table("People", "Name", ">Commits")
    for name, count in list(story["people"].items())[:args.top]:
        people.add_row(escape(name), str(count))
    changed = table("Most changed files", "File", ">Commits")
    for name, count in list(story["files"].items())[:args.top]:
        changed.add_row(escape(name), str(count))
    console.print(people, changed)


def search(project, args):
    """Lines that match a regular expression"""
    try:
        pattern = re.compile(args.pattern, re.IGNORECASE if args.ignore_case else 0)
    except re.error as error:
        console.print(f"[red]That is not a valid pattern: {error}.[/]")
        return 2
    hits = 0
    for file in project.files:
        for number, line in enumerate(file.text.splitlines(), 1):
            match = pattern.search(line)
            if match:
                hits += 1
                if hits <= args.top:
                    line = line[:300]
                    a, b = match.span()
                    console.print(f"[cyan]{escape(file.path)}:{number}[/]  {escape(line[:a])}"
                                  f"[bold yellow]{escape(line[a:b])}[/]{escape(line[b:])}")
    console.print(f"{hits} lines match.")
    return 0


def snapshot(project, args):
    """Remember today's size, to compare with later"""
    before = history.load(project.root)
    now = history.save(project)
    console.print(f"Saved. {sum(now['languages'].values()):,} lines of code in "
                  f"{now['files']:,} files. This is snapshot {len(before) + 1}.")


def growth(project, args):
    """What changed since the last snapshots"""
    saved = history.load(project.root)
    if not saved:
        console.print("There are no snapshots yet. Make one with: projectstatus snapshot")
        return
    show = table("Snapshots", "Date", ">Files", ">Code", ">Change")
    last = None
    for s in saved[-args.top:]:
        code = sum(s["languages"].values())
        show.add_row(s["date"].replace("T", " "), f"{s['files']:,}", f"{code:,}",
                     "" if last is None else change(code - last))
        last = code
    console.print(show)
    since = history.changes(saved[-1], project)
    if since:
        show = table("Since the last one", "Language", ">Before", ">Now", ">Change")
        for name, old, new in since:
            show.add_row(name, f"{old:,}", f"{new:,}", change(new - old))
        console.print(show)
    else:
        console.print("Nothing changed since the last one.")


def change(number):
    return f"[green]+{number:,}[/]" if number > 0 else f"[red]{number:,}[/]" if number else "0"


def timeline(project, args):
    """How the project grew, measured from its git history"""
    points = past.timeline(project.root, max(2, args.points), args.exclude)
    if not points:
        console.print("This folder has no git history.")
        return
    most = max(p.code for _, p in points) or 1
    show = table(None, "Date", ">Files", ">Code", ">Change", "")
    last = None
    for date, then in points:
        show.add_row(date.date().isoformat(), f"{len(then.files):,}", f"{then.code:,}",
                     "" if last is None else change(then.code - last),
                     f"[blue]{'█' * round(then.code / most * 30)}[/]")
        last = then.code
    console.print(show)


def compare(project, args):
    """What this branch changed, compared with another branch, tag or commit"""
    found = past.compare(past.split_from(project.root, args.ref), project, args.exclude)
    if not (found["added"] or found["removed"] or found["changed"]):
        console.print(f"The code is the same as in {escape(args.ref)}.")
        return
    console.print(f"\n[bold]{change(found['code'])} lines of code[/]  "
                  f"files: {len(found['added'])} added, {len(found['changed'])} changed, "
                  f"{len(found['removed'])} removed\n")
    show = table("Files", "File", ">Before", ">Now", ">Change")
    rows = [(f.path, 0, f.code) for f in found["added"]]
    rows += [(f.path, f.code, 0) for f in found["removed"]]
    rows += [(new.path, old.code, new.code) for old, new in found["changed"]]
    for path, old, new in sorted(rows, key=lambda r: -abs(r[2] - r[1]))[:args.top]:
        show.add_row(escape(path), f"{old:,}", f"{new:,}", change(new - old))
    console.print(show)
    if found["functions"]:
        show = table("Python functions", "Function", "Where", ">Paths before", ">Now")
        for f, old in found["functions"][:args.top]:
            show.add_row(f.name, escape(f"{f.file}:{f.line}"), str(old) if old else "new",
                         level(f.complexity, quality.LIMITS["complexity"]))
        console.print(show)
    for s in found["secrets"]:
        console.print(f"[red]New secret:[/] {escape(s.file)}{f':{s.line}' if s.line else ''}  "
                      f"{escape(s.kind)}")


def write_report(project, args):
    """Write a report: .html, .md, .json, .csv, or an .svg badge"""
    path = Path(args.output)
    writer = report.FORMATS.get(path.suffix.lower())
    if not writer:
        console.print(f"[red]Use one of these endings: {', '.join(report.FORMATS)}[/]")
        return 2
    path.write_text(writer(project), encoding="utf-8")
    console.print(f"Wrote {escape(str(path))}")
    return 0


def only_new(project, args, functions, leaks):
    """Without what was already this bad at `args.since`."""
    found = past.compare(past.split_from(project.root, args.since), project, args.exclude)
    worse = [f for f, old in found["functions"] if f.complexity > old]
    return [f for f in functions if f in worse], [s for s in leaks if s in found["secrets"]]


def check(project, args):
    """Fail if the code is too complex or has secrets, for use in CI"""
    complex_ones = [f for f in quality.functions(project) if f.complexity > args.max_complexity]
    leaks = [] if args.allow_secrets else secrets.find(project)
    if args.since:
        complex_ones, leaks = only_new(project, args, complex_ones, leaks)
    for f in complex_ones:
        console.print(f"[red]{escape(f.file)}:{f.line}[/]  {f.name} has {f.complexity} paths, "
                      f"the limit is {args.max_complexity}")
    leaks = [s for s in leaks if s.line]
    for s in leaks:
        console.print(f"[red]{escape(s.file)}:{s.line}[/]  {escape(s.kind)}")
    if complex_ones or leaks:
        return 1
    console.print("[green]All good.[/]")
    return 0


COMMANDS = {
    "overview": overview, "files": files, "tree": tree, "complexity": complexity,
    "issues": issues, "copies": copies, "docs": docs, "imports": dependencies,
    "secrets": find_secrets, "git": git_activity, "search": search, "snapshot": snapshot,
    "history": growth, "timeline": timeline, "compare": compare, "report": write_report, "check": check,
}


def menu(project, args):
    """Pick from a list instead of typing commands"""
    names = [n for n in COMMANDS if n != "check"]
    while True:
        console.print()
        for i, name in enumerate(names, 1):
            console.print(f" [cyan]{i:>2}[/]  {name:<11} [bright_black]"
                          f"{COMMANDS[name].__doc__}[/]")
        console.print(" [cyan] r[/]  scan again\n [cyan] q[/]  quit")
        choice = Prompt.ask("Choose", choices=[*map(str, range(1, len(names) + 1)), "r", "q"],
                            show_choices=False, default="1")
        if choice == "q":
            return 0
        if choice == "r":
            project = scan(project.root, args.exclude)
            continue
        name = names[int(choice) - 1]
        words = [name]
        if name == "search":
            words.append(Prompt.ask("Pattern"))
        elif name == "compare":
            words.append(Prompt.ask("Branch, tag or commit", default="main"))
        elif name == "report":
            words += ["--output", Prompt.ask("File", default="report.html")]
        try:
            COMMANDS[name](project, build_parser().parse_args(words))
        except past.UnknownCommit as error:
            unknown(error)


def unknown(error):
    console.print(f"[red]Git does not know {escape(str(error))} here.[/]")
    return 2


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--path", default=".", help="the project (default: this folder)")
    common.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                        help="skip matching files or folders (repeatable)")
    common.add_argument("--top", type=int, default=20, help="rows to show (default 20)")

    parser = argparse.ArgumentParser(
        prog="projectstatus", description="Measure a code project.",
        epilog="Without a command it shows the overview.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="command")
    made = {name: commands.add_parser(name, parents=[common], help=run.__doc__,
                                      description=run.__doc__)
            for name, run in {**COMMANDS, "menu": menu}.items()}
    made["files"].add_argument("--sort", default="code",
                               choices=["code", "comments", "blank", "lines"])
    made["tree"].add_argument("--depth", type=int, default=3, help="levels to show (default 3)")
    made["copies"].add_argument("--lines", type=int, default=8,
                                help="shortest block to report (default 8)")
    made["search"].add_argument("pattern")
    made["search"].add_argument("-i", "--ignore-case", action="store_true")
    made["timeline"].add_argument("--points", type=int, default=12,
                                  help="moments to measure (default 12)")
    made["compare"].add_argument("ref", nargs="?", default="main",
                                 help="branch, tag or commit (default main)")
    made["report"].add_argument("-o", "--output", default="report.html")
    made["check"].add_argument("--max-complexity", type=int, default=15)
    made["check"].add_argument("--since", metavar="REF",
                               help="only look at what got worse since this branch or commit")
    made["check"].add_argument("--allow-secrets", action="store_true")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version")):
        argv.insert(0, "overview")
    args = build_parser().parse_args(argv)
    if not Path(args.path).is_dir():
        console.print(f"[red]{escape(args.path)} is not a folder.[/]")
        return 2
    started = time.perf_counter()
    project = scan(args.path, args.exclude)
    if not project.files:
        console.print("There is no code here that I recognise.")
        return 0
    try:
        result = (menu if args.command == "menu" else COMMANDS[args.command])(project, args)
    except past.UnknownCommit as error:
        return unknown(error)
    except (KeyboardInterrupt, EOFError):
        return 130
    if args.command == "overview":
        console.print(f"[bright_black]{time.perf_counter() - started:.1f} seconds[/]")
    return result or 0
