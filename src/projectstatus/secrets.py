"""Looks for passwords and keys that should not be in a project."""
import math
import re
from collections import Counter
from dataclasses import dataclass

from .scan import LARGEST_FILE, _paths

KNOWN = {
    "AWS access key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b",
    "Google API key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "Slack token": r"\bxox[abprs]-[0-9A-Za-z-]{10,}\b",
    "Stripe secret key": r"\b[sr]k_live_[0-9A-Za-z]{20,}\b",
    "Private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----",
    "Password in an address": r"\b[a-z][a-z0-9+]*://[^\s:/@\"'{}$<]+:[^\s:/@\"'{}$<]{3,}@[\w.-]+",
}
ASSIGNED = re.compile(
    r"""(?i)\b([\w-]*(?:password|passwd|secret|token|api_?key|private_?key)[\w-]*)["']?\s*[:=]\s*
        ["']([^"'\s]{12,})["']""", re.VERBOSE)
PLACEHOLDER = re.compile(r"(?i)your|example|change|placeholder|xxx|\*\*\*|<|\$\{|dummy|test")
WHOLE_FILE = "File that usually holds secrets"
SECRET_FILES = re.compile(r"(^|/)(\.env(\.(?!example|sample|template)[\w.]+)?|id_(rsa|ed25519)|"
                          r"[^/]+\.(pem|pfx|p12|keystore|jks))$")


@dataclass
class Secret:
    file: str
    line: int
    kind: str
    shown: str


def find(project):
    found = []
    for path in _paths(project.root):
        if SECRET_FILES.search(path):
            found.append(Secret(path, 0, WHOLE_FILE, ""))
        full = project.root / path
        try:
            if full.is_symlink() or full.stat().st_size > LARGEST_FILE:
                continue
            data = full.read_bytes()
        except OSError:
            continue
        if b"\0" not in data[:8192]:
            found += in_text(path, data.decode("utf-8", "replace"))
    return found


def in_text(path, text):
    return [Secret(path, number, *hit) for number, line in enumerate(text.splitlines(), 1)
            if len(line) < 2000 for hit in _in_line(line)]


def _in_line(line):
    for kind, pattern in KNOWN.items():
        match = re.search(pattern, line)
        if match:
            return [(kind, _hide(match[0]))]
    match = ASSIGNED.search(line)
    if match and not PLACEHOLDER.search(match[2]) and _looks_random(match[2]):
        return [(f"Value of {match[1]}", _hide(match[2]))]
    return []


def _looks_random(text):
    """Generated keys mix digits in and rarely repeat a character. Words don't."""
    entropy = -sum(n / len(text) * math.log2(n / len(text)) for n in Counter(text).values())
    return entropy > 3.2 and any(c.isdigit() for c in text)


def _hide(text):
    """Enough to recognise it, never the whole secret."""
    return f"{text[:4]}…" if len(text) > 8 else "…"
