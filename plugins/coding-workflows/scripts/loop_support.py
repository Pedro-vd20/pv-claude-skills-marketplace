#!/usr/bin/env python3
"""Helpers for the implement-loop workflow.

resolve
    Find the files the loop uses from the plugins it depends on. A
    plugin can be a sibling directory (a local checkout) or a versioned
    directory in Claude Code's plugin cache.
init
    Create the run directory inside a repo. It ignores itself, so git
    status, and the test guard with it, never see the loop's own files.
checksum
    Confirm that a file an agent copied out matches the original text.

Prints one JSON object and exits 0 (pass), 1 (fail), or 2 (bad input).

Usage:
    loop_support.py resolve
    loop_support.py init --repo DIR --name NAME
    loop_support.py checksum --path FILE --expect HEX
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


logger: logging.Logger = logging.getLogger("loop_support")

EXIT_PASS: int = 0
EXIT_FAIL: int = 1
EXIT_BAD_INPUT: int = 2
RUN_ROOT: str = ".coding-loop"
ORPHANED_MARKER: str = ".orphaned_at"
RUN_NAME: re.Pattern[str] = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FNV_OFFSET: int = 0x811C9DC5
FNV_PRIME: int = 0x01000193
FNV_MASK: int = 0xFFFFFFFF

# Result key -> (plugin, path inside the plugin).
REQUIRED_FILES: dict[str, tuple[str, str]] = {
    "test_guard": ("testing-practices", "scripts/test_guard.py"),
    "testing_rules": ("testing-practices", "references/testing-rules.md"),
    "correctness_reviewer": (
        "review-agents",
        "agents/correctness-reviewer.md",
    ),
}


class LoopSupportError(Exception):
    """An input is unusable. The message is shown to the user."""


def _version_key(directory: Path) -> tuple[int, ...]:
    """Sort key for a version directory name, so 0.10.0 beats 0.9.0."""
    return tuple(int(part) for part in re.findall(r"\d+", directory.name))


def find_plugin(plugin_root: Path, name: str) -> Path | None:
    """Find another plugin from this same marketplace.

    Args:
        plugin_root: This plugin's own root directory.
        name: The plugin to find.

    Returns:
        The plugin's root directory, or None if it isn't installed.
    """
    sibling: Path = plugin_root.parent / name
    if (sibling / ".claude-plugin").is_dir():
        return sibling

    # Cache layout: <marketplace>/<plugin>/<version>/
    cached: Path = plugin_root.parent.parent / name
    if not cached.is_dir():
        return None

    versions: list[Path] = [
        directory
        for directory in cached.iterdir()
        if (directory / ".claude-plugin").is_dir()
        and not (directory / ORPHANED_MARKER).exists()
    ]
    return max(versions, key=_version_key, default=None)


def fnv1a(data: bytes) -> str:
    """Return the 32-bit FNV-1a hash of the data as 8 hex digits.

    The workflow script computes the same hash in plain JavaScript,
    where no hashing library is available.
    """
    value: int = FNV_OFFSET
    for byte in data:
        value = ((value ^ byte) * FNV_PRIME) & FNV_MASK

    return f"{value:08x}"


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2))


def cmd_resolve(_args: argparse.Namespace) -> int:
    """Print the absolute path of every required file."""
    plugin_root: Path = Path(__file__).resolve().parent.parent
    found: dict[str, str] = {"loop_support": str(Path(__file__).resolve())}
    missing: list[str] = []
    for key, (plugin, relative) in REQUIRED_FILES.items():
        root: Path | None = find_plugin(plugin_root, plugin)
        if root is None or not (root / relative).is_file():
            missing.append(f"{plugin}: {relative}")
            continue

        found[key] = str(root / relative)

    _emit({
        "status": "MISSING" if missing else "OK",
        "tools": found,
        "missing": missing,
    })
    return EXIT_FAIL if missing else EXIT_PASS


def _git_root(directory: Path) -> Path:
    """Return the root of the git repo containing a directory.

    Raises:
        LoopSupportError: If git can't run or it isn't a git repo.
    """
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=directory,
            capture_output=True,
            check=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        logger.error("Not a usable git repo: %s: %s", directory, error)
        raise LoopSupportError(f"{directory} is not a git repo") from error

    return Path(completed.stdout.strip())


def cmd_init(args: argparse.Namespace) -> int:
    """Create .coding-loop/<name>/ and print its location.

    Raises:
        LoopSupportError: If the name is unsafe, the run already exists,
            or the directory can't be created.
    """
    if not RUN_NAME.fullmatch(args.name):
        raise LoopSupportError(
            "--name must be lowercase letters, digits, and hyphens",
        )

    repo: Path = _git_root(Path(args.repo))
    run_dir: Path = repo / RUN_ROOT / args.name
    try:
        run_dir.mkdir(parents=True)
        (repo / RUN_ROOT / ".gitignore").write_text("*\n", encoding="utf-8")
    except FileExistsError as error:
        logger.error("Run directory exists: %s", run_dir)
        raise LoopSupportError(f"{run_dir} already exists") from error
    except OSError as error:
        logger.error("Could not create %s: %s", run_dir, error)
        raise LoopSupportError(f"could not create {run_dir}") from error

    _emit({"status": "OK", "repo": str(repo), "out_dir": str(run_dir)})
    return EXIT_PASS


def cmd_checksum(args: argparse.Namespace) -> int:
    """Compare a file's hash, ignoring outer whitespace, to --expect.

    Raises:
        LoopSupportError: If the file can't be read.
    """
    path: Path = Path(args.path)
    try:
        content: bytes = path.read_bytes()
    except OSError as error:
        logger.error("Could not read %s: %s", path, error)
        raise LoopSupportError(f"could not read {path}") from error

    actual: str = fnv1a(content.strip())
    is_match: bool = actual == args.expect
    _emit({"status": "OK" if is_match else "MISMATCH", "actual": actual})
    return EXIT_PASS if is_match else EXIT_FAIL


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for every subcommand."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Helpers for the implement-loop workflow.",
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = (
        parser.add_subparsers(dest="command", required=True)
    )

    resolve: argparse.ArgumentParser = commands.add_parser("resolve")
    resolve.set_defaults(handler=cmd_resolve)

    init: argparse.ArgumentParser = commands.add_parser("init")
    init.add_argument("--repo", required=True)
    init.add_argument("--name", required=True)
    init.set_defaults(handler=cmd_init)

    checksum: argparse.ArgumentParser = commands.add_parser("checksum")
    checksum.add_argument("--path", required=True)
    checksum.add_argument("--expect", required=True)
    checksum.set_defaults(handler=cmd_checksum)
    return parser


def main() -> int:
    """Run the requested subcommand and return its exit code."""
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    args: argparse.Namespace = build_parser().parse_args()
    try:
        return args.handler(args)
    except LoopSupportError as error:
        logger.error("Bad input: %s", error)
        _emit({"status": "BAD_INPUT", "errors": [str(error)]})
        return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
