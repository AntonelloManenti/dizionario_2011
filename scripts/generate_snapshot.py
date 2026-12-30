#!/usr/bin/env python3
"""Update the Git snapshot section in docs/PROJECT_SNAPSHOT.md.

Uses only the Python standard library so it works in any environment
before running a git commit. Reads version from version.json when present,
otherwise falls back to __version__ in app/__init__.py (see EXC-002).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = ROOT / "docs" / "PROJECT_SNAPSHOT.md"
VERSION_PATH = ROOT / "version.json"
INIT_PATH = ROOT / "app" / "__init__.py"

START_MARKER = "<!-- SNAPSHOT_GIT_START -->"
END_MARKER = "<!-- SNAPSHOT_GIT_END -->"


def run_git(*args: str) -> str:
    """Run a git command in the repository root and return stdout."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip()
    except OSError as exc:
        return f"error: {exc}"


def read_version() -> str:
    """Read version from version.json, falling back to app/__init__.py."""
    if VERSION_PATH.exists():
        try:
            data = json.loads(VERSION_PATH.read_text(encoding="utf-8"))
            version = data.get("version", "unknown")
            channel = data.get("channel", "unknown")
            return f"{version} ({channel})"
        except (json.JSONDecodeError, OSError) as exc:
            return f"error reading version.json: {exc}"

    if INIT_PATH.exists():
        try:
            text = INIT_PATH.read_text(encoding="utf-8")
            match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
            if match:
                version = match.group(1)
                channel = "beta" if "-beta" in version.lower() else "stable"
                return f"{version} ({channel}, from app/__init__.py)"
        except OSError as exc:
            return f"error reading app/__init__.py: {exc}"

    return "missing version.json and app/__init__.py"


def build_snapshot_block() -> str:
    """Build the Markdown block placed between the snapshot markers."""
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    branch = run_git("rev-parse", "--abbrev-ref", "HEAD") or "unknown"
    status_output = run_git("status", "--short")
    status_lines = status_output.splitlines() if status_output else []
    commits_output = run_git("log", "-n", "5", "--oneline")
    commit_lines = commits_output.splitlines() if commits_output else []
    tags_output = run_git("tag", "--sort=-creatordate")
    tag_lines = tags_output.splitlines()[:5] if tags_output else []
    version = read_version()

    status_block = (
        "\n".join(f"  - `{line}`" for line in status_lines)
        if status_lines
        else "  - clean"
    )
    commits_block = (
        "\n".join(f"  - `{line}`" for line in commit_lines)
        if commit_lines
        else "  - _(nessun commit presente)_"
    )
    tags_block = ", ".join(f"`{tag}`" for tag in tag_lines) if tag_lines else "_(nessun tag)_"

    return "\n".join(
        [
            START_MARKER,
            f"- **Ultimo aggiornamento:** `{timestamp}`",
            f"- **Branch attivo:** `{branch}`",
            f"- **Versione:** `{version}`",
            "- **Stato Git (`git status --short`):**",
            status_block,
            "- **Ultimi commit:**",
            commits_block,
            f"- **Ultimi tag:** {tags_block}",
            END_MARKER,
        ]
    )


def update_snapshot() -> None:
    """Replace the Git snapshot block in docs/PROJECT_SNAPSHOT.md."""
    if not SNAPSHOT_PATH.exists():
        raise FileNotFoundError(f"Snapshot file not found: {SNAPSHOT_PATH}")

    content = SNAPSHOT_PATH.read_text(encoding="utf-8")
    start_idx = content.find(START_MARKER)
    end_idx = content.find(END_MARKER)

    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(
            f"Missing or malformed markers ({START_MARKER} ... {END_MARKER}) in {SNAPSHOT_PATH}"
        )

    new_block = build_snapshot_block()
    updated = (
        content[:start_idx]
        + new_block
        + content[end_idx + len(END_MARKER) :]
    )
    SNAPSHOT_PATH.write_text(updated, encoding="utf-8")
    print(f"Updated {SNAPSHOT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    update_snapshot()
