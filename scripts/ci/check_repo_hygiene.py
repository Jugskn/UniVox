"""Fail if the working tree contains secrets or local-only files.

Run from the repository root:  python scripts/ci/check_repo_hygiene.py
In CI the checkout holds only tracked files, so anything found here would be committed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".ruff_cache", "docker-data"}
FORBIDDEN_NAMES = re.compile(r"^(\.env(\..+)?|.*\.(pem|key|p12|pfx)|id_rsa.*)$")
ALLOWED_NAMES = {".env.example"}
SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "Slack token": re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"),
}
TEXT_SUFFIXES = {
    ".py", ".md", ".yml", ".yaml", ".toml", ".txt", ".json", ".cfg", ".ini", ".sh", ".ps1",
    ".example", ".csv", ".html", ".js", ".ts", ".tsx", "",
}


def main() -> int:
    problems: list[str] = []
    for path in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if FORBIDDEN_NAMES.match(path.name) and path.name not in ALLOWED_NAMES:
            problems.append(f"{rel}: local secret/config file must not be committed")
            continue
        if path.suffix not in TEXT_SUFFIXES or path.stat().st_size > 2_000_000:
            continue
        if rel == "scripts/ci/check_repo_hygiene.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                problems.append(f"{rel}: looks like a {label}")
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print("Repository hygiene check passed: no secret files or key material found.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
