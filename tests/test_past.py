import os
import subprocess

import pytest

from projectstatus import cli, past, report
from projectstatus.scan import scan

SECRET = "password" + ' = "hV8s0Kq2LmX9wQ4z"'  # split, or it finds itself
SIMPLE = "def go(a):\n    return a\n"
BRANCHY = "def go(a):\n" + "".join(f"    if a == {i}:\n        return {i}\n" for i in range(20))


def git(root, *args, date="2026-01-01T12:00:00+00:00"):
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                   cwd=root, check=True, capture_output=True,
                   env={**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date})


@pytest.fixture
def repo(tmp_path):
    """A main branch with one file, and a branch that is checked out."""
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text(SIMPLE)
    (tmp_path / "old.py").write_text("x = 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "one")
    git(tmp_path, "checkout", "-qb", "work")
    return tmp_path


def test_an_old_commit_measures_the_same_as_the_folder_did(repo):
    (repo / "node_modules").mkdir()
    (repo / "node_modules/a.js").write_text("run()\n")
    (repo / "picture.png").write_bytes(b"\0\1")
    (repo / "héllo wörld.py").write_text("y = 2\n")
    git(repo, "add", "-f", ".")
    git(repo, "commit", "-qm", "two")
    assert past.scan_at(repo, "HEAD").files == scan(repo).files
    assert [f.path for f in past.scan_at(repo, "HEAD", ["old.py", "h*"]).files] == ["app.py"]


def test_a_folder_inside_a_repository(repo):
    (repo / "sub").mkdir()
    (repo / "sub/b.py").write_text("y = 2\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "two")
    assert [f.path for f in past.scan_at(repo / "sub", "HEAD").files] == ["b.py"]


def test_compare(repo):
    (repo / "app.py").write_text(BRANCHY)
    (repo / "old.py").unlink()
    (repo / "new.py").write_text(f'{SECRET}\n')
    found = past.compare("main", scan(repo))
    assert [f.path for f in found["added"]] == ["new.py"]
    assert [f.path for f in found["removed"]] == ["old.py"]
    assert [(f.name, old, f.complexity) for f, old in found["functions"]] == [("go", 1, 21)]
    assert [s.file for s in found["secrets"]] == ["new.py"]


def test_line_endings_are_not_a_change(repo):
    (repo / "app.py").write_bytes(SIMPLE.replace("\n", "\r\n").encode())
    assert past.compare("main", scan(repo))["changed"] == []


def test_a_secret_that_was_there_already_is_not_new(repo):
    (repo / "keys.py").write_text(f'{SECRET}\n')
    (repo / ".env").write_text("A=1\n")
    git(repo, "add", "-f", ".")
    git(repo, "commit", "-qm", "oops")
    (repo / "keys.py").write_text(f'# moved down\n{SECRET}\n')
    assert past.compare("HEAD", scan(repo))["secrets"] == []
    assert len(past.compare("main", scan(repo))["secrets"]) == 2


def test_compare_leaves_out_what_others_did_on_main(repo, capsys):
    git(repo, "checkout", "-q", "main")
    (repo / "theirs.py").write_text("z = 3\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "theirs")
    git(repo, "checkout", "-q", "work")
    assert cli.main(["compare", "main", "--path", str(repo)]) == 0
    assert "the same as in main" in capsys.readouterr().out


def test_unknown_names(repo, tmp_path, capsys):
    assert cli.main(["compare", "nope", "--path", str(repo)]) == 2
    assert cli.main(["check", "--since=--all", "--path", str(repo)]) == 2
    assert "does not know nope" in capsys.readouterr().out


def test_check_since_only_looks_at_what_got_worse(repo):
    (repo / "app.py").write_text(BRANCHY)
    check = ["check", "--path", str(repo)]
    assert cli.main([*check, "--since", "main"]) == 1
    git(repo, "commit", "-qam", "complex")
    assert cli.main([*check, "--since", "HEAD"]) == 0
    assert cli.main(check) == 1


def test_timeline(repo, capsys):
    for month in range(2, 12):
        (repo / f"m{month}.py").write_text("a = 1\n")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "more", date=f"2026-{month:02}-01T12:00:00+00:00")
    points = past.timeline(repo, 5)
    dates = [date for date, _ in points]
    assert dates == sorted(dates)
    assert len(points) == 5
    assert [points[0][1].code, points[-1][1].code] == [3, 13]
    assert cli.main(["timeline", "--path", str(repo)]) == 0
    assert "2026-11-01" in capsys.readouterr().out


def test_the_html_report_draws_the_growth(repo):
    for day in (2, 3, 4):
        (repo / "app.py").write_text(SIMPLE * day)
        git(repo, "commit", "-qam", "grow", date=f"2026-01-0{day}T12:00:00+00:00")
    page = report.to_html(scan(repo))
    assert "Lines of code over time" in page
    assert "2026-01-04: 9 lines in 2 files" in page
