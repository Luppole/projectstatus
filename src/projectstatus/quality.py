"""Complexity, long or deeply nested code, missing docs and copied code."""
import ast
import re
from dataclasses import dataclass

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp,
            ast.comprehension, ast.Assert)
NESTING = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)
MATCH_CASE = getattr(ast, "match_case", ())

LIMITS = {"complexity": 10, "lines": 60, "parameters": 6, "nesting": 4, "methods": 20}


@dataclass
class Function:
    file: str
    name: str
    line: int
    lines: int
    complexity: int
    parameters: int
    nesting: int
    documented: bool


@dataclass
class Issue:
    file: str
    line: int
    message: str
    advice: str


def _own_nodes(function):
    """The nodes of a function without those of functions defined inside it."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (*FUNCTIONS, ast.ClassDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def complexity(function):
    """Cyclomatic complexity: 1, plus 1 for each place the path can split."""
    total = 1
    for node in _own_nodes(function):
        if isinstance(node, BRANCHES) or (MATCH_CASE and isinstance(node, MATCH_CASE)):
            total += 1
        elif isinstance(node, ast.BoolOp):
            total += len(node.values) - 1
        if isinstance(node, ast.comprehension):
            total += len(node.ifs)
    return total


def nesting(node, depth=0):
    deepest = depth
    for field, value in ast.iter_fields(node):
        for child in value if isinstance(value, list) else [value]:
            if not isinstance(child, ast.AST) or isinstance(child, (*FUNCTIONS, ast.ClassDef)):
                continue
            # "elif" is an If inside "orelse", but it doesn't read as deeper code.
            is_elif = (field == "orelse" and isinstance(node, ast.If)
                       and isinstance(child, ast.If) and len(value) == 1)
            deeper = isinstance(child, NESTING) and not is_elif
            deepest = max(deepest, nesting(child, depth + deeper))
    return deepest


def functions(project):
    """Every Python function in the project, most complex first."""
    found = []
    for file, tree in project.python():
        for name, node in _named(tree):
            args = node.args
            names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
            found.append(Function(
                file.path, name, node.lineno, node.end_lineno - node.lineno + 1,
                complexity(node), len([n for n in names if n not in ("self", "cls")]),
                nesting(node), ast.get_docstring(node) is not None))
    return sorted(found, key=lambda f: (-f.complexity, f.file, f.line))


def _named(tree, prefix=""):
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, FUNCTIONS):
            yield prefix + node.name, node
            yield from _named(node, f"{prefix}{node.name}.")
        elif isinstance(node, ast.ClassDef):
            yield from _named(node, f"{prefix}{node.name}.")
        else:
            yield from _named(node, prefix)


def issues(project):
    """Things worth a second look, with what to do about each."""
    found = []
    for f in functions(project):
        for value, key, text, advice in (
            (f.complexity, "complexity", "has {} paths through it",
             "Move some of the decisions into their own functions."),
            (f.lines, "lines", "is {} lines long", "Split it where the subject changes."),
            (f.parameters, "parameters", "takes {} parameters",
             "Group the ones that travel together."),
            (f.nesting, "nesting", "is nested {} levels deep",
             "Return early, or move the inner loop out."),
        ):
            if value > LIMITS[key]:
                found.append(Issue(f.file, f.line, f"{f.name} {text.format(value)}", advice))
    for file, tree in project.python():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = sum(isinstance(n, FUNCTIONS) for n in node.body)
                if methods > LIMITS["methods"]:
                    found.append(Issue(file.path, node.lineno,
                                       f"{node.name} has {methods} methods",
                                       "See if it is really two classes."))
            elif isinstance(node, ast.ExceptHandler) and node.type is None:
                found.append(Issue(file.path, node.lineno, "A bare except catches everything",
                                   "Name the errors you expect."))
            elif isinstance(node, FUNCTIONS):
                for default in (*node.args.defaults, *filter(None, node.args.kw_defaults)):
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        found.append(Issue(
                            file.path, node.lineno, f"{node.name} has a default that is shared "
                            "between calls", "Use None, and create it inside the function."))
    return sorted(found, key=lambda i: (i.file, i.line))


def documentation(project):
    """{file: (documented, total)} for public functions and classes, least covered first."""
    result = {}
    for file, tree in project.python():
        if file.is_test:
            continue
        public = [n for n in ast.walk(tree) if isinstance(n, (*FUNCTIONS, ast.ClassDef))
                  and not n.name.startswith("_")]
        if public:
            done = sum(ast.get_docstring(n) is not None for n in public)
            result[file.path] = (done, len(public))
    return dict(sorted(result.items(), key=lambda r: r[1][0] / r[1][1]))


@dataclass
class Copy:
    first: str
    first_line: int
    second: str
    second_line: int
    lines: int


def copies(project, minimum=8):
    """Blocks of `minimum` or more equal lines. Spacing and blank lines don't matter."""
    contents = {file.path: _plain_lines(file.text) for file in project.files}
    seen, found, covered = {}, [], set()
    for path, lines in contents.items():
        for i in range(len(lines) - minimum + 1):
            block = tuple(line for _, line in lines[i:i + minimum])
            if not _says_something(block):
                continue
            first, j = seen.setdefault(block, (path, i))
            overlaps = first == path and i < j + minimum
            if overlaps or (path, i) in covered:
                continue
            size = _shared_length(contents[first][j:], lines[i:])
            covered.update((path, i + k) for k in range(size))
            found.append(Copy(first, contents[first][j][0], path, lines[i][0], size))
    return sorted(found, key=lambda c: -c.lines)


def _plain_lines(text):
    """(number, text) of the lines with more than a bracket on them."""
    lines = ((n, re.sub(r"\s+", " ", line.strip())) for n, line in enumerate(text.splitlines(), 1))
    return [(n, line) for n, line in lines if len(line) > 2]


def _says_something(block):
    """Not a list of near-empty or repeated lines."""
    return len(set(block)) >= len(block) / 2 and sum(map(len, block)) >= len(block) * 12


def _shared_length(first, second):
    size = 0
    for (_, a), (_, b) in zip(first, second):
        if a != b:
            break
        size += 1
    return size
