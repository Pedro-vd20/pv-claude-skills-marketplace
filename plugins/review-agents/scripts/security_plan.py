#!/usr/bin/env python3
"""Plan how a code change is split into security-review areas.

Deterministic companion to the security-review pipeline. It measures the
reviewable size of a diff, decides whether the diff must be split, and
groups the changed files into areas that one reviewer can handle well:

- Infrastructure and supply-chain files (IaC, CI, containers, manifests,
  lockfiles) form their own area(s), because they share little context
  with application code.
- Application code is grouped by module (the nearest package manifest)
  and top-level source directory, then packed in path order into areas
  under a size budget. A directory group is never split unless it alone
  exceeds the budget.

Generated files, docs, tests and binaries are excluded from the size and
from the areas, and listed with a reason. The plan also records a digest
of the diff so the coverage gate can detect code that changed after
review. Nothing in the repository is modified.

Budgets come from `.claude/security-review.json` in the target repo, if
present:

    {"max_lines_per_area": 1500, "max_files_per_area": 30,
     "exclude": ["migrations/*.sql"]}

Usage:
    security_plan.py [--base REF] [--config PATH] [--out PATH] [--summary]

Exit codes: 0 success, 1 planning failed, 2 usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import functools
import hashlib
import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any


logger: logging.Logger = logging.getLogger("security_plan")

PLAN_VERSION: int = 1
DEFAULT_MAX_LINES_PER_AREA: int = 1500
DEFAULT_MAX_FILES_PER_AREA: int = 30
MAX_CONTEXT_FILES: int = 20
MAX_LABEL_KEYS: int = 3
GENERATED_SNIFF_BYTES: int = 2048
INFRA_GROUP_KEY: str = "infra"
ROOT_GROUP_KEY: str = "(root)"
CONFIG_RELATIVE_PATH: str = ".claude/security-review.json"
DEFAULT_BRANCH_CANDIDATES: tuple[str, ...] = (
    "main",
    "master",
    "origin/main",
    "origin/master",
)

LOCKFILE_NAMES: frozenset[str] = frozenset({
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "uv.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
    "gradle.lockfile",
})
MANIFEST_GLOBS: tuple[str, ...] = (
    "package.json",
    "requirements*.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "go.mod",
    "Cargo.toml",
    "Gemfile",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
)
PACKAGE_MARKERS: tuple[str, ...] = (
    "package.json",
    "pyproject.toml",
    "setup.py",
    "go.mod",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Gemfile",
    "composer.json",
)
SOURCE_ROOT_DIRS: frozenset[str] = frozenset({
    "src",
    "lib",
    "app",
    "internal",
    "pkg",
    "source",
})
INFRA_NAME_GLOBS: tuple[str, ...] = (
    "Dockerfile*",
    "Containerfile*",
    "*.dockerfile",
    "docker-compose*.yml",
    "docker-compose*.yaml",
    "compose*.yml",
    "compose*.yaml",
    "*.tf",
    "*.tfvars",
    "*.hcl",
    "Jenkinsfile",
    ".gitlab-ci.yml",
    "serverless.yml",
    "serverless.yaml",
)
INFRA_CONTENT_SUFFIXES: tuple[str, ...] = (".yml", ".yaml", ".json")

INFRA_DIR_PATTERN: re.Pattern[str] = re.compile(
    r"(^|/)(\.github/workflows|\.circleci|k8s|kubernetes|helm|charts"
    r"|terraform|infra|infrastructure|deploy|deployment|cloudformation"
    r"|iam|ansible)/"
)
# Kubernetes manifests, CloudFormation templates, and IAM policy documents.
INFRA_CONTENT_PATTERN: re.Pattern[str] = re.compile(
    r'^\s*(apiVersion:|AWSTemplateFormatVersion'
    r'|"?Version"?\s*:\s*"?2012-10-17)',
    re.MULTILINE,
)
GENERATED_PATH_PATTERN: re.Pattern[str] = re.compile(
    r"(^|/)(vendor|node_modules|dist|build|generated|__generated__)/"
    r"|\.min\.(js|css)$|_pb2(_grpc)?\.py$|\.pb\.go$|\.generated\.\w+$"
)
GENERATED_MARKER_PATTERN: re.Pattern[str] = re.compile(
    r"@generated|Code generated .* DO NOT EDIT"
)
DOCS_PATTERN: re.Pattern[str] = re.compile(
    r"\.(md|rst|adoc)$|(^|/)docs?/|(^|/)(LICENSE|CHANGELOG|AUTHORS)[^/]*$"
)
TEST_PATTERN: re.Pattern[str] = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs|testdata|fixtures)/"
    r"|(^|/)test_[^/]*\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$"
    r"|Test\.java$"
)
# Files that typically hold the repo's security machinery: auth,
# middleware, permissions, policies, routing.
CONTEXT_PATTERN: re.Pattern[str] = re.compile(
    r"(^|[/_.-])(auth\w*|middlewares?|permissions?|polic(y|ies)|rbac|acls?"
    r"|guards?|sessions?|security|routes?|router|routing|urls)([/_.-]|$)",
    re.IGNORECASE,
)


class FileClass(Enum):
    """How a changed file is treated by the planner."""

    APP = "app"
    INFRA = "infra"
    LOCKFILE = "lockfile"
    EXCLUDED = "excluded"


class ExcludeReason(Enum):
    """Why a changed file is left out of review areas."""

    GENERATED = "generated"
    DOCS = "docs"
    TEST = "test"
    BINARY = "binary"
    CONFIG = "excluded-by-config"


class AreaKind(Enum):
    """What an area contains. ALL is used when no split is needed."""

    ALL = "all"
    APP = "app"
    INFRA = "infra"


class PlanError(Exception):
    """Raised when a plan cannot be produced (git or config failure)."""


@dataclass(frozen=True)
class Budget:
    """Maximum size of one review area."""

    max_lines_per_area: int
    max_files_per_area: int

    def to_dict(self) -> dict[str, int]:
        return {
            "max_lines_per_area": self.max_lines_per_area,
            "max_files_per_area": self.max_files_per_area,
        }


@dataclass(frozen=True)
class Config:
    """Planner settings read from the target repo."""

    budget: Budget
    exclude_globs: tuple[str, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        """Build a config from parsed JSON, applying defaults.

        Args:
            data: The parsed config file contents.

        Returns:
            The validated config.

        Raises:
            PlanError: If a budget is not a positive integer or the
                exclude list is not a list of strings.
        """
        max_lines: Any = data.get(
            "max_lines_per_area",
            DEFAULT_MAX_LINES_PER_AREA,
        )
        max_files: Any = data.get(
            "max_files_per_area",
            DEFAULT_MAX_FILES_PER_AREA,
        )
        excludes: Any = data.get("exclude", [])
        if not _is_positive_int(max_lines) or not _is_positive_int(max_files):
            raise PlanError("budgets must be positive integers")
        if not isinstance(excludes, list):
            raise PlanError("exclude must be a list of glob strings")
        if not all(isinstance(glob, str) for glob in excludes):
            raise PlanError("exclude must be a list of glob strings")

        return cls(
            budget=Budget(
                max_lines_per_area=max_lines,
                max_files_per_area=max_files,
            ),
            exclude_globs=tuple(excludes),
        )


@dataclass(frozen=True)
class ChangedFile:
    """One file touched by the change, with its line counts."""

    path: str
    added: int
    deleted: int
    is_deleted_file: bool
    is_binary: bool

    @property
    def lines(self) -> int:
        return self.added + self.deleted


@dataclass(frozen=True)
class ClassifiedFile:
    """A changed file plus how the planner treats it."""

    change: ChangedFile
    file_class: FileClass
    exclude_reason: ExcludeReason | None
    group_key: str

    @property
    def weight(self) -> int:
        """Lines counted toward the budget (lockfiles count as zero)."""
        if self.file_class in (FileClass.LOCKFILE, FileClass.EXCLUDED):
            return 0
        return self.change.lines

    @property
    def counts_as_file(self) -> bool:
        """Whether the file counts toward the per-area file budget."""
        return self.file_class in (FileClass.APP, FileClass.INFRA)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.change.path,
            "class": self.file_class.value,
            "added": self.change.added,
            "deleted": self.change.deleted,
            "deleted_file": self.change.is_deleted_file,
        }


@dataclass
class Unit:
    """A set of files that is packed into areas as one piece."""

    key: str
    files: list[ClassifiedFile]

    @property
    def lines(self) -> int:
        return sum(item.weight for item in self.files)

    @property
    def file_count(self) -> int:
        return sum(1 for item in self.files if item.counts_as_file)


@dataclass(frozen=True)
class AreaSpec:
    """The units assigned to one area, before it is numbered."""

    kind: AreaKind
    units: tuple[Unit, ...]


@dataclass(frozen=True)
class Area:
    """One review area: the files a single reviewer is responsible for."""

    area_id: str
    kind: AreaKind
    keys: tuple[str, ...]
    files: tuple[ClassifiedFile, ...]

    @property
    def label(self) -> str:
        """A short human-readable description of the area's contents."""
        shown: list[str] = list(self.keys[:MAX_LABEL_KEYS])
        hidden_count: int = len(self.keys) - len(shown)
        suffix: str = f" (+{hidden_count} more)" if hidden_count > 0 else ""
        return ", ".join(shown) + suffix

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.area_id,
            "kind": self.kind.value,
            "label": self.label,
            "lines": sum(item.weight for item in self.files),
            "file_count": sum(1 for item in self.files if item.counts_as_file),
            "files": [item.to_dict() for item in self.files],
        }


@dataclass(frozen=True)
class Plan:
    """The full review plan for one diff."""

    base: str
    head: str
    diff_digest: str
    budget: Budget
    needs_split: bool
    reviewable_lines: int
    reviewable_files: int
    areas: tuple[Area, ...]
    excluded: tuple[ClassifiedFile, ...]
    context_files: tuple[str, ...]
    all_changed_files: tuple[str, ...]

    def summary(self) -> dict[str, Any]:
        """Return the compact form used by the reviewer's size guard."""
        return {
            "needs_split": self.needs_split,
            "reviewable_lines": self.reviewable_lines,
            "reviewable_files": self.reviewable_files,
            "area_count": len(self.areas),
            "budget": self.budget.to_dict(),
            "base": self.base,
            "diff_digest": self.diff_digest,
        }

    def to_dict(self) -> dict[str, Any]:
        excluded: list[dict[str, str]] = [
            {"path": item.change.path, "reason": _reason_value(item)}
            for item in self.excluded
        ]
        return {
            "version": PLAN_VERSION,
            "base": self.base,
            "head": self.head,
            "diff_digest": self.diff_digest,
            "budget": self.budget.to_dict(),
            "needs_split": self.needs_split,
            "totals": {
                "reviewable_lines": self.reviewable_lines,
                "reviewable_files": self.reviewable_files,
                "excluded_files": len(self.excluded),
            },
            "areas": [area.to_dict() for area in self.areas],
            "excluded": excluded,
            "context_files": list(self.context_files),
            "all_changed_files": list(self.all_changed_files),
        }


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _reason_value(item: ClassifiedFile) -> str:
    if item.exclude_reason is None:
        return ""
    return item.exclude_reason.value


# --- git -------------------------------------------------------------------


def run_git(repo_root: Path, args: list[str]) -> str:
    """Run a git command in the repo and return its stdout.

    Args:
        repo_root: Directory to run git in.
        args: Arguments after `git`.

    Returns:
        The command's standard output.

    Raises:
        PlanError: If git exits non-zero or cannot be started.
    """
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            check=True,
            encoding="utf-8",
            errors="surrogateescape",
        )
    except subprocess.CalledProcessError as error:
        logger.error("git %s failed: %s", " ".join(args), error.stderr.strip())
        raise PlanError(f"git {args[0]} failed") from error
    except FileNotFoundError as error:
        logger.error("git is not installed: %s", error)
        raise PlanError("git is not installed") from error
    return completed.stdout


def run_git_optional(repo_root: Path, args: list[str]) -> str | None:
    """Run a git command whose failure is an expected outcome.

    Returns:
        The stripped stdout, or None if git exited non-zero.
    """
    completed: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        check=False,
        encoding="utf-8",
        errors="surrogateescape",
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def find_repo_root(start: Path) -> Path:
    """Return the top-level directory of the git repo containing start.

    Raises:
        PlanError: If start is not inside a git repository.
    """
    return Path(run_git(start, ["rev-parse", "--show-toplevel"]).strip())


def resolve_base(repo_root: Path, base_ref: str | None) -> str:
    """Resolve the diff base to a commit SHA.

    Args:
        repo_root: The repository root.
        base_ref: An explicit base ref, or None to use the merge-base of
            HEAD with the default branch.

    Returns:
        The full SHA of the base commit.

    Raises:
        PlanError: If no default branch exists or the ref is not a commit.
    """
    ref: str = base_ref if base_ref else _default_merge_base(repo_root)
    return run_git(
        repo_root,
        ["rev-parse", "--verify", f"{ref}^{{commit}}"],
    ).strip()


def _default_merge_base(repo_root: Path) -> str:
    branch: str | None = run_git_optional(
        repo_root,
        ["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
    )
    candidates: list[str] = [branch] if branch else []
    candidates.extend(DEFAULT_BRANCH_CANDIDATES)
    for candidate in candidates:
        merge_base: str | None = run_git_optional(
            repo_root,
            ["merge-base", "HEAD", candidate],
        )
        if merge_base:
            return merge_base
    raise PlanError("cannot find a default branch; pass --base")


def list_untracked(
    repo_root: Path,
    ignored_dirs: tuple[Path, ...] = (),
) -> list[str]:
    """Return untracked, non-ignored file paths, sorted.

    Args:
        repo_root: The repository root.
        ignored_dirs: Directories whose untracked files are skipped,
            such as the pipeline's own artifact directory when it lives
            inside the repo.
    """
    output: str = run_git(
        repo_root,
        ["ls-files", "--others", "--exclude-standard", "-z"],
    )
    return sorted(
        path
        for path in output.split("\0")
        if path and not _is_under_any(repo_root / path, ignored_dirs)
    )


def _is_under_any(path: Path, directories: tuple[Path, ...]) -> bool:
    resolved: Path = path.resolve()
    return any(
        resolved == directory or directory in resolved.parents
        for directory in directories
    )


def compute_diff_digest(
    repo_root: Path,
    base: str,
    ignored_dirs: tuple[Path, ...] = (),
) -> str:
    """Hash the full change (base to working tree, plus untracked files).

    The gate recomputes this to detect code that changed after review.

    Args:
        repo_root: The repository root.
        base: The diff base commit.
        ignored_dirs: Resolved directories whose untracked files are left
            out of the hash (the pipeline's artifact directory).

    Returns:
        A hex SHA-256 digest.

    Raises:
        PlanError: If git fails.
    """
    digest: hashlib._Hash = hashlib.sha256()
    patch: str = run_git(
        repo_root,
        ["diff", "--no-renames", "--binary", base],
    )
    digest.update(patch.encode("utf-8", errors="surrogateescape"))
    for path in list_untracked(repo_root, ignored_dirs):
        digest.update(path.encode("utf-8", errors="surrogateescape"))
        digest.update(_read_bytes(repo_root / path))
    return digest.hexdigest()


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        logger.warning("Cannot read %s: %s", path, error)
        return b""


# --- changed files -----------------------------------------------------------


def list_changed_files(
    repo_root: Path,
    base: str,
    ignored_dirs: tuple[Path, ...] = (),
) -> list[ChangedFile]:
    """List every file the change touches, including untracked files.

    Raises:
        PlanError: If git fails.
    """
    numstat: str = run_git(
        repo_root,
        ["diff", "--no-renames", "--numstat", "-z", base],
    )
    tracked: list[ChangedFile] = [
        _parse_numstat_entry(entry, repo_root)
        for entry in numstat.split("\0")
        if entry.strip()
    ]
    untracked: list[ChangedFile] = [
        _untracked_change(path, repo_root)
        for path in list_untracked(repo_root, ignored_dirs)
    ]
    return sorted(tracked + untracked, key=lambda item: item.path)


def _parse_numstat_entry(entry: str, repo_root: Path) -> ChangedFile:
    added_text: str
    deleted_text: str
    path: str
    added_text, deleted_text, path = entry.strip("\n").split("\t", 2)
    is_binary: bool = added_text == "-"
    return ChangedFile(
        path=path,
        added=0 if is_binary else int(added_text),
        deleted=0 if is_binary else int(deleted_text),
        is_deleted_file=not (repo_root / path).exists(),
        is_binary=is_binary,
    )


def _untracked_change(path: str, repo_root: Path) -> ChangedFile:
    content: bytes = _read_bytes(repo_root / path)
    is_binary: bool = b"\0" in content[:GENERATED_SNIFF_BYTES]
    return ChangedFile(
        path=path,
        added=0 if is_binary else content.count(b"\n"),
        deleted=0,
        is_deleted_file=False,
        is_binary=is_binary,
    )


# --- classification ----------------------------------------------------------


def classify(
    change: ChangedFile,
    repo_root: Path,
    config: Config,
) -> ClassifiedFile:
    """Decide whether a file is excluded, infra, a lockfile, or app code."""
    reason: ExcludeReason | None = _exclude_reason(change, repo_root, config)
    if reason is not None:
        return ClassifiedFile(change, FileClass.EXCLUDED, reason, "")

    file_class: FileClass = _file_class(change, repo_root)
    group_key: str = _group_key(change.path, repo_root, file_class)
    return ClassifiedFile(change, file_class, None, group_key)


def _exclude_reason(
    change: ChangedFile,
    repo_root: Path,
    config: Config,
) -> ExcludeReason | None:
    path: str = change.path
    if any(fnmatch.fnmatch(path, glob) for glob in config.exclude_globs):
        return ExcludeReason.CONFIG
    if change.is_binary:
        return ExcludeReason.BINARY
    if GENERATED_PATH_PATTERN.search(path):
        return ExcludeReason.GENERATED
    if DOCS_PATTERN.search(path):
        return ExcludeReason.DOCS
    if TEST_PATTERN.search(path):
        return ExcludeReason.TEST
    if _has_generated_marker(repo_root / path):
        return ExcludeReason.GENERATED
    return None


def _has_generated_marker(path: Path) -> bool:
    head: bytes = _read_head(path)
    text: str = head.decode("utf-8", errors="replace")
    return GENERATED_MARKER_PATTERN.search(text) is not None


def _read_head(path: Path) -> bytes:
    if not path.is_file():
        return b""
    try:
        with path.open("rb") as handle:
            return handle.read(GENERATED_SNIFF_BYTES)
    except OSError as error:
        logger.warning("Cannot read %s: %s", path, error)
        return b""


def _file_class(change: ChangedFile, repo_root: Path) -> FileClass:
    name: str = PurePosixPath(change.path).name
    if name in LOCKFILE_NAMES:
        return FileClass.LOCKFILE
    if any(fnmatch.fnmatch(name, glob) for glob in MANIFEST_GLOBS):
        return FileClass.INFRA
    if any(fnmatch.fnmatch(name, glob) for glob in INFRA_NAME_GLOBS):
        return FileClass.INFRA
    if INFRA_DIR_PATTERN.search(change.path):
        return FileClass.INFRA
    if _has_infra_content(change.path, repo_root):
        return FileClass.INFRA
    return FileClass.APP


def _has_infra_content(path: str, repo_root: Path) -> bool:
    if not path.endswith(INFRA_CONTENT_SUFFIXES):
        return False
    head: bytes = _read_head(repo_root / path)
    text: str = head.decode("utf-8", errors="replace")
    return INFRA_CONTENT_PATTERN.search(text) is not None


def _group_key(path: str, repo_root: Path, file_class: FileClass) -> str:
    if file_class is not FileClass.APP:
        return INFRA_GROUP_KEY

    file_path: PurePosixPath = PurePosixPath(path)
    module: str = _module_root(_parent_dir(path), str(repo_root))
    relative: PurePosixPath = _relative_to_module(file_path, module)
    key_dirs: list[str] = _key_dirs(list(relative.parts[:-1]))
    prefix: list[str] = [] if module == "." else [module]
    key: str = "/".join(prefix + key_dirs)
    return key if key else ROOT_GROUP_KEY


@functools.lru_cache(maxsize=None)
def _module_root(directory: str, repo_root: str) -> str:
    """Return the nearest directory at or above `directory` with a manifest."""
    candidates: list[PurePosixPath] = [PurePosixPath(directory)]
    candidates.extend(PurePosixPath(directory).parents)
    for candidate in candidates:
        if _has_package_marker(Path(repo_root) / candidate):
            return str(candidate)
    return "."


def _parent_dir(path: str) -> str:
    return str(PurePosixPath(path).parent)


def _has_package_marker(directory: Path) -> bool:
    return any((directory / marker).is_file() for marker in PACKAGE_MARKERS)


def _relative_to_module(path: PurePosixPath, module: str) -> PurePosixPath:
    if module == ".":
        return path
    return path.relative_to(module)


def _key_dirs(directories: list[str]) -> list[str]:
    """Pick the directories that name a group: e.g. src/orders, or api."""
    if not directories:
        return []
    if directories[0] in SOURCE_ROOT_DIRS and len(directories) > 1:
        return directories[:2]
    return directories[:1]


# --- packing -----------------------------------------------------------------


def build_units(files: list[ClassifiedFile]) -> list[Unit]:
    """Group files by group key, in path order."""
    grouped: dict[str, list[ClassifiedFile]] = {}
    for item in files:
        grouped.setdefault(item.group_key, []).append(item)
    return [Unit(key=key, files=grouped[key]) for key in sorted(grouped)]


def _fits(unit: Unit, budget: Budget) -> bool:
    return (unit.lines <= budget.max_lines_per_area
            and unit.file_count <= budget.max_files_per_area)


def split_oversized(unit: Unit, budget: Budget) -> list[Unit]:
    """Split a unit that exceeds the budget into path-ordered chunks.

    A single file larger than the budget becomes its own chunk.

    Returns:
        The unit itself if it fits, otherwise its chunks labeled
        "key (part i/n)".
    """
    if _fits(unit, budget):
        return [unit]

    chunks: list[list[ClassifiedFile]] = []
    current: list[ClassifiedFile] = []
    for item in sorted(unit.files, key=lambda entry: entry.change.path):
        candidate: Unit = Unit(key=unit.key, files=current + [item])
        if current and not _fits(candidate, budget):
            chunks.append(current)
            current = []
        current = current + [item]
    if current:
        chunks.append(current)

    total: int = len(chunks)
    return [
        Unit(key=f"{unit.key} (part {index}/{total})", files=chunk)
        for index, chunk in enumerate(chunks, start=1)
    ]


def pack_units(units: list[Unit], budget: Budget) -> list[tuple[Unit, ...]]:
    """Pack units into areas in path order without exceeding the budget."""
    areas: list[tuple[Unit, ...]] = []
    current: list[Unit] = []
    for unit in units:
        merged: Unit = _merge(current + [unit])
        if current and not _fits(merged, budget):
            areas.append(tuple(current))
            current = []
        current = current + [unit]
    if current:
        areas.append(tuple(current))
    return areas


def _merge(units: list[Unit]) -> Unit:
    files: list[ClassifiedFile] = [
        item
        for unit in units
        for item in unit.files
    ]
    return Unit(key="+".join(unit.key for unit in units), files=files)


def _pack_files(
    files: list[ClassifiedFile],
    budget: Budget,
) -> list[tuple[Unit, ...]]:
    units: list[Unit] = [
        chunk
        for unit in build_units(files)
        for chunk in split_oversized(unit, budget)
    ]
    return pack_units(units, budget)


def plan_areas(
    reviewable: list[ClassifiedFile],
    budget: Budget,
    *,
    needs_split: bool,
) -> list[Area]:
    """Assign reviewable files to numbered areas.

    Args:
        reviewable: Files that are not excluded.
        budget: The per-area size budget.
        needs_split: When False, everything goes into one ALL area. When
            True, infra/supply-chain files and app code are packed into
            separate areas.

    Returns:
        The areas, numbered A1..An (empty if nothing is reviewable).
    """
    if not reviewable:
        return []
    if not needs_split:
        keys: tuple[str, ...] = tuple(
            sorted({item.group_key for item in reviewable}),
        )
        return [Area("A1", AreaKind.ALL, keys, tuple(reviewable))]

    infra_files: list[ClassifiedFile] = [
        item for item in reviewable if item.file_class is not FileClass.APP
    ]
    app_files: list[ClassifiedFile] = [
        item for item in reviewable if item.file_class is FileClass.APP
    ]
    specs: list[AreaSpec] = [
        AreaSpec(AreaKind.INFRA, units)
        for units in _pack_files(infra_files, budget)
    ]
    specs.extend(
        AreaSpec(AreaKind.APP, units)
        for units in _pack_files(app_files, budget)
    )
    return [
        _area_from_spec(f"A{index}", spec)
        for index, spec in enumerate(specs, start=1)
    ]


def _area_from_spec(area_id: str, spec: AreaSpec) -> Area:
    files: tuple[ClassifiedFile, ...] = tuple(
        item
        for unit in spec.units
        for item in unit.files
    )
    keys: tuple[str, ...] = tuple(unit.key for unit in spec.units)
    return Area(area_id, spec.kind, keys, files)


# --- context files -----------------------------------------------------------


def find_context_files(
    repo_root: Path,
    reviewable: list[ClassifiedFile],
) -> list[str]:
    """List files holding security machinery relevant to the change.

    Changed files that match come first, then tracked files in the
    touched modules. Capped at MAX_CONTEXT_FILES.

    Raises:
        PlanError: If git fails.
    """
    changed: list[str] = [
        item.change.path
        for item in reviewable
        if not item.change.is_deleted_file
        and CONTEXT_PATTERN.search(item.change.path)
    ]
    modules: list[str] = sorted({
        _module_root(_parent_dir(item.change.path), str(repo_root))
        for item in reviewable
        if item.file_class is FileClass.APP
    })
    tracked: list[str] = _tracked_context_files(repo_root, modules)
    ordered: list[str] = list(dict.fromkeys(changed + tracked))
    return ordered[:MAX_CONTEXT_FILES]


def _tracked_context_files(repo_root: Path, modules: list[str]) -> list[str]:
    if not modules:
        return []
    listing: str = run_git(repo_root, ["ls-files", "-z", "--", *modules])
    return [
        path
        for path in listing.split("\0")
        if path and _is_context_candidate(path)
    ]


def _is_context_candidate(path: str) -> bool:
    if not CONTEXT_PATTERN.search(path):
        return False
    return not (TEST_PATTERN.search(path)
                or DOCS_PATTERN.search(path)
                or GENERATED_PATH_PATTERN.search(path))


# --- plan ----------------------------------------------------------------


def load_config(repo_root: Path, config_path: Path | None) -> Config:
    """Read the planner config, falling back to defaults.

    Args:
        repo_root: The repository root.
        config_path: An explicit config file, or None to use
            .claude/security-review.json in the repo if it exists.

    Returns:
        The config (defaults if no file exists).

    Raises:
        PlanError: If the file exists but is unreadable or invalid.
    """
    path: Path = config_path or repo_root / CONFIG_RELATIVE_PATH
    if not path.is_file():
        return Config.from_dict({})
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.error("Cannot read config %s: %s", path, error)
        raise PlanError(f"invalid config file {path}") from error
    if not isinstance(raw, dict):
        raise PlanError(f"config {path} must be a JSON object")
    return Config.from_dict(raw)


def build_plan(
    repo_root: Path,
    base: str,
    config: Config,
    ignored_dirs: tuple[Path, ...] = (),
) -> Plan:
    """Measure the change and assign its files to review areas.

    Args:
        repo_root: The repository root.
        base: The diff base commit.
        config: Budgets and extra excludes.
        ignored_dirs: Resolved directories whose untracked files are not
            part of the change (the pipeline's artifact directory).

    Raises:
        PlanError: If git fails.
    """
    classified: list[ClassifiedFile] = [
        classify(change, repo_root, config)
        for change in list_changed_files(repo_root, base, ignored_dirs)
    ]
    reviewable: list[ClassifiedFile] = [
        item
        for item in classified
        if item.file_class is not FileClass.EXCLUDED
    ]
    excluded: tuple[ClassifiedFile, ...] = tuple(
        item for item in classified if item.file_class is FileClass.EXCLUDED
    )
    reviewable_lines: int = sum(item.weight for item in reviewable)
    reviewable_files: int = sum(
        1 for item in reviewable if item.counts_as_file
    )
    budget: Budget = config.budget
    needs_split: bool = (reviewable_lines > budget.max_lines_per_area
                         or reviewable_files > budget.max_files_per_area)

    return Plan(
        base=base,
        head=run_git(repo_root, ["rev-parse", "HEAD"]).strip(),
        diff_digest=compute_diff_digest(repo_root, base, ignored_dirs),
        budget=budget,
        needs_split=needs_split,
        reviewable_lines=reviewable_lines,
        reviewable_files=reviewable_files,
        areas=tuple(plan_areas(reviewable, budget, needs_split=needs_split)),
        excluded=excluded,
        context_files=tuple(find_context_files(repo_root, reviewable)),
        all_changed_files=tuple(item.change.path for item in classified),
    )


# --- patches -------------------------------------------------------------


@dataclass(frozen=True)
class PatchSet:
    """Patch files written for the reviewers and verifiers to read."""

    full: Path
    by_area: dict[str, Path]

    def to_dict(self) -> dict[str, Any]:
        return {
            "full": str(self.full),
            "areas": {
                area_id: str(path) for area_id, path in self.by_area.items()
            },
        }


def untracked_patch(repo_root: Path, path: str) -> str:
    """Return a patch that adds one untracked file.

    Raises:
        PlanError: If git fails (exit status above 1; 1 means "differs").
    """
    completed: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", "diff", "--no-index", "--", "/dev/null", path],
        cwd=repo_root,
        capture_output=True,
        check=False,
        encoding="utf-8",
        errors="surrogateescape",
    )
    if completed.returncode > 1:
        logger.error(
            "git diff --no-index %s failed: %s",
            path,
            completed.stderr,
        )
        raise PlanError(f"cannot build a patch for {path}")
    return completed.stdout


def build_patch(
    repo_root: Path,
    base: str,
    paths: list[str],
    untracked: frozenset[str],
) -> str:
    """Return the diff of the given paths against base, untracked included.

    Raises:
        PlanError: If git fails.
    """
    tracked: list[str] = [
        f":(literal){path}" for path in paths if path not in untracked
    ]
    tracked_patch: str = ""
    if tracked:
        tracked_patch = run_git(
            repo_root,
            ["diff", "--no-renames", base, "--", *tracked],
        )
    added: list[str] = [
        untracked_patch(repo_root, path) for path in paths if path in untracked
    ]
    return tracked_patch + "".join(added)


def write_patches(
    repo_root: Path,
    plan: Plan,
    patch_dir: Path,
    ignored_dirs: tuple[Path, ...],
) -> PatchSet:
    """Write full.patch and one <area-id>.patch per area into patch_dir.

    Reviewers and verifiers read these instead of running git, which lets
    them work without a shell.

    Raises:
        PlanError: If git fails or the directory cannot be written.
    """
    untracked: frozenset[str] = frozenset(
        list_untracked(repo_root, ignored_dirs),
    )
    contents: dict[str, str] = {
        "full": build_patch(
            repo_root,
            plan.base,
            list(plan.all_changed_files),
            untracked,
        ),
    }
    for area in plan.areas:
        area_paths: list[str] = [item.change.path for item in area.files]
        contents[area.area_id] = build_patch(
            repo_root,
            plan.base,
            area_paths,
            untracked,
        )
    written: dict[str, Path] = _write_patch_files(patch_dir, contents)
    by_area: dict[str, Path] = {
        name: path for name, path in written.items() if name != "full"
    }
    return PatchSet(full=written["full"], by_area=by_area)


def _write_patch_files(
    patch_dir: Path,
    contents: dict[str, str],
) -> dict[str, Path]:
    try:
        patch_dir.mkdir(parents=True, exist_ok=True)
        for name, text in contents.items():
            (patch_dir / f"{name}.patch").write_text(text, encoding="utf-8")
    except OSError as error:
        logger.error("Cannot write patches to %s: %s", patch_dir, error)
        raise PlanError(f"cannot write patches to {patch_dir}") from error
    return {
        name: (patch_dir / f"{name}.patch").resolve() for name in contents
    }


def artifact_dirs(paths: list[Path | None]) -> tuple[Path, ...]:
    """Return the resolved parent directories of the given artifact files.

    Args:
        paths: Artifact file paths; None entries (not given) are skipped.
    """
    return tuple(
        sorted({path.resolve().parent for path in paths if path is not None})
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Plan security-review areas for a diff.",
    )
    parser.add_argument("--base", help="diff base ref (default: merge-base)")
    parser.add_argument("--config", type=Path, help="planner config JSON")
    parser.add_argument("--out", type=Path, help="write the plan JSON here")
    parser.add_argument(
        "--patch-dir",
        type=Path,
        help="write full.patch and one patch per area here",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print only the size summary to stdout",
    )
    return parser.parse_args(argv)


def _ignored_dirs(
    plan_path: Path | None,
    patch_dir: Path | None,
) -> tuple[Path, ...]:
    """Artifact locations that must not count as part of the change."""
    extra: tuple[Path, ...] = (patch_dir.resolve(),) if patch_dir else ()
    return tuple(sorted(set(artifact_dirs([plan_path]) + extra)))


def _maybe_write_patches(
    repo_root: Path,
    plan: Plan,
    patch_dir: Path | None,
    ignored: tuple[Path, ...],
) -> PatchSet | None:
    """Write patches if a patch directory was requested.

    Returns:
        The written patches, or None when no patch directory was given.

    Raises:
        PlanError: If writing the patches fails.
    """
    if patch_dir is None:
        return None
    return write_patches(repo_root, plan, patch_dir, ignored)


def main(argv: list[str]) -> int:
    """Run the planner CLI and return its exit code."""
    logging.basicConfig(
        level=logging.WARNING,
        format="security_plan: %(message)s",
    )
    args: argparse.Namespace = _parse_args(argv)
    ignored: tuple[Path, ...] = _ignored_dirs(args.out, args.patch_dir)
    try:
        repo_root: Path = find_repo_root(Path.cwd())
        base: str = resolve_base(repo_root, args.base)
        config: Config = load_config(repo_root, args.config)
        plan: Plan = build_plan(repo_root, base, config, ignored)
        patches: PatchSet | None = _maybe_write_patches(
            repo_root,
            plan,
            args.patch_dir,
            ignored,
        )
    except PlanError as error:
        logger.error("planning failed: %s", error)
        return 1

    plan_data: dict[str, Any] = plan.to_dict()
    if patches is not None:
        plan_data["patches"] = patches.to_dict()
    plan_json: str = json.dumps(plan_data, indent=2)
    if args.out:
        args.out.write_text(plan_json + "\n", encoding="utf-8")
    output: str = json.dumps(plan.summary()) if args.summary else plan_json
    if args.summary or not args.out:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
