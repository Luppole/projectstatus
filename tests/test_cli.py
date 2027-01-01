import csv
import json

import pytest

from projectstatus import cli


@pytest.fixture
def project(tmp_path):
    (tmp_path / "app.py").write_text(
        'import util\n\n\ndef run(a):\n    "Runs."\n    if a:\n        return util.go()\n')
    (tmp_path / "util.py").write_text("def go():\n    return '[bold]'\n")
    return tmp_path


@pytest.mark.parametrize("command", [
    c for c in cli.COMMANDS if c not in ("search", "report", "compare")])
def test_every_command_runs(project, command):
    assert cli.main([command, "--path", str(project)]) == 0


def test_the_overview_is_the_default(project, capsys):
    assert cli.main(["--path", str(project)]) == 0
    assert "6 lines of code" in capsys.readouterr().out


def test_search_prints_code_as_it_is(project, capsys):
    assert cli.main(["search", r"\[bold", "--path", str(project)]) == 0
    assert "return '[bold]'" in capsys.readouterr().out
    assert cli.main(["search", "(", "--path", str(project)]) == 2


@pytest.mark.parametrize("ending", ["html", "md", "json", "csv", "svg"])
def test_reports(project, tmp_path, ending):
    out = tmp_path / f"out.{ending}"
    assert cli.main(["report", "--path", str(project), "-o", str(out)]) == 0
    text = out.read_text("utf-8")
    if ending == "json":
        assert json.loads(text)["files"] == 2
    elif ending == "csv":
        assert [r[0] for r in csv.reader(text.splitlines())] == ["File", "app.py", "util.py"]
    elif ending == "svg":
        assert ">6<" in text
    else:
        assert "app.py" in text


def test_report_with_an_unknown_ending(project, tmp_path):
    assert cli.main(["report", "--path", str(project), "-o", "out.doc"]) == 2


def test_check_fails_when_code_is_too_complex(project):
    assert cli.main(["check", "--path", str(project)]) == 0
    assert cli.main(["check", "--path", str(project), "--max-complexity", "1"]) == 1


def test_menu(project, monkeypatch):
    answers = iter(["1", "r", "q"])
    monkeypatch.setattr(cli.Prompt, "ask", lambda *a, **k: next(answers))
    assert cli.main(["menu", "--path", str(project)]) == 0
