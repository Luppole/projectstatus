"""Measures the project as it was at an earlier commit, straight from git."""
import subprocess
from bisect import bisect_right
from datetime import datetime
from pathlib import Path

from . import git, quality, secrets
from .scan import LARGEST_FILE, SKIP_FOLDERS, Project, excluded, parse


class UnknownCommit(Exception):
    pass


def resolve(root, name):
    """The full id of a branch, tag or commit."""
    found = git.run(root, "rev-parse", "--verify", "--quiet", "--end-of-options",
                    f"{name}^{{commit}}").strip()
    if not found:
        raise UnknownCommit(name)
    return found


def split_from(root, name):
    """Where this branch left `name`, so newer work over there doesn't count as ours."""
    commit = resolve(root, name)
    return git.run(root, "merge-base", commit, "HEAD").strip() or commit


def scan_at(root, commit, exclude=(), known=None):
    """The project at `commit`. Pass the same `known` dict again to skip equal files."""
    root = Path(root).resolve()
    known = {} if known is None else known
    wanted = [(path, blob) for path, blob in _listing(root, commit)
              if not SKIP_FOLDERS & set(path.split("/")[:-1]) and not excluded(path, exclude)]
    missing = [w for w in wanted if w not in known]
    contents = _read_blobs(root, {blob for _, blob in missing})
    for path, blob in missing:
        known[path, blob] = parse(path, contents[blob]) if blob in contents else None
    files = [known[w] for w in wanted if known[w]]
    return Project(root, sorted(files, key=lambda f: f.path))


def _listing(root, commit):
    """(path, id) of the files in a commit, without links and very large files."""
    for entry in git.run(root, "ls-tree", "-r", "-l", "-z", commit).split("\0"):
        head, _, path = entry.partition("\t")
        if path:
            mode, kind, blob, size = head.split()
            if kind == "blob" and mode != "120000" and int(size) <= LARGEST_FILE:
                yield path, blob


def _read_blobs(root, blobs):
    """{id: bytes}, with one git process for all of them."""
    if not blobs:
        return {}
    out = subprocess.run(["git", "cat-file", "--batch"], cwd=root, capture_output=True, check=True,
                         input="\n".join(sorted(blobs)).encode()).stdout
    found, at = {}, 0
    while at < len(out):
        end = out.index(b"\n", at)
        blob, _, size = out[at:end].decode().partition(" ")
        if size == "missing":  # a clone that left out old files
            at = end + 1
            continue
        size = int(size.split()[1])
        found[blob] = out[end + 1:end + 1 + size]
        at = end + 1 + size + 1
    return found


def timeline(root, points=12, exclude=()):
    """[(date, project)] spread evenly over the history, oldest first."""
    log = git.run(root, "log", "--first-parent", "--format=%H %cI", "--", ".")
    commits = []
    for line in log.splitlines():
        commit, _, date = line.partition(" ")
        commits.append((datetime.fromisoformat(date.replace("Z", "+00:00")), commit))
    commits.sort(key=lambda c: c[0])
    known = {}
    return [(date, scan_at(root, commit, exclude, known))
            for date, commit in _spread(commits, points)]


def _spread(commits, points):
    """Evenly over time first. Work often comes in bursts, so the places left go evenly
    over the commits."""
    if len(commits) <= points:
        return commits
    first, last = commits[0][0], commits[-1][0]
    steps = [i / (points - 1) for i in range(points)]
    dates = [date for date, _ in commits]
    chosen = {bisect_right(dates, first + (last - first) * step) - 1 for step in steps}
    chosen.add(len(commits) - 1)
    for step in steps:
        if len(chosen) < points:
            chosen.add(round(step * (len(commits) - 1)))
    return [commits[i] for i in sorted(chosen)]


def compare(commit, now, exclude=()):
    """What is different between `commit` and a scan of the folder."""
    before = scan_at(now.root, commit, exclude)
    old, new = ({f.path: f for f in p.files} for p in (before, now))
    return {
        "code": now.code - before.code,
        "added": [new[p] for p in new if p not in old],
        "removed": [old[p] for p in old if p not in new],
        "changed": [(old[p], new[p]) for p in new if p in old and old[p].text != new[p].text],
        "functions": _functions(before, now),
        "secrets": _new_secrets(commit, now),
    }


def _functions(before, now):
    """[(function, paths before)] for those whose complexity changed. 0 means it is new."""
    was = {(f.file, f.name): f.complexity for f in quality.functions(before)}
    found = [(f, was.get((f.file, f.name), 0)) for f in quality.functions(now)]
    return sorted(((f, old) for f, old in found if f.complexity != old),
                  key=lambda c: c[1] - c[0].complexity)


def _new_secrets(commit, now):
    """Those that the same file did not have at `commit`."""
    known, found = {}, []
    for secret in secrets.find(now):
        path = secret.file
        if path not in known:
            text = git.run(now.root, "show", f"{commit}:./{path}")
            known[path] = {(s.kind, s.shown) for s in secrets.in_text(path, text)}
            if text:
                known[path].add((secrets.WHOLE_FILE, ""))
        if (secret.kind, secret.shown) not in known[path]:
            found.append(secret)
    return found
