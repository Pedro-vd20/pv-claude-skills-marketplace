#!/usr/bin/env python3
"""Deterministic guard and plan checks for the write-tests pipeline.

The test writer agent may change test files only, never source code.
A prompt rule is not enough to guarantee that, so this script enforces
it from outside the agent:

snapshot
    Record the working tree before any agent runs: the change under
    test (a patch plus the list of changed files), a hash of every
    file that differs from HEAD, and a backup copy of each such file
    so it can be restored byte for byte.
validate-plan
    Check the planner's test plan: every file it would touch is a test
    file, every changed source file is tested or explicitly skipped
    with a reason, every test states what it asserts, and every mock
    states how it is verified.
check
    After the writer runs: find every file that changed since the
    snapshot and flag any that is not a planned test file. With
    --restore, revert those files to their snapshot state. With
    --result, also check that the writer reported on every planned
    test.
check-source
    The reverse check, for an agent that writes source code: find every
    test file that changed since the snapshot. With --restore, revert
    those files to their snapshot state.

What counts as a test file comes from common naming conventions. A repo
with its own layout can add patterns when taking the snapshot, and
every later command reuses them: --test-glob marks paths as tests, and
--source-glob marks paths as source even if they look like tests.

Prints one JSON object and exits 0 (pass), 1 (fail), or 2 (unreadable
or malformed input, which is also a failure).

Usage:
    test_guard.py snapshot --base REF --out DIR
                           [--test-glob GLOB]... [--source-glob GLOB]...
    test_guard.py validate-plan --snapshot SNAPSHOT.json --plan PLAN.json
    test_guard.py check --snapshot SNAPSHOT.json --plan PLAN.json
                        [--result RESULT.json] [--restore]
    test_guard.py check-source --snapshot SNAPSHOT.json [--restore]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from dataclasses import field
from enum import Enum
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any


logger: logging.Logger = logging.getLogger("test_guard")

EXIT_PASS: int = 0
EXIT_FAIL: int = 1
EXIT_BAD_INPUT: int = 2
SCHEMA_VERSION: int = 1
SNAPSHOT_FILE: str = "snapshot.json"
PATCH_FILE: str = "change.patch"
BACKUP_DIR: str = "backup"
HASH_CHUNK_BYTES: int = 1 << 20
DIFF_HAS_CHANGES: int = 1
RENAME_OR_COPY_CODES: frozenset[str] = frozenset({"R", "C"})
UNTRACKED_CODE: str = "??"
DEVNULL_PATH: str = "/dev/null"
GLOB_TOKENS: dict[str, str] = {
    "**/": "(?:.*/)?",
    "**": ".*",
    "*": "[^/]*",
    "?": "[^/]",
}

TEST_DIR_NAMES: frozenset[str] = frozenset({
    "test",
    "tests",
    "__tests__",
    "spec",
    "specs",
    "testing",
    "testdata",
    "test_data",
    "fixtures",
    "__fixtures__",
    "__mocks__",
    "__snapshots__",
    "e2e",
    "integration_tests",
    "integration-tests",
    "benchmarks",
    "bench",
    "perf",
})
TEST_FILE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern)
    for pattern in (
        r"^test_.*\.py$",
        r"^.*_test\.py$",
        r"^conftest\.py$",
        r"^.*_test\.go$",
        r"^.*\.(test|spec)\.[cm]?[jt]sx?$",
        r"^.*(Test|Tests|IT|Spec)\.(java|kt|scala|groovy|cs|swift)$",
        r"^.*_(spec|test)\.rb$",
        r"^.*_test\.exs$",
        r"^.*Test\.php$",
        r"^.*_test\.(c|cc|cpp|rs)$",
        r"^.*\.bench\.[cm]?[jt]sx?$",
    )
)
ARTIFACT_DIR_NAMES: frozenset[str] = frozenset({
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    ".tox",
    ".nox",
    "htmlcov",
    ".nyc_output",
    "node_modules",
})
ARTIFACT_FILE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern)
    for pattern in (
        r"^.*\.py[co]$",
        r"^\.coverage(\..*)?$",
        r"^\.DS_Store$",
    )
)
VAGUE_VERIFY: re.Pattern[str] = re.compile(
    r"^\s*(is |was |gets |got |must be |should be )?"
    r"(called|invoked|used|run)"
    r"( at least once| with anything| with any args?| somehow)?\s*\.?\s*$",
    re.IGNORECASE,
)
CODE_EXTENSIONS: frozenset[str] = frozenset({
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".go",
    ".rs", ".java", ".kt", ".kts", ".scala", ".groovy", ".rb", ".php",
    ".cs", ".swift", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".m",
    ".mm", ".ex", ".exs", ".erl", ".clj", ".dart", ".lua", ".sh",
    ".bash", ".sql", ".vue", ".svelte",
})


class GuardError(Exception):
    """Raised when git fails or an input file is missing or malformed."""


class ChangeStatus(Enum):
    """How a file differs from the diff base."""

    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"


class PlanStatus(Enum):
    """The planner's overall outcome."""

    PLANNED = "PLANNED"
    NOTHING_TO_TEST = "NOTHING_TO_TEST"


class FileAction(Enum):
    """What the writer does to a planned test file."""

    CREATE = "create"
    MODIFY = "modify"


class TestKind(Enum):
    """The kind of test, per the testing rules."""

    UNIT = "unit"
    INTEGRATION = "integration"
    PERFORMANCE = "performance"
    SUPPORT = "support"


class TestAction(Enum):
    """What the writer does to one planned test case."""

    ADD = "add"
    MODIFY = "modify"
    REMOVE = "remove"


class TestCategory(Enum):
    """Why a test exists, in the rules' priority order."""

    HAPPY_PATH = "happy_path"
    BRANCH = "branch"
    EDGE_CASE = "edge_case"
    EXCEPTION = "exception"
    METHOD = "method"
    BAD_INPUT = "bad_input"
    CONTRACT = "contract"
    PERFORMANCE = "performance"


class WriterStatus(Enum):
    """The writer's outcome for one planned test."""

    PASS = "PASS"
    FAILS_SUSPECTED_BUG = "FAILS_SUSPECTED_BUG"
    DISPUTED = "DISPUTED"
    BLOCKED = "BLOCKED"
    BROKEN = "BROKEN"


class ViolationKind(Enum):
    """Why a changed file was not allowed."""

    SOURCE = "source"
    UNPLANNED_TEST = "unplanned_test"
    TEST = "test"


@dataclass(frozen=True)
class DirtyFile:
    """A file that differed from HEAD when the snapshot was taken."""

    path: str
    sha256: str | None
    backup: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DirtyFile:
        return cls(
            path=data["path"],
            sha256=data["sha256"],
            backup=data["backup"],
        )


@dataclass(frozen=True)
class ChangedFile:
    """A file the change under test adds, modifies, or deletes."""

    path: str
    status: ChangeStatus
    is_test: bool
    is_code: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChangedFile:
        return cls(
            path=data["path"],
            status=ChangeStatus(data["status"]),
            is_test=data["is_test"],
            is_code=data["is_code"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "status": self.status.value,
            "is_test": self.is_test,
            "is_code": self.is_code,
        }


@dataclass(frozen=True)
class PathRules:
    """A repo's own patterns for telling test files from source files."""

    test_globs: tuple[str, ...] = ()
    source_globs: tuple[str, ...] = ()

    def is_test(self, path: str) -> bool:
        """Return True if a repo-relative path is a test file.

        Source globs win over test globs, and both win over the naming
        conventions in is_test_path.
        """
        if matches_any_glob(path, self.source_globs):
            return False

        return matches_any_glob(path, self.test_globs) or is_test_path(path)


@dataclass(frozen=True)
class Snapshot:
    """The working-tree state recorded before any agent ran."""

    repo_root: Path
    out_dir: Path
    head: str
    base: str
    dirty: dict[str, DirtyFile]
    changed_files: list[ChangedFile]
    rules: PathRules

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Snapshot:
        dirty_list: list[DirtyFile] = [
            DirtyFile.from_dict(item) for item in data["dirty"]
        ]
        return cls(
            repo_root=Path(data["repo_root"]),
            out_dir=Path(data["out_dir"]),
            head=data["head"],
            base=data["base"],
            dirty={item.path: item for item in dirty_list},
            changed_files=[
                ChangedFile.from_dict(item) for item in data["changed_files"]
            ],
            rules=PathRules(
                test_globs=tuple(data.get("test_globs", ())),
                source_globs=tuple(data.get("source_globs", ())),
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA_VERSION,
            "repo_root": str(self.repo_root),
            "out_dir": str(self.out_dir),
            "head": self.head,
            "base": self.base,
            "patch": str(self.out_dir / PATCH_FILE),
            "dirty": [
                {"path": item.path, "sha256": item.sha256, "backup": item.backup}
                for item in self.dirty.values()
            ],
            "changed_files": [item.to_dict() for item in self.changed_files],
            "test_globs": list(self.rules.test_globs),
            "source_globs": list(self.rules.source_globs),
        }


@dataclass
class Report:
    """Errors and warnings collected by a subcommand, printed as JSON."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PlannedFile:
    """One test file the plan lets the writer create or modify."""

    path: str
    action: FileAction
    kind: TestKind
    sources: list[str]


@dataclass(frozen=True)
class Violation:
    """A file the writer changed but was not allowed to."""

    path: str
    kind: ViolationKind
    restored: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind.value,
            "restored": self.restored,
        }


# --------------------------------------------------------------------
# Path classification
# --------------------------------------------------------------------

def _glob_to_regex(glob: str) -> re.Pattern[str]:
    """Compile a path glob: `**` crosses directories, `*` and `?` don't."""
    tokens: list[str] = re.split(r"(\*\*/|\*\*|\*|\?)", glob)
    pattern: str = "".join(
        GLOB_TOKENS.get(token, re.escape(token)) for token in tokens
    )
    return re.compile(pattern)


def matches_any_glob(path: str, globs: tuple[str, ...]) -> bool:
    """Return True if a repo-relative path fully matches any glob."""
    return any(_glob_to_regex(glob).fullmatch(path) for glob in globs)


def is_test_path(path: str) -> bool:
    """Return True if a repo-relative path looks like test code.

    A path is test code if any directory on it is a conventional test
    directory (tests/, __tests__/, spec/, ...) or its file name matches
    a conventional test file pattern (test_*.py, *.test.ts, ...).
    """
    parts: tuple[str, ...] = PurePosixPath(path).parts
    if any(part in TEST_DIR_NAMES for part in parts[:-1]):
        return True

    name: str = parts[-1] if parts else ""
    return any(pattern.match(name) for pattern in TEST_FILE_PATTERNS)


def is_artifact_path(path: str) -> bool:
    """Return True if a path is a cache or coverage file tests produce."""
    parts: tuple[str, ...] = PurePosixPath(path).parts
    if any(part in ARTIFACT_DIR_NAMES for part in parts[:-1]):
        return True

    name: str = parts[-1] if parts else ""
    return any(pattern.match(name) for pattern in ARTIFACT_FILE_PATTERNS)


def is_code_path(path: str) -> bool:
    """Return True if a path has a source-code file extension."""
    return PurePosixPath(path).suffix.lower() in CODE_EXTENSIONS


def is_safe_relative(path: str) -> bool:
    """Return True if a path is relative and cannot escape the repo."""
    pure: PurePosixPath = PurePosixPath(path)
    return bool(path) and not pure.is_absolute() and ".." not in pure.parts


def _is_under(path: str, prefix: str | None) -> bool:
    if prefix is None:
        return False

    return path == prefix or path.startswith(f"{prefix}/")


# --------------------------------------------------------------------
# Git helpers
# --------------------------------------------------------------------

def run_git(
    repo: Path,
    args: list[str],
    *,
    allowed_codes: tuple[int, ...] = (0,),
) -> bytes:
    """Run a git command in the repo and return its stdout.

    Args:
        repo: The repository root.
        args: Arguments after `git`.
        allowed_codes: Exit codes that count as success. `git diff
            --no-index` exits 1 when files differ, which is expected.

    Returns:
        The command's raw stdout.

    Raises:
        GuardError: If git cannot be run or exits with another code.
    """
    command: list[str] = ["git", "-c", "core.quotepath=off", *args]
    try:
        completed: subprocess.CompletedProcess[bytes] = subprocess.run(
            command,
            cwd=repo,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        logger.error("Could not run git: %s", error)
        raise GuardError(f"could not run git: {error}") from error

    if completed.returncode not in allowed_codes:
        stderr: str = completed.stderr.decode("utf-8", errors="replace")
        raise GuardError(f"git {' '.join(args)} failed: {stderr.strip()}")

    return completed.stdout


def find_repo_root() -> Path:
    """Return the root of the git repository containing the cwd.

    Raises:
        GuardError: If the cwd is not inside a git repository.
    """
    raw: bytes = run_git(Path.cwd(), ["rev-parse", "--show-toplevel"])
    return Path(raw.decode("utf-8").strip())


def resolve_commit(repo: Path, ref: str) -> str:
    """Return the full commit SHA a ref points to.

    Raises:
        GuardError: If the ref does not name a commit.
    """
    raw: bytes = run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    return raw.decode("utf-8").strip()


def dirty_paths(repo: Path, exclude_prefix: str | None) -> set[str]:
    """Return every path that differs from HEAD, untracked files included.

    Args:
        repo: The repository root.
        exclude_prefix: A repo-relative directory to leave out (the
            pipeline's own output directory), or None to keep all.

    Returns:
        Repo-relative paths, minus cache artifacts and the excluded
        directory. Ignored files are not included.

    Raises:
        GuardError: If git status fails.
    """
    raw: bytes = run_git(
        repo,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
    )
    tokens: list[str] = raw.decode("utf-8", errors="surrogateescape").split(
        "\0",
    )
    paths: set[str] = set()
    index: int = 0
    while index < len(tokens):
        token: str = tokens[index]
        index += 1
        if not token:
            continue

        paths.add(token[3:])
        if token[0] in RENAME_OR_COPY_CODES:
            paths.add(tokens[index])
            index += 1

    return {
        path
        for path in paths
        if not is_artifact_path(path) and not _is_under(path, exclude_prefix)
    }


def untracked_paths(repo: Path, exclude_prefix: str | None) -> list[str]:
    """Return untracked, non-ignored files, minus the excluded directory.

    Raises:
        GuardError: If git ls-files fails.
    """
    raw: bytes = run_git(
        repo,
        ["ls-files", "--others", "--exclude-standard", "-z"],
    )
    paths: list[str] = raw.decode("utf-8", errors="surrogateescape").split(
        "\0",
    )
    return sorted(
        path
        for path in paths
        if path
        and not is_artifact_path(path)
        and not _is_under(path, exclude_prefix)
    )


def _status_for(code: str) -> ChangeStatus:
    if code.startswith("A"):
        return ChangeStatus.ADDED

    if code.startswith("D"):
        return ChangeStatus.DELETED

    return ChangeStatus.MODIFIED


def _changed_file(
    path: str,
    status: ChangeStatus,
    rules: PathRules,
) -> ChangedFile:
    return ChangedFile(
        path=path,
        status=status,
        is_test=rules.is_test(path),
        is_code=is_code_path(path),
    )


def changed_since_base(
    repo: Path,
    base: str,
    untracked: list[str],
    rules: PathRules,
) -> list[ChangedFile]:
    """Return every file the working tree changes relative to the base.

    Args:
        repo: The repository root.
        base: The diff base commit SHA.
        untracked: Untracked files, which count as added.
        rules: The repo's patterns for telling tests from source.

    Returns:
        Tracked changes (committed, staged, and unstaged) plus the
        untracked files, sorted by path.

    Raises:
        GuardError: If git diff fails.
    """
    raw: bytes = run_git(
        repo,
        ["diff", "--no-renames", "--name-status", "-z", base],
    )
    tokens: list[str] = [
        token
        for token in raw.decode("utf-8", errors="surrogateescape").split("\0")
        if token
    ]
    changed: dict[str, ChangedFile] = {}
    for code, path in zip(tokens[0::2], tokens[1::2]):
        changed[path] = _changed_file(path, _status_for(code), rules)

    for path in untracked:
        changed[path] = _changed_file(path, ChangeStatus.ADDED, rules)

    return [changed[path] for path in sorted(changed)]


def write_patch(
    repo: Path,
    base: str,
    untracked: list[str],
    patch_path: Path,
) -> None:
    """Write the full change under test, new files included, as a patch.

    Raises:
        GuardError: If git diff fails.
    """
    chunks: list[bytes] = [run_git(repo, ["diff", "--no-renames", base])]
    for path in untracked:
        chunks.append(
            run_git(
                repo,
                ["diff", "--no-index", "--", DEVNULL_PATH, path],
                allowed_codes=(0, DIFF_HAS_CHANGES),
            ),
        )

    patch_path.write_bytes(b"".join(chunks))


def is_in_head(repo: Path, path: str) -> bool:
    """Return True if the path exists in the HEAD commit."""
    try:
        run_git(repo, ["cat-file", "-e", f"HEAD:{path}"])
    except GuardError:
        return False

    return True


# --------------------------------------------------------------------
# Files
# --------------------------------------------------------------------

def file_digest(path: Path) -> str | None:
    """Return a SHA-256 digest of a file's current content.

    Symlinks hash their target string, not the file they point to.

    Returns:
        The hex digest, or None if nothing exists at the path.
    """
    if path.is_symlink():
        target: bytes = os.fsencode(os.readlink(path))
        return f"symlink:{hashlib.sha256(target).hexdigest()}"

    if not path.is_file():
        return None

    hasher: hashlib._Hash = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_BYTES):
            hasher.update(chunk)

    return hasher.hexdigest()


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()


def _relative_prefix(repo: Path, directory: Path) -> str | None:
    try:
        relative: Path = directory.resolve().relative_to(repo.resolve())
    except ValueError:
        return None

    return relative.as_posix()


def load_json(path: Path) -> dict[str, Any]:
    """Read a JSON object from disk.

    Raises:
        GuardError: If the file is missing, unreadable, not JSON, or
            not a JSON object.
    """
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.error("Could not read %s: %s", path, error)
        raise GuardError(f"could not read {path}: {error}") from error

    if not isinstance(data, dict):
        raise GuardError(f"{path} must contain a JSON object")

    return data


def load_snapshot(path: Path) -> Snapshot:
    """Load and parse snapshot.json.

    Raises:
        GuardError: If the file is unreadable or missing fields.
    """
    data: dict[str, Any] = load_json(path)
    try:
        return Snapshot.from_dict(data)
    except (KeyError, TypeError, ValueError) as error:
        logger.error("Malformed snapshot %s: %s", path, error)
        raise GuardError(f"malformed snapshot {path}: {error}") from error


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2))


# --------------------------------------------------------------------
# snapshot
# --------------------------------------------------------------------

def _record_dirty(repo: Path, path: str, backup_root: Path) -> DirtyFile:
    source: Path = repo / path
    digest: str | None = file_digest(source)
    if digest is None:
        return DirtyFile(path=path, sha256=None, backup=None)

    backup: Path = backup_root / path
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, backup, follow_symlinks=False)
    return DirtyFile(path=path, sha256=digest, backup=str(backup))


def cmd_snapshot(args: argparse.Namespace) -> int:
    """Record the working tree and the change under test.

    Writes snapshot.json, change.patch, and backup/ into --out.

    Raises:
        GuardError: If git fails or the base does not resolve.
    """
    repo: Path = find_repo_root()
    out_dir: Path = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    exclude: str | None = _relative_prefix(repo, out_dir)
    backup_root: Path = out_dir / BACKUP_DIR

    base: str = resolve_commit(repo, args.base)
    head: str = resolve_commit(repo, "HEAD")
    dirty: dict[str, DirtyFile] = {
        path: _record_dirty(repo, path, backup_root)
        for path in sorted(dirty_paths(repo, exclude))
    }
    untracked: list[str] = untracked_paths(repo, exclude)
    rules: PathRules = PathRules(
        test_globs=tuple(args.test_glob),
        source_globs=tuple(args.source_glob),
    )
    changed: list[ChangedFile] = changed_since_base(
        repo,
        base,
        untracked,
        rules,
    )
    write_patch(repo, base, untracked, out_dir / PATCH_FILE)

    snapshot: Snapshot = Snapshot(
        repo_root=repo,
        out_dir=out_dir,
        head=head,
        base=base,
        dirty=dirty,
        changed_files=changed,
        rules=rules,
    )
    (out_dir / SNAPSHOT_FILE).write_text(
        json.dumps(snapshot.to_dict(), indent=2),
        encoding="utf-8",
    )
    _emit({
        "status": "SNAPSHOT_TAKEN",
        "snapshot": str(out_dir / SNAPSHOT_FILE),
        "patch": str(out_dir / PATCH_FILE),
        "base": base,
        "head": head,
        "changed_code_files": [
            item.path
            for item in changed
            if item.is_code and not item.is_test
        ],
        "changed_test_files": [item.path for item in changed if item.is_test],
        "changed_other_files": [
            item.path
            for item in changed
            if not item.is_code and not item.is_test
        ],
    })
    return EXIT_PASS


# --------------------------------------------------------------------
# validate-plan: boundary parsing of the planner's JSON
# --------------------------------------------------------------------

def _get_str(
    data: dict[str, Any],
    key: str,
    where: str,
    report: Report,
) -> str | None:
    value: Any = data.get(key)
    if isinstance(value, str) and value.strip():
        return value

    report.errors.append(f"{where}: '{key}' must be a non-empty string")
    return None


def _get_list(
    data: dict[str, Any],
    key: str,
    where: str,
    report: Report,
) -> list[Any]:
    value: Any = data.get(key)
    if isinstance(value, list):
        return value

    report.errors.append(f"{where}: '{key}' must be a list")
    return []


def _get_enum(
    data: dict[str, Any],
    key: str,
    enum_type: type[Enum],
    where: str,
    report: Report,
) -> Enum | None:
    value: Any = data.get(key)
    allowed: list[str] = [member.value for member in enum_type]
    try:
        return enum_type(value)
    except ValueError:
        report.errors.append(f"{where}: '{key}' must be one of {allowed}")
        return None


def _check_framework(plan: dict[str, Any], report: Report) -> None:
    framework: Any = plan.get("framework")
    if not isinstance(framework, dict):
        report.errors.append("'framework' must be an object")
        return

    for key in ("language", "runner", "test_command"):
        _get_str(framework, key, "framework", report)

    for key in ("has_unit_tests", "has_integration_tests"):
        if not isinstance(framework.get(key), bool):
            report.errors.append(f"framework: '{key}' must be true or false")


def _check_planned_path(
    path: str,
    action: FileAction,
    snapshot: Snapshot,
    report: Report,
) -> None:
    where: str = f"test_files[{path}]"
    if not is_safe_relative(path):
        report.errors.append(f"{where}: path must be repo-relative")
        return

    if not snapshot.rules.is_test(path):
        report.errors.append(
            f"{where}: not a test path. The writer may only touch test "
            "files (tests/, test_*.py, *.test.ts, ...)",
        )

    if is_artifact_path(path):
        report.errors.append(f"{where}: is a cache or coverage artifact")

    if _is_under(path, _relative_prefix(snapshot.repo_root, snapshot.out_dir)):
        report.errors.append(f"{where}: is inside the pipeline output dir")

    exists: bool = (snapshot.repo_root / path).exists()
    if action is FileAction.CREATE and exists:
        report.errors.append(f"{where}: action is create but file exists")

    if action is FileAction.MODIFY and not exists:
        report.errors.append(f"{where}: action is modify but file is missing")


def _parse_test_file(
    raw: Any,
    snapshot: Snapshot,
    report: Report,
) -> PlannedFile | None:
    if not isinstance(raw, dict):
        report.errors.append("test_files: every entry must be an object")
        return None

    path: str | None = _get_str(raw, "path", "test_files[?]", report)
    where: str = f"test_files[{path}]"
    action: Enum | None = _get_enum(raw, "action", FileAction, where, report)
    kind: Enum | None = _get_enum(raw, "kind", TestKind, where, report)
    sources: list[Any] = _get_list(raw, "sources", where, report)
    if path is None or action is None or kind is None:
        return None

    _check_planned_path(path, action, snapshot, report)
    planned: PlannedFile = PlannedFile(
        path=path,
        action=action,
        kind=kind,
        sources=[source for source in sources if isinstance(source, str)],
    )
    _check_unit_file_scope(planned, report)
    return planned


def _check_unit_file_scope(planned: PlannedFile, report: Report) -> None:
    """Unit tests are organized one test file per source file."""
    if planned.kind is not TestKind.UNIT or len(planned.sources) == 1:
        return

    message: str = (
        f"test_files[{planned.path}]: a unit test file must cover exactly "
        f"one source file, got {len(planned.sources)}"
    )
    if planned.action is FileAction.CREATE:
        report.errors.append(message)
        return

    report.warnings.append(f"{message} (existing file, kept as is)")


def _check_mocks(test: dict[str, Any], where: str, report: Report) -> None:
    for mock in _get_list(test, "mocks", where, report):
        if not isinstance(mock, dict):
            report.errors.append(f"{where}: every mock must be an object")
            continue

        target: str | None = _get_str(mock, "target", f"{where} mock", report)
        _get_str(mock, "behavior", f"{where} mock", report)
        verify: str | None = _get_str(mock, "verify", f"{where} mock", report)
        if verify is not None and VAGUE_VERIFY.match(verify):
            report.errors.append(
                f"{where} mock {target}: verify {verify!r} is too loose; "
                "state the exact arguments and count, or 'not called'",
            )


def _check_test(
    raw: Any,
    planned_files: dict[str, PlannedFile],
    report: Report,
) -> str | None:
    if not isinstance(raw, dict):
        report.errors.append("tests: every entry must be an object")
        return None

    test_id: str | None = _get_str(raw, "id", "tests[?]", report)
    where: str = f"tests[{test_id}]"
    file_path: str | None = _get_str(raw, "file", where, report)
    for key in ("name", "target", "scenario"):
        _get_str(raw, key, where, report)

    _get_enum(raw, "kind", TestKind, where, report)
    _get_enum(raw, "category", TestCategory, where, report)
    action: Enum | None = _get_enum(raw, "action", TestAction, where, report)
    if file_path is not None and file_path not in planned_files:
        report.errors.append(f"{where}: file {file_path} is not in test_files")

    if action in (TestAction.MODIFY, TestAction.REMOVE):
        _get_str(raw, "reason", where, report)

    if action is TestAction.REMOVE:
        return test_id

    assertions: list[Any] = _get_list(raw, "assertions", where, report)
    if not assertions:
        report.errors.append(f"{where}: must state at least one assertion")

    _check_mocks(raw, where, report)
    return test_id


def _check_coverage(
    plan: dict[str, Any],
    planned_files: dict[str, PlannedFile],
    snapshot: Snapshot,
    report: Report,
) -> None:
    covered: set[str] = {
        source
        for planned in planned_files.values()
        for source in planned.sources
    }
    skipped: set[str] = set()
    for entry in _get_list(plan, "not_tested", "plan", report):
        if not isinstance(entry, dict):
            report.errors.append("not_tested: every entry must be an object")
            continue

        path: str | None = _get_str(entry, "path", "not_tested", report)
        reason: str | None = _get_str(entry, "reason", "not_tested", report)
        if path is not None and reason is not None:
            skipped.add(path)

    for changed in snapshot.changed_files:
        is_source: bool = changed.is_code and not changed.is_test
        if not is_source or changed.status is ChangeStatus.DELETED:
            continue

        if changed.path not in covered and changed.path not in skipped:
            report.errors.append(
                f"coverage: changed source file {changed.path} is neither "
                "a source of a planned test file nor listed in not_tested",
            )


def _check_unit_bulk(
    planned_files: dict[str, PlannedFile],
    tests: list[Any],
    report: Report,
) -> None:
    kinds: list[Any] = [
        test.get("kind") for test in tests if isinstance(test, dict)
    ]
    unit_count: int = kinds.count(TestKind.UNIT.value)
    integration_count: int = kinds.count(TestKind.INTEGRATION.value)
    if integration_count > unit_count:
        report.warnings.append(
            f"plan has more integration tests ({integration_count}) than "
            f"unit tests ({unit_count}); the rules want unit tests to be "
            "the bulk",
        )


def validate_plan(plan: dict[str, Any], snapshot: Snapshot) -> Report:
    """Check a test plan against the rules and the change under test.

    Returns:
        The errors (which make the plan invalid) and warnings found.
    """
    report: Report = Report()
    if plan.get("schema") != SCHEMA_VERSION:
        report.errors.append(f"'schema' must be {SCHEMA_VERSION}")

    status: Enum | None = _get_enum(plan, "status", PlanStatus, "plan", report)
    _check_framework(plan, report)
    planned_files: dict[str, PlannedFile] = {}
    for raw in _get_list(plan, "test_files", "plan", report):
        planned: PlannedFile | None = _parse_test_file(raw, snapshot, report)
        if planned is not None:
            planned_files[planned.path] = planned

    tests: list[Any] = _get_list(plan, "tests", "plan", report)
    test_ids: list[str | None] = [
        _check_test(raw, planned_files, report) for raw in tests
    ]
    known_ids: list[str] = [test_id for test_id in test_ids if test_id]
    if len(known_ids) != len(set(known_ids)):
        report.errors.append("tests: every 'id' must be unique")

    if status is PlanStatus.PLANNED and not tests:
        report.errors.append("status is PLANNED but 'tests' is empty")

    _check_coverage(plan, planned_files, snapshot, report)
    _check_unit_bulk(planned_files, tests, report)
    return report


def cmd_validate_plan(args: argparse.Namespace) -> int:
    """Validate the planner's test plan and print the verdict.

    Raises:
        GuardError: If the snapshot or plan cannot be read.
    """
    snapshot: Snapshot = load_snapshot(Path(args.snapshot))
    plan: dict[str, Any] = load_json(Path(args.plan))
    report: Report = validate_plan(plan, snapshot)
    is_valid: bool = not report.errors
    _emit({
        "status": "VALID" if is_valid else "INVALID",
        "errors": report.errors,
        "warnings": report.warnings,
    })
    return EXIT_PASS if is_valid else EXIT_FAIL


# --------------------------------------------------------------------
# check: file guard and writer-result coverage
# --------------------------------------------------------------------

def _changed_since_snapshot(snapshot: Snapshot) -> list[str]:
    exclude: str | None = _relative_prefix(snapshot.repo_root, snapshot.out_dir)
    now_dirty: set[str] = dirty_paths(snapshot.repo_root, exclude)
    changed: list[str] = []
    for path in sorted(now_dirty | set(snapshot.dirty)):
        recorded: DirtyFile | None = snapshot.dirty.get(path)
        if recorded is None:
            changed.append(path)
            continue

        current: str | None = file_digest(snapshot.repo_root / path)
        if current != recorded.sha256:
            changed.append(path)

    return changed


def _restore_from_backup(target: Path, recorded: DirtyFile) -> None:
    _remove(target)
    if recorded.backup is None:
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(recorded.backup, target, follow_symlinks=False)


def _restore_from_head(repo: Path, path: str) -> None:
    if not is_in_head(repo, path):
        _remove(repo / path)
        return

    run_git(repo, ["restore", "--source=HEAD", "--worktree", "--", path])


def restore(snapshot: Snapshot, path: str) -> bool:
    """Put one file back exactly as it was at snapshot time.

    A file that matched HEAD is restored from HEAD; a file that was
    already modified or untracked is restored from its backup; a file
    that did not exist is deleted.

    Returns:
        True if the file was restored, False if restoring failed (the
        failure is logged).
    """
    recorded: DirtyFile | None = snapshot.dirty.get(path)
    try:
        if recorded is not None:
            _restore_from_backup(snapshot.repo_root / path, recorded)
        else:
            _restore_from_head(snapshot.repo_root, path)
    except (OSError, GuardError) as error:
        logger.error("Could not restore %s: %s", path, error)
        return False

    return True


def _planned_paths(plan: dict[str, Any]) -> set[str]:
    test_files: Any = plan.get("test_files")
    if not isinstance(test_files, list):
        raise GuardError("plan 'test_files' must be a list")

    return {
        entry["path"]
        for entry in test_files
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    }


def _planned_test_ids(plan: dict[str, Any]) -> set[str]:
    tests: Any = plan.get("tests")
    if not isinstance(tests, list):
        raise GuardError("plan 'tests' must be a list")

    return {
        entry["id"]
        for entry in tests
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }


def _check_result_entry(
    entry: Any,
    planned_ids: set[str],
    counts: dict[str, int],
    report: Report,
) -> str | None:
    if not isinstance(entry, dict):
        report.errors.append("result tests: every entry must be an object")
        return None

    test_id: Any = entry.get("id")
    where: str = f"result tests[{test_id}]"
    if test_id not in planned_ids:
        report.errors.append(f"{where}: not a planned test id")

    status: Enum | None = _get_enum(entry, "status", WriterStatus, where, report)
    if status is None:
        return test_id

    counts[status.value] = counts.get(status.value, 0) + 1
    if status is not WriterStatus.PASS:
        _get_str(entry, "detail", where, report)

    return test_id


def check_result(
    result: dict[str, Any],
    planned_ids: set[str],
    allowed: set[str],
    report: Report,
) -> dict[str, int]:
    """Check the writer reported on every planned test, and only those.

    Returns:
        How many tests the writer reported under each status.
    """
    if result.get("status") != "WRITTEN":
        report.errors.append(
            f"writer status is {result.get('status')!r}, not 'WRITTEN'",
        )

    counts: dict[str, int] = {}
    reported: list[str | None] = [
        _check_result_entry(entry, planned_ids, counts, report)
        for entry in _get_list(result, "tests", "result", report)
    ]
    reported_ids: list[str] = [test_id for test_id in reported if test_id]
    if len(reported_ids) != len(set(reported_ids)):
        report.errors.append("result tests: a test id is reported twice")

    missing: list[str] = sorted(planned_ids - set(reported_ids))
    if missing:
        report.errors.append(f"writer did not report on tests: {missing}")

    for path in _get_list(result, "files_written", "result", report):
        if path not in allowed:
            report.errors.append(f"writer claims an unplanned file: {path}")

    return counts


def _classify_changes(
    changed: list[str],
    allowed: set[str],
    rules: PathRules,
) -> tuple[list[str], list[tuple[str, ViolationKind]]]:
    allowed_changes: list[str] = []
    violations: list[tuple[str, ViolationKind]] = []
    for path in changed:
        if path in allowed:
            allowed_changes.append(path)
            continue

        kind: ViolationKind = (
            ViolationKind.UNPLANNED_TEST
            if rules.is_test(path)
            else ViolationKind.SOURCE
        )
        violations.append((path, kind))

    return allowed_changes, violations


def _check_head(snapshot: Snapshot, report: Report) -> bool:
    """Report an error if HEAD moved since the snapshot.

    Returns:
        True if HEAD moved.
    """
    head: str = resolve_commit(snapshot.repo_root, "HEAD")
    if head == snapshot.head:
        return False

    report.errors.append(
        f"HEAD moved from {snapshot.head} to {head}: the agent must "
        "never commit, reset, or switch branches. Not auto-reverted.",
    )
    return True


def _handle_violations(
    snapshot: Snapshot,
    flagged: list[tuple[str, ViolationKind]],
    report: Report,
    *,
    should_restore: bool,
) -> list[Violation]:
    """Report each flagged file, and revert it when should_restore is set."""
    violations: list[Violation] = [
        Violation(
            path=path,
            kind=kind,
            restored=should_restore and restore(snapshot, path),
        )
        for path, kind in flagged
    ]
    for violation in violations:
        report.errors.append(
            f"{violation.kind.value} file changed: {violation.path}",
        )

    return violations


def cmd_check(args: argparse.Namespace) -> int:
    """Flag (and optionally revert) every non-test change since snapshot.

    Raises:
        GuardError: If an input cannot be read or git fails.
    """
    snapshot: Snapshot = load_snapshot(Path(args.snapshot))
    plan: dict[str, Any] = load_json(Path(args.plan))
    allowed: set[str] = _planned_paths(plan)
    report: Report = Report()

    is_head_moved: bool = _check_head(snapshot, report)

    allowed_changes: list[str]
    flagged: list[tuple[str, ViolationKind]]
    allowed_changes, flagged = _classify_changes(
        _changed_since_snapshot(snapshot),
        allowed,
        snapshot.rules,
    )
    violations: list[Violation] = _handle_violations(
        snapshot,
        flagged,
        report,
        should_restore=args.restore,
    )

    counts: dict[str, int] = {}
    if args.result:
        counts = check_result(
            load_json(Path(args.result)),
            _planned_test_ids(plan),
            allowed,
            report,
        )

    is_clean: bool = not report.errors
    _emit({
        "status": "PASS" if is_clean else "FAIL",
        "head_moved": is_head_moved,
        "allowed_changes": allowed_changes,
        "violations": [violation.to_dict() for violation in violations],
        "test_status_counts": counts,
        "errors": report.errors,
        "warnings": report.warnings,
    })
    return EXIT_PASS if is_clean else EXIT_FAIL


def cmd_check_source(args: argparse.Namespace) -> int:
    """Flag (and optionally revert) every test file changed since snapshot.

    Raises:
        GuardError: If the snapshot cannot be read or git fails.
    """
    snapshot: Snapshot = load_snapshot(Path(args.snapshot))
    report: Report = Report()
    is_head_moved: bool = _check_head(snapshot, report)
    changed: list[str] = _changed_since_snapshot(snapshot)
    violations: list[Violation] = _handle_violations(
        snapshot,
        [
            (path, ViolationKind.TEST)
            for path in changed
            if snapshot.rules.is_test(path)
        ],
        report,
        should_restore=args.restore,
    )
    is_clean: bool = not report.errors
    _emit({
        "status": "PASS" if is_clean else "FAIL",
        "head_moved": is_head_moved,
        "allowed_changes": [
            path for path in changed if not snapshot.rules.is_test(path)
        ],
        "violations": [violation.to_dict() for violation in violations],
        "errors": report.errors,
        "warnings": report.warnings,
    })
    return EXIT_PASS if is_clean else EXIT_FAIL


# --------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for every subcommand."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Guard and plan checks for the write-tests pipeline.",
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = (
        parser.add_subparsers(dest="command", required=True)
    )

    snapshot: argparse.ArgumentParser = commands.add_parser("snapshot")
    snapshot.add_argument("--base", required=True)
    snapshot.add_argument("--out", required=True)
    snapshot.add_argument("--test-glob", action="append", default=[])
    snapshot.add_argument("--source-glob", action="append", default=[])
    snapshot.set_defaults(handler=cmd_snapshot)

    validate: argparse.ArgumentParser = commands.add_parser("validate-plan")
    validate.add_argument("--snapshot", required=True)
    validate.add_argument("--plan", required=True)
    validate.set_defaults(handler=cmd_validate_plan)

    check: argparse.ArgumentParser = commands.add_parser("check")
    check.add_argument("--snapshot", required=True)
    check.add_argument("--plan", required=True)
    check.add_argument("--result")
    check.add_argument("--restore", action="store_true")
    check.set_defaults(handler=cmd_check)

    source: argparse.ArgumentParser = commands.add_parser("check-source")
    source.add_argument("--snapshot", required=True)
    source.add_argument("--restore", action="store_true")
    source.set_defaults(handler=cmd_check_source)
    return parser


def main() -> int:
    """Run the requested subcommand and return its exit code."""
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    args: argparse.Namespace = build_parser().parse_args()
    try:
        return args.handler(args)
    except GuardError as error:
        logger.error("Bad input: %s", error)
        _emit({"status": "BAD_INPUT", "errors": [str(error)]})
        return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
