import subprocess

import pytest

from projectstatus import scan as scanning
from projectstatus.languages import detect
from projectstatus.scan import count, scan


def lines(text, path):
    return count(text, detect(path, text.split("\n")[0]))


@pytest.mark.parametrize(("path", "text", "expected"), [
    ("a.py", "# note\n\nx = 1  # one\n", (1, 1, 1)),
    ("a.py", '"""Doc\nmore\n"""\ndef f():\n    """Doc"""\n    return """\n# text\n"""\n', (4, 4, 0)),
    ("a.js", "/* a\n b\n*/ run()\n// end\n", (1, 3, 0)),
    ("a.js", "const url = 'http://x/*';\nrun();\n", (2, 0, 0)),
    ("a.c", "int a; /* starts\nends */\nint b;\n", (2, 1, 0)),
    ("a.css", "/* one */\n#id { color: red }\n", (1, 1, 0)),
    ("a.html", "<!-- a -->\n<p>#1</p>\n", (1, 1, 0)),
])
def test_count(path, text, expected):
    counted = lines(text, path)
    assert counted == expected


def test_detect():
    assert detect("x/Main.JAVA").name == "Java"
    assert detect("Dockerfile").name == "Docker"
    assert detect("run", "#!/usr/bin/env python3").name == "Python"
    assert detect("run", "#!/bin/bash").name == "Shell"
    assert detect("photo.png") is None


def test_scan_skips_what_is_not_source(tmp_path):
    for path, data in {"a.py": b"x = 1\n", "node_modules/b.js": b"x", "c.py": b"\0\1",
                       "pic.png": b"x", "docs/d.js": b"run()"}.items():
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).write_bytes(data)
    assert [f.path for f in scan(tmp_path).files] == ["a.py", "docs/d.js"]
    assert [f.path for f in scan(tmp_path, ["docs"]).files] == ["a.py"]


def test_scan_respects_gitignore(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("generated.py\n")
    (tmp_path / "generated.py").write_text("x = 1")
    (tmp_path / "real.py").write_text("x = 1")
    assert [f.path for f in scan(tmp_path).files] == ["real.py"]


@pytest.mark.parametrize(("path", "expected"), [
    ("tests/helpers.py", True), ("src/test_a.py", True), ("a.test.ts", True),
    ("FooTest.java", True), ("src/latest.py", False), ("contest.js", False),
])
def test_recognises_tests(path, expected):
    assert scanning.SourceFile(path, "", 0, 0, 0, "").is_test is expected
