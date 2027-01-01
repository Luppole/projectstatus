"""What the git history says about the project."""
import subprocess
from collections import Counter
from datetime import datetime, timedelta, timezone


def run(root, *args):
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, check=True,
                              ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.CalledProcessError):
        return ""


def activity(root, weeks=26, now=None):
    """Commits, people, busiest files and commits for each week, or None without git."""
    log = run(root, "log", "--no-merges", "--format=%x01%aI%x02%aN", "--name-only", "--", ".")
    if not log:
        return None
    now = now or datetime.now(timezone.utc)
    people, files, by_week = Counter(), Counter(), [0] * weeks
    dates = []
    for entry in log.split("\x01")[1:]:
        head, _, names = entry.partition("\n")
        date, name = head.split("\x02")
        date = datetime.fromisoformat(date.replace("Z", "+00:00"))
        dates.append(date)
        people[name] += 1
        files.update(n for n in names.split("\n") if n)
        age = (now - date) // timedelta(weeks=1)
        if 0 <= age < weeks:
            by_week[weeks - 1 - age] += 1
    return {
        "branch": run(root, "rev-parse", "--abbrev-ref", "HEAD").strip(),
        "commits": len(dates),
        "first": min(dates).date().isoformat(),
        "last": max(dates).date().isoformat(),
        "people": dict(people.most_common()),
        "files": dict(files.most_common(50)),
        "weeks": by_week,
    }
