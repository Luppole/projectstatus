"""Snapshots of the line counts, so you can see how a project grows."""
import json
from datetime import datetime
from pathlib import Path

FILE = Path(".projectstatus", "history.jsonl")


def load(root):
    try:
        lines = (root / FILE).read_text("utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines if line.strip()]


def save(project, now=None):
    snapshot = {
        "date": (now or datetime.now()).isoformat(timespec="seconds"),
        "files": len(project.files),
        "languages": {name: total["code"] for name, total in project.languages().items()},
    }
    path = project.root / FILE
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snapshot) + "\n")
    return snapshot


def changes(before, project):
    """[(language, before, now)] for the languages whose size changed."""
    now = {name: total["code"] for name, total in project.languages().items()}
    old = before["languages"]
    names = sorted(now.keys() | old.keys(), key=lambda n: -now.get(n, 0))
    return [(n, old.get(n, 0), now.get(n, 0)) for n in names if old.get(n, 0) != now.get(n, 0)]
