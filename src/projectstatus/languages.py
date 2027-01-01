"""Which language a file is in, and what its comments look like."""
from dataclasses import dataclass
from pathlib import PurePath


@dataclass(frozen=True)
class Language:
    name: str
    line: tuple = ()
    block: tuple = ()  # pairs of (start, end)


C_STYLE = {"line": ("//",), "block": (("/*", "*/"),)}
HASH = {"line": ("#",)}
MARKUP = {"block": (("<!--", "-->"),)}

_LANGUAGES = {
    Language("Python", **HASH): ".py .pyi .pyw",
    Language("JavaScript", **C_STYLE): ".js .mjs .cjs",
    Language("JSX", **C_STYLE): ".jsx",
    Language("TypeScript", **C_STYLE): ".ts .mts .cts",
    Language("TSX", **C_STYLE): ".tsx",
    Language("Java", **C_STYLE): ".java",
    Language("Kotlin", **C_STYLE): ".kt .kts",
    Language("C", **C_STYLE): ".c .h",
    Language("C++", **C_STYLE): ".cpp .cc .cxx .hpp .hh",
    Language("C#", **C_STYLE): ".cs",
    Language("Go", **C_STYLE): ".go",
    Language("Rust", **C_STYLE): ".rs",
    Language("Swift", **C_STYLE): ".swift",
    Language("Objective-C", **C_STYLE): ".m .mm",
    Language("Dart", **C_STYLE): ".dart",
    Language("Scala", **C_STYLE): ".scala",
    Language("PHP", line=("//", "#"), block=(("/*", "*/"),)): ".php",
    Language("Ruby", line=("#",), block=(("=begin", "=end"),)): ".rb",
    Language("Shell", **HASH): ".sh .bash .zsh",
    Language("PowerShell", line=("#",), block=(("<#", "#>"),)): ".ps1",
    Language("Lua", line=("--",), block=(("--[[", "]]"),)): ".lua",
    Language("SQL", line=("--",), block=(("/*", "*/"),)): ".sql",
    Language("R", **HASH): ".r",
    Language("HTML", **MARKUP): ".html .htm",
    Language("Vue", **MARKUP): ".vue",
    Language("Svelte", **MARKUP): ".svelte",
    Language("XML", **MARKUP): ".xml .xaml",
    Language("CSS", block=(("/*", "*/"),)): ".css",
    Language("Sass", **C_STYLE): ".scss .sass .less",
    Language("YAML", **HASH): ".yml .yaml",
    Language("TOML", **HASH): ".toml",
}
BY_EXTENSION = {ext: lang for lang, exts in _LANGUAGES.items() for ext in exts.split()}
BY_NAME = {"dockerfile": Language("Docker", **HASH), "makefile": Language("Make", **HASH)}
BY_SHEBANG = {"python": ".py", "node": ".js", "bash": ".sh", "sh": ".sh", "ruby": ".rb"}


def detect(path, first_line=""):
    """The language of a file, or None for anything that isn't code."""
    path = PurePath(path)
    found = BY_NAME.get(path.name.lower()) or BY_EXTENSION.get(path.suffix.lower())
    if found or path.suffix or not first_line.startswith("#!"):
        return found
    words = first_line[2:].split()
    name = PurePath(words[0]).name if words else ""
    if name == "env" and len(words) > 1:
        name = words[1]
    return BY_EXTENSION.get(BY_SHEBANG.get(name.rstrip("0123456789."), ""))
