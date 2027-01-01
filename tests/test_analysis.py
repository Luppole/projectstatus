import ast
import subprocess

import pytest

from projectstatus import git, history, imports, quality, secrets
from projectstatus.scan import scan


@pytest.fixture
def make(tmp_path):
    def build(files):
        for path, text in files.items():
            full = tmp_path / path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(text)
        return scan(tmp_path)
    return build


def test_complexity():
    source = """
def f(a, b):
    if a and b or a > 2:
        return [x for x in b if x]
    elif a:
        pass
    def inner():
        if a: pass
"""
    # 1, two ifs, two boolean operators, one comprehension and its filter
    assert quality.complexity(ast.parse(source).body[0]) == 7


def test_elif_is_not_deeper():
    chain = "def f(a):\n    if a == 1: pass\n    elif a == 2: pass\n    elif a == 3: pass\n"
    nested = "def f(a):\n    for b in a:\n        if b:\n            while b: pass\n"
    assert quality.nesting(ast.parse(chain).body[0]) == 1
    assert quality.nesting(ast.parse(nested).body[0]) == 3


def test_issues(make):
    project = make({"a.py": "def f(a, b=[]):\n    try: pass\n    except: pass\n"})
    assert [i.line for i in quality.issues(project)] == [1, 3]


def test_documentation_skips_private_and_tests(make):
    project = make({"a.py": 'def f():\n    "Doc"\ndef g(): pass\ndef _h(): pass\n',
                    "tests/test_a.py": "def test_f(): pass\n"})
    assert quality.documentation(project) == {"a.py": (1, 2)}


def test_copies_find_the_whole_block_once(make):
    block = "".join(f"    total_{i} = compute_something({i})\n" for i in range(12))
    project = make({"a.py": "def a():\n" + block, "b.py": "import os\n\ndef b():\n" + block})
    (copy,) = quality.copies(project)
    assert (copy.first, copy.first_line, copy.second, copy.second_line, copy.lines) == (
        "a.py", 2, "b.py", 4, 12)


def test_imports_and_circles(make):
    project = make({
        "app/__init__.py": "", "app/a.py": "from . import b\n", "app/b.py": "from app.a import x\n",
        "app/sub/c.py": "from ..a import x\nimport os\n", "main.py": "import app.a\n"})
    links = imports.graph(project)
    assert links["app/a.py"] == {"app/b.py"}
    assert links["app/sub/c.py"] == {"app/a.py"}
    assert imports.circles(links) == [["app/a.py", "app/b.py"]]
    assert next(iter(imports.used_by(links).items())) == ("app/a.py", 3)


def test_secrets(make):
    # Put together here, so that a scan of this repository doesn't find them.
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    project = make({
        "a.py": "\n".join([f'KEY = "{key}"', "api_key" + ' = "q8Zr2LmX0vTn4KsB"',
                           'password = "your-password-here"', "token = get_token()",
                           'token = "current-password"']),
        ".env": "", ".env.example": "", "x.json": '{"db": "postgres://sam:' + 'hunter22@host/db"}'})
    found = secrets.find(project)
    assert [(s.file, s.line) for s in sorted(found, key=lambda s: (s.file, s.line))] == [
        (".env", 0), ("a.py", 1), ("a.py", 2), ("x.json", 1)]
    assert all(key not in s.shown and "hunter22" not in s.shown for s in found)


def test_history(make):
    project = make({"a.py": "x = 1\n"})
    history.save(project)
    project = make({"a.py": "x = 1\ny = 2\n", "b.js": "run()\n"})
    (saved,) = history.load(project.root)
    assert history.changes(saved, project) == [("Python", 1, 2), ("JavaScript", 0, 1)]


def test_git(make, tmp_path):
    assert git.activity(tmp_path) is None
    make({"a b.py": "x = 1\n"})
    for command in (["init", "-q", "-b", "main"], ["add", "."],
                    ["-c", "user.name=Sam", "-c", "user.email=s@x", "commit", "-qm", "One"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True)
    story = git.activity(tmp_path)
    assert story["commits"] == 1
    assert story["people"] == {"Sam": 1}
    assert story["files"] == {"a b.py": 1}
    assert story["weeks"][-1] == 1
