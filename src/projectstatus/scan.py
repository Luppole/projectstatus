"""Finds the source files of a project and counts their lines."""
import ast
import os
import re
import subprocess
from collections import defaultdict
from dataclasses import asdict, dataclass
from fnmatch import fnmatch
from pathlib import Path

from .languages import detect

SKIP_FOLDERS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", "venv", ".venv", "env", "dist",
    "build", "target", "vendor", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".next", ".idea", ".vscode", "coverage", ".gradle", "bin", "obj",
}
LARGEST_FILE = 2_000_000
TEST_FILE = re.compile(
    r"(^|/)(tests?|specs?|__tests__)/|(^|/)test_[^/]+$|[._-](test|spec)s?\.[^/]+$|Tests?\.\w+$")


@dataclass
class SourceFile:
    path: str  # relative to the project, always with /
    language: str
    code: int
    comments: int
    blank: int
    text: str

    @property
    def lines(self):
        return self.code + self.comments + self.blank

    @property
    def is_test(self):
        return bool(TEST_FILE.search(self.path))

    def as_dict(self):
        data = asdict(self)
        del data["text"]
        return {**data, "lines": self.lines}


@dataclass
class Project:
    root: Path
    files: list

    @property
    def name(self):
        return self.root.name or str(self.root)

    @property
    def code(self):
        return sum(f.code for f in self.files)

    def languages(self):
        """{language: {files, code, comments, blank}}, most code first."""
        totals = defaultdict(lambda: {"files": 0, "code": 0, "comments": 0, "blank": 0})
        for file in self.files:
            total = totals[file.language]
            total["files"] += 1
            for key in ("code", "comments", "blank"):
                total[key] += getattr(file, key)
        return dict(sorted(totals.items(), key=lambda t: -t[1]["code"]))

    def python(self):
        """(file, parsed tree) for each Python file that parses."""
        for file in self.files:
            if file.language == "Python":
                try:
                    yield file, ast.parse(file.text)
                except (SyntaxError, ValueError):
                    continue


def scan(root, exclude=()):
    root = Path(root).resolve()
    files = []
    for path in _paths(root):
        if excluded(path, exclude):
            continue
        file = read(root, path)
        if file:
            files.append(file)
    return Project(root, sorted(files, key=lambda f: f.path))


def excluded(path, patterns):
    return any(fnmatch(path, p) or any(fnmatch(part, p) for part in path.split("/"))
               for p in patterns)


def _paths(root):
    """In a git repository, the files git knows or would add, which respects .gitignore."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root, capture_output=True, check=True).stdout.decode(errors="replace")
        paths = sorted({p for p in listed.split("\0") if p})
        if paths:
            return [p for p in paths if not SKIP_FOLDERS & set(p.split("/")[:-1])]
    except (OSError, subprocess.CalledProcessError):
        pass
    found = []
    for folder, folders, names in os.walk(root):
        folders[:] = [f for f in folders if f not in SKIP_FOLDERS]
        found += [Path(folder, n).relative_to(root).as_posix() for n in names]
    return found


def read(root, path):
    full = root / path
    try:
        if full.is_symlink() or not full.is_file() or full.stat().st_size > LARGEST_FILE:
            return None
        if detect(path) is None and full.suffix:
            return None
        data = full.read_bytes()
    except OSError:
        return None
    return parse(path, data)


def parse(path, data):
    """A SourceFile from the bytes of a file, or None when it isn't code."""
    if b"\0" in data[:8192]:
        return None
    # Git on Windows changes line endings, which would make every file look changed.
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    language = detect(path, text.split("\n", 1)[0])
    if not language:
        return None
    return SourceFile(path, language.name, *count(text, language), text)


def count(text, language):
    """(code, comment, blank) lines. A line with any code on it counts as code."""
    docstrings, strings = _string_lines(text) if language.name == "Python" else ((), ())
    code = comments = blank = 0
    end = None  # the token that closes the block comment we are in
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            blank += 1
            continue
        if number in docstrings:
            comments += 1
            continue
        if number in strings:  # a "#" in here is text
            code += 1
            continue
        only_comment, end = _only_comment(line, language, end)
        if only_comment:
            comments += 1
        else:
            code += 1
    return code, comments, blank


def _only_comment(line, language, end):
    while line:
        if end:
            at = line.find(end)
            if at < 0:
                return True, end
            line, end = line[at + len(end):].strip(), None
            continue
        opened = next((b for b in language.block if line.startswith(b[0])), None)
        if opened:
            line, end = line[len(opened[0]):], opened[1]
            continue
        if line.startswith(language.line) if language.line else False:
            return True, None
        # Code. A block comment may still open later on the same line.
        for start, stop in language.block:
            at = line.rfind(start)
            if at >= 0 and stop not in line[at + len(start):] and not _in_string(line, at):
                return False, stop
        return False, None
    return True, end


def _in_string(line, at):
    before = line[:at]
    return any(before.count(quote) % 2 for quote in "\"'`") or "//" in before


def _string_lines(text):
    """The lines of docstrings, and the lines inside other strings of several lines."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set(), set()
    docstrings, strings = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstrings.update(range(first.lineno, first.end_lineno + 1))
        elif (isinstance(node, ast.JoinedStr)
                or isinstance(node, ast.Constant) and isinstance(node.value, str)):
            strings.update(range(node.lineno + 1, node.end_lineno + 1))
    return docstrings, strings
