#!/usr/bin/env python3
"""Deterministic pre-pass for the readability-review pipeline.

Runs the readability checks that a program can do exactly, so the
reviewer agent doesn't have to judge them by eye:

- Python, from the AST: function length (R1), missing annotations (R4),
  missing public docstrings (R5), nesting depth (R9), and parameter
  count (R10).
- Other languages, from lizard: function length (R1) and parameter
  count (R10).
- Comments in any language: TODO format (R7), plus LLM comment patterns
  and long comment blocks (R7 leads).
- Python, from ruff: unused variables (R12), plus unused imports and
  commented-out code (R12 leads).

Only lines the change adds are checked. Each hit gets an ID (P1, P2, ...).
An "exact" hit is a fact the reviewer must report; a "lead" is a candidate
it must confirm or dismiss. readability_gate.py checks that every hit was
handled.

git is required: without it there is no diff, and the pre-pass fails
closed. ruff and lizard are linters. If one is missing, the pre-pass still
runs every other check, marks the run DEGRADED, and lists the rules and
files that linter would have checked under `best_effort`. The reviewer
then checks those by hand and raises a WARNING for each file, so a human
knows that part of the review was best effort.

Thresholds come from `.claude/readability-review.json` in the target
repo, if present:

    {"max_function_lines": 60, "max_nesting_depth": 3,
     "max_parameters": 5, "max_comment_lines": 3,
     "exclude": ["migrations/*.py"]}

Usage:
    readability_prepass.py --out DIR [--base REF] [--config PATH]

Writes DIR/prepass.json and DIR/full.patch, and prints a summary.
Exit codes: 0 success (status COMPLETE or DEGRADED), 1 pre-pass failed,
2 usage error, 3 git missing.
"""

from __future__ import annotations

import argparse
import ast
import csv
import fnmatch
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tokenize
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any

from readability_rules import Certainty
from readability_rules import Rule
from security_plan import DOCS_PATTERN
from security_plan import GENERATED_MARKER_PATTERN
from security_plan import GENERATED_PATH_PATTERN
from security_plan import GENERATED_SNIFF_BYTES
from security_plan import LOCKFILE_NAMES
from security_plan import TEST_PATTERN
from security_plan import ChangedFile
from security_plan import PlanError
from security_plan import artifact_dirs
from security_plan import build_patch
from security_plan import compute_diff_digest
from security_plan import find_repo_root
from security_plan import list_changed_files
from security_plan import list_untracked
from security_plan import resolve_base


logger: logging.Logger = logging.getLogger("readability_prepass")

SCHEMA_VERSION: int = 1
EXIT_OK: int = 0
EXIT_FAILED: int = 1
EXIT_TOOLS_MISSING: int = 3
CONFIG_RELATIVE_PATH: str = ".claude/readability-review.json"
PREPASS_FILE_NAME: str = "prepass.json"
PATCH_FILE_NAME: str = "full.patch"
COMMENT_EXCERPT_LENGTH: int = 80

PYTHON_SUFFIXES: frozenset[str] = frozenset({".py", ".pyi"})
LIZARD_SUFFIXES: frozenset[str] = frozenset({
    ".c", ".cc", ".cpp", ".cs", ".go", ".h", ".hpp", ".java", ".js",
    ".jsx", ".kt", ".m", ".php", ".rb", ".rs", ".scala", ".swift", ".ts",
    ".tsx",
})
HASH_COMMENT_SUFFIXES: frozenset[str] = frozenset({
    ".py", ".pyi", ".rb", ".sh", ".bash", ".zsh",
})
SLASH_COMMENT_SUFFIXES: frozenset[str] = LIZARD_SUFFIXES - {".rb"}
REVIEWABLE_SUFFIXES: frozenset[str] = (
    PYTHON_SUFFIXES | LIZARD_SUFFIXES | HASH_COMMENT_SUFFIXES
)

HUNK_HEADER_PATTERN: re.Pattern[str] = re.compile(
    r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@",
)
# Tool directives and doc-comment markers are not prose comments.
DIRECTIVE_PATTERN: re.Pattern[str] = re.compile(
    r"^(!|/|-\*-|type:|noqa|pragma|fmt:|eslint|prettier|@ts-|go:|nolint"
    r"|istanbul|mypy:|pylint:|ruff:|isort:|region\b|endregion\b)",
    re.IGNORECASE,
)

FUNCTION_TYPES: tuple[type[ast.AST], ...] = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)
DEFINITION_TYPES: tuple[type[ast.AST], ...] = (*FUNCTION_TYPES, ast.ClassDef)
SCOPE_BOUNDARY_TYPES: tuple[type[ast.AST], ...] = (
    *DEFINITION_TYPES,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)
TRY_TYPES: tuple[type[ast.AST], ...] = tuple(
    node_type
    for node_type in (getattr(ast, "Try", None), getattr(ast, "TryStar", None))
    if node_type is not None
)
MATCH_TYPE: type[ast.AST] | None = getattr(ast, "Match", None)
ENUM_BASE_NAMES: frozenset[str] = frozenset({
    "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag",
})


class PrepassError(Exception):
    """Raised when a check cannot run, so the pre-pass must fail."""


@dataclass(frozen=True)
class RequiredTool:
    """A program every pre-pass run needs, with how to install it."""

    name: str
    install: str


REQUIRED_TOOLS: tuple[RequiredTool, ...] = (
    RequiredTool("git", "install git: https://git-scm.com"),
)


@dataclass(frozen=True)
class LinterTool:
    """An optional linter: the rules it checks, and on which files."""

    name: str
    install: str
    rules: tuple[Rule, ...]
    suffixes: frozenset[str]


LINTER_TOOLS: tuple[LinterTool, ...] = (
    LinterTool(
        name="ruff",
        install="pipx install ruff   # or: brew install ruff",
        rules=(Rule.R12,),
        suffixes=PYTHON_SUFFIXES,
    ),
    LinterTool(
        name="lizard",
        install="pipx install lizard",
        rules=(Rule.R1, Rule.R10),
        suffixes=LIZARD_SUFFIXES,
    ),
)


@dataclass(frozen=True)
class CommentPattern:
    """A comment phrasing that breaks rule R7."""

    label: str
    regex: re.Pattern[str]
    certainty: Certainty


COMMENT_PATTERNS: tuple[CommentPattern, ...] = (
    CommentPattern(
        "TODO without an owner or issue reference",
        re.compile(r"\b(TODO|FIXME|XXX|HACK)\b(?!\()"),
        Certainty.EXACT,
    ),
    CommentPattern(
        "narrates the edit",
        re.compile(
            r"\b(now (uses|returns|handles|calls|checks|supports)"
            r"|changed (from|to)|previously|used to|no longer"
            r"|instead of the old|updated to|added (for|to fix)"
            r"|fixed (the|a) bug|refactored)\b",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "mentions the conversation or task",
        re.compile(
            r"\b(the user'?s? (request|asked)|as (requested|asked)"
            r"|per (the|your) (request|instructions?|task|prompt)"
            r"|this (PR|fix|task)|the prompt)\b",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "chain of thought",
        re.compile(
            r"^(first,? (we|i)\b|then (we|i)\b|let'?s\b"
            r"|now (we|i)\b|i (think|will|'ll|need)\b)",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "hedging",
        re.compile(
            r"\b(probably|maybe|perhaps|hopefully|i think|i believe"
            r"|should work|might be needed|not sure)\b",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "resume note",
        re.compile(
            r"\b(continue here|pick up here|next step|for later|WIP)\b",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "promotional wording",
        re.compile(
            r"\b(robust|seamless(ly)?|powerful|elegant|comprehensive"
            r"|blazing(ly)? fast|cutting-edge|best-in-class)\b",
            re.IGNORECASE,
        ),
        Certainty.LEAD,
    ),
    CommentPattern(
        "banner or divider",
        re.compile(r"^[-=*#~_]{3,}|[-=*#~_]{3,}$"),
        Certainty.LEAD,
    ),
    CommentPattern(
        "emoji",
        re.compile("[\U0001F300-\U0001FAFF☀-➿]"),
        Certainty.LEAD,
    ),
)

RUFF_CERTAINTY: dict[str, Certainty] = {
    "F841": Certainty.EXACT,
    "F401": Certainty.LEAD,
    "ERA001": Certainty.LEAD,
}
RUFF_LABELS: dict[str, str] = {
    "F841": "unused variable",
    "F401": "unused import",
    "ERA001": "commented-out code",
}
LIZARD_COLUMN_COUNT: int = 11


@dataclass(frozen=True)
class Thresholds:
    """Numeric limits for the exact checks."""

    max_function_lines: int
    max_nesting_depth: int
    max_parameters: int
    max_comment_lines: int

    def to_dict(self: Thresholds) -> dict[str, int]:
        """Return the thresholds as config-file keys and values."""
        return {
            "max_function_lines": self.max_function_lines,
            "max_nesting_depth": self.max_nesting_depth,
            "max_parameters": self.max_parameters,
            "max_comment_lines": self.max_comment_lines,
        }


DEFAULT_THRESHOLDS: Thresholds = Thresholds(
    max_function_lines=60,
    max_nesting_depth=3,
    max_parameters=5,
    max_comment_lines=3,
)


@dataclass(frozen=True)
class Config:
    """Repo overrides: thresholds and paths to leave out."""

    thresholds: Thresholds
    exclude_globs: tuple[str, ...]


@dataclass(frozen=True)
class ToolCheck:
    """Which tools are present, their versions, and which are missing."""

    versions: dict[str, str]
    missing: tuple[RequiredTool, ...]
    missing_linters: tuple[LinterTool, ...]

    def to_dict(self: ToolCheck) -> dict[str, Any]:
        """Return the TOOLS_MISSING report written to prepass.json."""
        return {
            "schema": SCHEMA_VERSION,
            "status": "TOOLS_MISSING",
            "missing": [tool.name for tool in self.missing],
            "install": [tool.install for tool in self.missing],
        }


@dataclass(frozen=True)
class Hit:
    """One pre-pass result: a rule broken at a location."""

    rule: Rule
    certainty: Certainty
    path: str
    start: int
    end: int
    message: str

    @property
    def location(self: Hit) -> str:
        """Return `path:line`, or `path:start-end` for a range."""
        if self.start == self.end:
            return f"{self.path}:{self.start}"
        return f"{self.path}:{self.start}-{self.end}"

    def to_dict(self: Hit, hit_id: str) -> dict[str, Any]:
        """Return the hit as a prepass.json entry with the given ID."""
        return {
            "id": hit_id,
            "rule": self.rule.value,
            "certainty": self.certainty.value,
            "location": self.location,
            "message": self.message,
        }


@dataclass(frozen=True)
class SkippedFile:
    """A changed file left out of review, and why."""

    path: str
    reason: str


@dataclass(frozen=True)
class SourceFile:
    """A file under review: its text and the lines the change added."""

    path: str
    text: str
    added_lines: frozenset[int]

    @property
    def suffix(self: SourceFile) -> str:
        """Return the file extension, including the dot."""
        return PurePosixPath(self.path).suffix

    def touches(self: SourceFile, start: int, end: int) -> bool:
        """Return True if the change added any line in start..end."""
        return any(line in self.added_lines for line in range(start, end + 1))


@dataclass(frozen=True)
class Comment:
    """One comment in a source file, without its comment marker."""

    line: int
    text: str
    is_full_line: bool


@dataclass(frozen=True)
class BestEffort:
    """Rules a missing linter would have checked, and on which files."""

    tool: LinterTool
    files: tuple[str, ...]

    def to_dict(self: BestEffort) -> dict[str, Any]:
        """Return the entry written under `best_effort` in prepass.json."""
        return {
            "tool": self.tool.name,
            "rules": [rule.value for rule in self.tool.rules],
            "files": list(self.files),
            "install": self.tool.install,
        }


@dataclass(frozen=True)
class PrepassReport:
    """Everything the reviewer and the gate need from the pre-pass."""

    base: str
    diff_digest: str
    patch_path: Path
    thresholds: Thresholds
    tool_versions: dict[str, str]
    files: tuple[str, ...]
    skipped: tuple[SkippedFile, ...]
    unparsed: tuple[str, ...]
    hits: tuple[Hit, ...]
    best_effort: tuple[BestEffort, ...]

    @property
    def status(self: PrepassReport) -> str:
        """Return DEGRADED if a missing linter left checks undone."""
        return "DEGRADED" if self.best_effort else "COMPLETE"

    def to_dict(self: PrepassReport) -> dict[str, Any]:
        """Return the report as the prepass.json object."""
        return {
            "schema": SCHEMA_VERSION,
            "status": self.status,
            "base": self.base,
            "diff_digest": self.diff_digest,
            "patch": str(self.patch_path),
            "thresholds": self.thresholds.to_dict(),
            "tools": self.tool_versions,
            "files": list(self.files),
            "skipped": [
                {"path": item.path, "reason": item.reason}
                for item in self.skipped
            ],
            "unparsed": list(self.unparsed),
            "hits": [
                hit.to_dict(f"P{number}")
                for number, hit in enumerate(self.hits, start=1)
            ],
            "best_effort": [entry.to_dict() for entry in self.best_effort],
        }

    def summary(self: PrepassReport) -> str:
        """Return a short human-readable summary of the run."""
        exact_count: int = sum(
            1 for hit in self.hits if hit.certainty is Certainty.EXACT
        )
        rules: list[str] = sorted(
            {hit.rule.value for hit in self.hits},
            key=_rule_number,
        )
        lines: list[str] = [
            f"Pre-pass {self.status}: {len(self.files)} files reviewed, "
            f"{len(self.skipped)} skipped, {len(self.hits)} hits "
            f"({exact_count} exact, {len(self.hits) - exact_count} leads)",
            f"Rules hit: {', '.join(rules) if rules else 'none'}",
        ]
        if self.unparsed:
            lines.append(f"Not parseable: {', '.join(self.unparsed)}")
        lines.extend(
            f"WARNING: {entry.tool.name} not installed; the reviewer checks "
            f"{', '.join(rule.value for rule in entry.tool.rules)} by hand "
            f"in {len(entry.files)} files. Install: {entry.tool.install}"
            for entry in self.best_effort
        )
        return "\n".join(lines)


def _rule_number(rule_id: str) -> int:
    return int(rule_id[1:])


def load_config(repo_root: Path, config_path: Path | None) -> Config:
    """Load repo overrides, or return the defaults if there are none.

    Args:
        repo_root: The repository root.
        config_path: An explicit config file, or None to use
            `.claude/readability-review.json` when it exists.

    Raises:
        PrepassError: If an explicit config is missing, or any config is
            malformed.
    """
    path: Path = config_path or repo_root / CONFIG_RELATIVE_PATH
    if not path.is_file():
        if config_path is not None:
            raise PrepassError(f"config file not found: {path}")
        return Config(thresholds=DEFAULT_THRESHOLDS, exclude_globs=())

    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.error("Cannot read config %s: %s", path, error)
        raise PrepassError(f"cannot read config {path}") from error
    if not isinstance(raw, dict):
        raise PrepassError(f"{path} must contain a JSON object")
    return _config_from_dict(raw, path)


def _config_from_dict(raw: dict[str, Any], path: Path) -> Config:
    defaults: dict[str, int] = DEFAULT_THRESHOLDS.to_dict()
    values: dict[str, int] = {}
    key: str
    for key in defaults:
        value: Any = raw.get(key, defaults[key])
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise PrepassError(f"{path}: {key} must be a positive integer")
        values[key] = value

    exclude: Any = raw.get("exclude", [])
    if not isinstance(exclude, list) or not all(
        isinstance(item, str) for item in exclude
    ):
        raise PrepassError(f"{path}: exclude must be a list of globs")
    return Config(
        thresholds=Thresholds(**values),
        exclude_globs=tuple(exclude),
    )


def check_tools() -> ToolCheck:
    """Find git and the linters, and record their versions."""
    versions: dict[str, str] = {}
    tool_names: list[str] = [tool.name for tool in REQUIRED_TOOLS]
    tool_names.extend(tool.name for tool in LINTER_TOOLS)
    name: str
    for name in tool_names:
        version: str | None = _tool_version(name)
        if version is not None:
            versions[name] = version
    return ToolCheck(
        versions=versions,
        missing=tuple(
            tool for tool in REQUIRED_TOOLS if tool.name not in versions
        ),
        missing_linters=tuple(
            tool for tool in LINTER_TOOLS if tool.name not in versions
        ),
    )


def _tool_version(name: str) -> str | None:
    if shutil.which(name) is None:
        return None
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            [name, "--version"],
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        logger.warning("Cannot run %s: %s", name, error)
        return None
    if completed.returncode != 0:
        return None
    output_lines: list[str] = completed.stdout.strip().splitlines()
    return output_lines[0] if output_lines else name


def _run_tool(
    command: list[str],
    repo_root: Path,
    ok_codes: tuple[int, ...],
) -> str:
    """Run an analysis tool and return its stdout.

    Raises:
        PrepassError: If the tool cannot start or exits with a code
            outside ok_codes.
    """
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            command,
            cwd=repo_root,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        logger.error("Cannot run %s: %s", command[0], error)
        raise PrepassError(f"cannot run {command[0]}") from error
    if completed.returncode not in ok_codes:
        logger.error("%s failed: %s", command[0], completed.stderr.strip())
        raise PrepassError(
            f"{command[0]} exited with {completed.returncode}",
        )
    return completed.stdout


def select_files(
    changes: list[ChangedFile],
    repo_root: Path,
    config: Config,
) -> tuple[list[str], list[SkippedFile]]:
    """Split the changed files into those to review and those to skip."""
    reviewed: list[str] = []
    skipped: list[SkippedFile] = []
    change: ChangedFile
    for change in changes:
        reason: str | None = _skip_reason(change, repo_root, config)
        if reason is None:
            reviewed.append(change.path)
        else:
            skipped.append(SkippedFile(path=change.path, reason=reason))
    return reviewed, skipped


def _skip_reason(
    change: ChangedFile,
    repo_root: Path,
    config: Config,
) -> str | None:
    path: str = change.path
    if change.is_deleted_file:
        return "deleted"
    if change.is_binary:
        return "binary"
    if any(fnmatch.fnmatch(path, glob) for glob in config.exclude_globs):
        return "excluded-by-config"
    if GENERATED_PATH_PATTERN.search(path):
        return "generated"
    if PurePosixPath(path).name in LOCKFILE_NAMES:
        return "lockfile"
    if DOCS_PATTERN.search(path):
        return "docs"
    if PurePosixPath(path).suffix not in REVIEWABLE_SUFFIXES:
        return "not-source"
    if _has_generated_marker(repo_root / path):
        return "generated"
    return None


def _has_generated_marker(path: Path) -> bool:
    try:
        head: bytes = path.read_bytes()[:GENERATED_SNIFF_BYTES]
    except OSError as error:
        logger.warning("Cannot read %s: %s", path, error)
        return False
    text: str = head.decode("utf-8", errors="replace")
    return GENERATED_MARKER_PATTERN.search(text) is not None


def parse_added_lines(patch_text: str) -> dict[str, frozenset[int]]:
    """Map each file in a unified diff to the new-file lines it adds."""
    added: dict[str, set[int]] = {}
    current_lines: set[int] | None = None
    new_line_number: int = 0
    patch_line: str
    for patch_line in patch_text.splitlines():
        if patch_line.startswith("diff --git "):
            current_lines = None
            continue
        if patch_line.startswith("+++ "):
            current_lines = added.setdefault(_patch_path(patch_line), set())
            continue
        header: re.Match[str] | None = HUNK_HEADER_PATTERN.match(patch_line)
        if header is not None:
            new_line_number = int(header.group(1))
            continue
        if current_lines is None or patch_line.startswith("\\"):
            continue
        new_line_number = _advance(patch_line, new_line_number, current_lines)
    return {path: frozenset(lines) for path, lines in added.items()}


def _patch_path(header_line: str) -> str:
    raw_path: str = header_line[len("+++ "):].strip().strip('"')
    if raw_path.startswith("b/"):
        return raw_path[len("b/"):]
    return raw_path


def _advance(patch_line: str, line_number: int, added: set[int]) -> int:
    if patch_line.startswith("+"):
        added.add(line_number)
        return line_number + 1
    if patch_line.startswith("-"):
        return line_number
    return line_number + 1


def python_hits(source: SourceFile, thresholds: Thresholds) -> list[Hit]:
    """Run every AST check on one Python file.

    Raises:
        SyntaxError: If the file does not parse.
    """
    tree: ast.Module = ast.parse(source.text, filename=source.path)
    method_ids: set[int] = _method_ids(tree)
    hits: list[Hit] = []
    node: ast.AST
    for node in ast.walk(tree):
        if isinstance(node, FUNCTION_TYPES):
            is_method: bool = id(node) in method_ids
            hits.extend(_function_hits(source, node, thresholds, is_method))
    hits.extend(_variable_annotation_hits(source, tree))
    hits.extend(_lambda_hits(source, tree))
    hits.extend(_public_docstring_hits(source, tree))
    return hits


def _method_ids(tree: ast.Module) -> set[int]:
    return {
        id(child)
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
        for child in node.body
        if isinstance(child, FUNCTION_TYPES) and not _is_static(child)
    }


def _is_static(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(decorator, ast.Name) and decorator.id == "staticmethod"
        for decorator in function.decorator_list
    )


def _function_hits(
    source: SourceFile,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    thresholds: Thresholds,
    is_method: bool,
) -> list[Hit]:
    candidates: list[Hit | None] = [
        _length_hit(source, function, thresholds.max_function_lines),
        _signature_hit(source, function),
        _parameter_hit(source, function, thresholds.max_parameters, is_method),
        _nesting_hit(source, function, thresholds.max_nesting_depth),
    ]
    return [hit for hit in candidates if hit is not None]


def _end_line(node: ast.AST) -> int:
    end: int | None = getattr(node, "end_lineno", None)
    return end if end is not None else getattr(node, "lineno", 0)


def _signature_end(function: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    return max(function.lineno, function.body[0].lineno - 1)


def _docstring_line_count(
    function: ast.FunctionDef | ast.AsyncFunctionDef,
) -> int:
    first: ast.stmt = function.body[0]
    if not isinstance(first, ast.Expr):
        return 0
    if not isinstance(first.value, ast.Constant):
        return 0
    if not isinstance(first.value.value, str):
        return 0
    return _end_line(first) - first.lineno + 1


def _length_hit(
    source: SourceFile,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    limit: int,
) -> Hit | None:
    end: int = _end_line(function)
    length: int = end - function.lineno + 1 - _docstring_line_count(function)
    if length <= limit or not source.touches(function.lineno, end):
        return None
    return Hit(
        rule=Rule.R1,
        certainty=Certainty.EXACT,
        path=source.path,
        start=function.lineno,
        end=end,
        message=(
            f"`{function.name}` is {length} lines "
            f"(limit {limit}, docstring not counted)"
        ),
    )


def _parameters(arguments: ast.arguments) -> list[ast.arg]:
    variadic: list[ast.arg] = [
        arg for arg in (arguments.vararg, arguments.kwarg) if arg is not None
    ]
    return [
        *arguments.posonlyargs,
        *arguments.args,
        *arguments.kwonlyargs,
        *variadic,
    ]


def _signature_hit(
    source: SourceFile,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
) -> Hit | None:
    signature_end: int = _signature_end(function)
    if not source.touches(function.lineno, signature_end):
        return None
    missing: list[str] = [
        arg.arg for arg in _parameters(function.args) if arg.annotation is None
    ]
    if function.returns is None:
        missing.append("return type")
    if not missing:
        return None
    return Hit(
        rule=Rule.R4,
        certainty=Certainty.EXACT,
        path=source.path,
        start=function.lineno,
        end=signature_end,
        message=f"`{function.name}` lacks annotations: {', '.join(missing)}",
    )


def _parameter_hit(
    source: SourceFile,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    limit: int,
    is_method: bool,
) -> Hit | None:
    count: int = len(_parameters(function.args))
    if is_method and count > 0:
        count -= 1
    signature_end: int = _signature_end(function)
    if count <= limit or not source.touches(function.lineno, signature_end):
        return None
    return Hit(
        rule=Rule.R10,
        certainty=Certainty.EXACT,
        path=source.path,
        start=function.lineno,
        end=signature_end,
        message=(
            f"`{function.name}` takes {count} parameters (limit {limit}, "
            "self/cls not counted)"
        ),
    )


def _nesting_hit(
    source: SourceFile,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    limit: int,
) -> Hit | None:
    too_deep: ast.stmt | None = _first_too_deep(
        function.body,
        1,
        limit,
        source,
    )
    if too_deep is None:
        return None
    return Hit(
        rule=Rule.R9,
        certainty=Certainty.EXACT,
        path=source.path,
        start=too_deep.lineno,
        end=too_deep.lineno,
        message=(
            f"`{function.name}` nests a statement more than {limit} "
            "indentation levels below its def"
        ),
    )


def _first_too_deep(
    statements: list[ast.stmt],
    depth: int,
    limit: int,
    source: SourceFile,
) -> ast.stmt | None:
    statement: ast.stmt
    for statement in statements:
        found: ast.stmt | None = _too_deep_in(statement, depth, limit, source)
        if found is not None:
            return found
    return None


def _too_deep_in(
    statement: ast.stmt,
    depth: int,
    limit: int,
    source: SourceFile,
) -> ast.stmt | None:
    if isinstance(statement, DEFINITION_TYPES):
        return None
    if depth > limit and source.touches(statement.lineno, statement.lineno):
        return statement
    block: list[ast.stmt]
    step: int
    for block, step in _child_blocks(statement):
        found: ast.stmt | None = _first_too_deep(
            block,
            depth + step,
            limit,
            source,
        )
        if found is not None:
            return found
    return None


def _child_blocks(statement: ast.stmt) -> list[tuple[list[ast.stmt], int]]:
    """Return a statement's nested blocks with their indentation step."""
    if isinstance(statement, ast.If):
        return [(statement.body, 1), (statement.orelse, _else_step(statement))]
    if isinstance(statement, (ast.For, ast.AsyncFor, ast.While)):
        return [(statement.body, 1), (statement.orelse, 1)]
    if isinstance(statement, (ast.With, ast.AsyncWith)):
        return [(statement.body, 1)]
    if TRY_TYPES and isinstance(statement, TRY_TYPES):
        handler_blocks: list[tuple[list[ast.stmt], int]] = [
            (handler.body, 1) for handler in statement.handlers
        ]
        return [
            (statement.body, 1),
            *handler_blocks,
            (statement.orelse, 1),
            (statement.finalbody, 1),
        ]
    if MATCH_TYPE is not None and isinstance(statement, MATCH_TYPE):
        return [(case.body, 2) for case in statement.cases]
    return []


def _else_step(statement: ast.If) -> int:
    """Return 0 for an `elif` chain, which stays at the `if`'s depth."""
    orelse: list[ast.stmt] = statement.orelse
    is_elif: bool = (
        len(orelse) == 1
        and isinstance(orelse[0], ast.If)
        and orelse[0].col_offset == statement.col_offset
    )
    return 0 if is_elif else 1


def _variable_annotation_hits(
    source: SourceFile,
    tree: ast.Module,
) -> list[Hit]:
    scopes: list[ast.AST] = [tree]
    scopes.extend(
        node for node in ast.walk(tree) if isinstance(node, DEFINITION_TYPES)
    )
    hits: list[Hit] = []
    scope: ast.AST
    for scope in scopes:
        if isinstance(scope, ast.ClassDef) and _is_enum_class(scope):
            continue
        hit: Hit | None = _scope_annotation_hit(source, scope)
        if hit is not None:
            hits.append(hit)
    return hits


def _is_enum_class(class_node: ast.ClassDef) -> bool:
    """Return True for an Enum, whose members must stay unannotated."""
    base_names: list[str] = [
        base.id if isinstance(base, ast.Name) else getattr(base, "attr", "")
        for base in class_node.bases
    ]
    return any(name in ENUM_BASE_NAMES for name in base_names)


def _scope_annotation_hit(source: SourceFile, scope: ast.AST) -> Hit | None:
    declared: dict[str, int] = _declared_names(scope)
    outer_names: set[str] = _global_names(scope)
    missing: list[tuple[str, int]] = [
        (name, line)
        for name, line in _bindings(scope)
        if source.touches(line, line)
        and name not in outer_names
        and declared.get(name, line + 1) > line
    ]
    if not missing:
        return None
    missing.sort(key=_binding_line)
    scope_name: str = getattr(scope, "name", "module scope")
    listed: str = ", ".join(f"{name} ({line})" for name, line in missing)
    return Hit(
        rule=Rule.R4,
        certainty=Certainty.EXACT,
        path=source.path,
        start=missing[0][1],
        end=missing[0][1],
        message=f"unannotated variables in `{scope_name}`: {listed}",
    )


def _binding_line(binding: tuple[str, int]) -> int:
    return binding[1]


def _scope_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """Yield every node in a scope, without entering nested scopes."""
    pending: list[ast.AST] = list(ast.iter_child_nodes(scope))
    while pending:
        node: ast.AST = pending.pop()
        yield node
        if not isinstance(node, SCOPE_BOUNDARY_TYPES):
            pending.extend(ast.iter_child_nodes(node))


def _declared_names(scope: ast.AST) -> dict[str, int]:
    declared: dict[str, int] = {}
    if isinstance(scope, FUNCTION_TYPES):
        declared.update(
            (arg.arg, scope.lineno) for arg in _parameters(scope.args)
        )
    node: ast.AST
    for node in _scope_nodes(scope):
        if not isinstance(node, ast.AnnAssign):
            continue
        if isinstance(node.target, ast.Name):
            name: str = node.target.id
            declared[name] = min(declared.get(name, node.lineno), node.lineno)
    return declared


def _global_names(scope: ast.AST) -> set[str]:
    return {
        name
        for node in _scope_nodes(scope)
        if isinstance(node, (ast.Global, ast.Nonlocal))
        for name in node.names
    }


def _bindings(scope: ast.AST) -> list[tuple[str, int]]:
    bindings: list[tuple[str, int]] = []
    node: ast.AST
    for node in _scope_nodes(scope):
        target: ast.expr
        for target in _binding_targets(node):
            bindings.extend(_target_names(target))
    return bindings


def _binding_targets(node: ast.AST) -> list[ast.expr]:
    if isinstance(node, ast.Assign):
        return list(node.targets)
    if isinstance(node, (ast.For, ast.AsyncFor, ast.NamedExpr)):
        return [node.target]
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return [
            item.optional_vars
            for item in node.items
            if item.optional_vars is not None
        ]
    return []


def _target_names(target: ast.expr) -> list[tuple[str, int]]:
    """Return the plain names an assignment target binds."""
    if isinstance(target, ast.Name):
        return [(target.id, target.lineno)]
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [
            binding
            for element in target.elts
            for binding in _target_names(element)
        ]
    return []


def _lambda_hits(source: SourceFile, tree: ast.Module) -> list[Hit]:
    return [
        Hit(
            rule=Rule.R4,
            certainty=Certainty.EXACT,
            path=source.path,
            start=node.lineno,
            end=node.lineno,
            message="lambda parameters can't be annotated; use a typed def",
        )
        for node in ast.walk(tree)
        if isinstance(node, ast.Lambda)
        and _parameters(node.args)
        and source.touches(node.lineno, node.lineno)
    ]


def _public_docstring_hits(source: SourceFile, tree: ast.Module) -> list[Hit]:
    if not _is_public_module(source.path):
        return []
    exported: frozenset[str] | None = _exported_names(tree)
    hits: list[Hit] = []
    node: ast.stmt
    for node in tree.body:
        if not isinstance(node, DEFINITION_TYPES):
            continue
        if _is_public_name(node.name, exported):
            hits.extend(_definition_docstring_hits(source, node))
    return hits


def _definition_docstring_hits(
    source: SourceFile,
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> list[Hit]:
    candidates: list[ast.AST] = [node]
    if isinstance(node, ast.ClassDef):
        candidates.extend(
            child
            for child in node.body
            if isinstance(child, FUNCTION_TYPES)
            and _is_public_name(child.name, None)
        )
    hits: list[Hit] = []
    candidate: ast.AST
    for candidate in candidates:
        hit: Hit | None = _missing_docstring_hit(source, candidate)
        if hit is not None:
            hits.append(hit)
    return hits


def _missing_docstring_hit(source: SourceFile, node: ast.AST) -> Hit | None:
    if ast.get_docstring(node) is not None:
        return None
    is_class: bool = isinstance(node, ast.ClassDef)
    header_end: int = max(node.lineno, node.body[0].lineno - 1)
    end: int = header_end if is_class else _end_line(node)
    if not source.touches(node.lineno, end):
        return None
    return Hit(
        rule=Rule.R5,
        certainty=Certainty.EXACT,
        path=source.path,
        start=node.lineno,
        end=node.lineno,
        message=f"public `{node.name}` has no docstring",
    )


def _is_public_module(path: str) -> bool:
    if TEST_PATTERN.search(path):
        return False
    parts: tuple[str, ...] = PurePosixPath(path).with_suffix("").parts
    return not any(
        part.startswith("_") and part != "__init__" for part in parts
    )


def _is_public_name(name: str, exported: frozenset[str] | None) -> bool:
    if name.startswith("_"):
        return False
    return exported is None or name in exported


def _exported_names(tree: ast.Module) -> frozenset[str] | None:
    """Return the names in a literal `__all__`, or None if there is none."""
    node: ast.stmt
    for node in tree.body:
        value: ast.expr | None = _dunder_all_value(node)
        if isinstance(value, (ast.List, ast.Tuple)):
            return frozenset(
                element.value
                for element in value.elts
                if isinstance(element, ast.Constant)
                and isinstance(element.value, str)
            )
    return None


def _dunder_all_value(node: ast.stmt) -> ast.expr | None:
    if isinstance(node, ast.Assign):
        targets: list[ast.expr] = node.targets
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target]
    else:
        return None
    is_all: bool = any(
        isinstance(target, ast.Name) and target.id == "__all__"
        for target in targets
    )
    return node.value if is_all else None


def source_comments(source: SourceFile) -> list[Comment]:
    """Return the comments in a file, using its language's syntax."""
    if source.suffix in PYTHON_SUFFIXES:
        return _python_comments(source)
    if source.suffix in HASH_COMMENT_SUFFIXES:
        return _line_comments(source, "#")
    if source.suffix in SLASH_COMMENT_SUFFIXES:
        return _line_comments(source, "//")
    return []


def _python_comments(source: SourceFile) -> list[Comment]:
    readline: Any = io.StringIO(source.text).readline
    try:
        tokens: list[tokenize.TokenInfo] = list(
            tokenize.generate_tokens(readline),
        )
    except (tokenize.TokenError, SyntaxError) as error:
        logger.warning("Cannot tokenize %s: %s", source.path, error)
        return []
    return [
        Comment(
            line=token.start[0],
            text=token.string[1:].strip(),
            is_full_line=not token.line[:token.start[1]].strip(),
        )
        for token in tokens
        if token.type == tokenize.COMMENT
    ]


def _line_comments(source: SourceFile, marker: str) -> list[Comment]:
    return [
        Comment(
            line=number,
            text=text.lstrip()[len(marker):].strip(),
            is_full_line=True,
        )
        for number, text in enumerate(source.text.splitlines(), start=1)
        if text.lstrip().startswith(marker)
    ]


def comment_hits(
    source: SourceFile,
    comments: list[Comment],
    thresholds: Thresholds,
) -> list[Hit]:
    """Check new comments for R7 patterns and over-long comment blocks."""
    prose: list[Comment] = [
        comment for comment in comments
        if not DIRECTIVE_PATTERN.match(comment.text)
    ]
    hits: list[Hit] = _comment_block_hits(
        source,
        prose,
        thresholds.max_comment_lines,
    )
    comment: Comment
    for comment in prose:
        if source.touches(comment.line, comment.line):
            hits.extend(_comment_pattern_hits(source, comment))
    return hits


def _comment_pattern_hits(source: SourceFile, comment: Comment) -> list[Hit]:
    excerpt: str = comment.text[:COMMENT_EXCERPT_LENGTH]
    return [
        Hit(
            rule=Rule.R7,
            certainty=pattern.certainty,
            path=source.path,
            start=comment.line,
            end=comment.line,
            message=f"{pattern.label}: `{excerpt}`",
        )
        for pattern in COMMENT_PATTERNS
        if pattern.regex.search(comment.text)
    ]


def _comment_block_hits(
    source: SourceFile,
    comments: list[Comment],
    limit: int,
) -> list[Hit]:
    blocks: list[list[Comment]] = []
    comment: Comment
    for comment in comments:
        if not comment.is_full_line:
            continue
        if blocks and blocks[-1][-1].line == comment.line - 1:
            blocks[-1].append(comment)
        else:
            blocks.append([comment])
    candidates: list[Hit | None] = [
        _comment_block_hit(source, block, limit) for block in blocks
    ]
    return [hit for hit in candidates if hit is not None]


def _comment_block_hit(
    source: SourceFile,
    block: list[Comment],
    limit: int,
) -> Hit | None:
    start: int = block[0].line
    end: int = block[-1].line
    if len(block) <= limit or not source.touches(start, end):
        return None
    return Hit(
        rule=Rule.R7,
        certainty=Certainty.LEAD,
        path=source.path,
        start=start,
        end=end,
        message=f"comment block is {len(block)} lines (limit {limit})",
    )


def ruff_hits(repo_root: Path, sources: list[SourceFile]) -> list[Hit]:
    """Report unused names and commented-out code in Python files.

    Raises:
        PrepassError: If ruff fails or its output is not understood.
    """
    if not sources:
        return []
    by_path: dict[str, SourceFile] = {
        source.path: source for source in sources
    }
    command: list[str] = [
        "ruff", "check", "--isolated", "--no-cache",
        "--output-format", "json",
        "--select", ",".join(RUFF_CERTAINTY),
        "--", *by_path,
    ]
    output: str = _run_tool(command, repo_root, ok_codes=(0, 1))
    try:
        entries: Any = json.loads(output)
    except json.JSONDecodeError as error:
        logger.error("ruff printed invalid JSON: %s", error)
        raise PrepassError("ruff printed invalid JSON") from error
    if not isinstance(entries, list):
        raise PrepassError("ruff output is not a JSON list")
    candidates: list[Hit | None] = [
        _ruff_hit(entry, by_path, repo_root) for entry in entries
    ]
    return [hit for hit in candidates if hit is not None]


def _ruff_hit(
    entry: Any,
    by_path: dict[str, SourceFile],
    repo_root: Path,
) -> Hit | None:
    try:
        code: str | None = entry["code"]
        filename: str = entry["filename"]
        row: int = int(entry["location"]["row"])
        message: str = str(entry.get("message", ""))
    except (KeyError, TypeError, ValueError) as error:
        logger.error("Unexpected ruff entry %r: %s", entry, error)
        raise PrepassError("unexpected ruff output") from error
    if code not in RUFF_CERTAINTY:
        return None
    path: str = _repo_relative(filename, repo_root)
    source: SourceFile | None = by_path.get(path)
    if source is None or not source.touches(row, row):
        return None
    return Hit(
        rule=Rule.R12,
        certainty=RUFF_CERTAINTY[code],
        path=path,
        start=row,
        end=row,
        message=f"{RUFF_LABELS[code]} (ruff {code}): {message}",
    )


def _repo_relative(filename: str, repo_root: Path) -> str:
    file_path: Path = Path(filename)
    if not file_path.is_absolute():
        return PurePosixPath(filename).as_posix()
    try:
        return file_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return file_path.as_posix()


def lizard_hits(
    repo_root: Path,
    sources: list[SourceFile],
    thresholds: Thresholds,
) -> list[Hit]:
    """Report long functions and long parameter lists outside Python.

    Raises:
        PrepassError: If lizard fails or its output is not understood.
    """
    if not sources:
        return []
    by_path: dict[str, SourceFile] = {
        source.path: source for source in sources
    }
    output: str = _run_tool(
        ["lizard", "--csv", *by_path],
        repo_root,
        ok_codes=(0,),
    )
    hits: list[Hit] = []
    row: list[str]
    for row in csv.reader(io.StringIO(output)):
        hits.extend(_lizard_row_hits(row, by_path, thresholds))
    return hits


def _lizard_row_hits(
    row: list[str],
    by_path: dict[str, SourceFile],
    thresholds: Thresholds,
) -> list[Hit]:
    if len(row) < LIZARD_COLUMN_COUNT or not row[0].strip().isdigit():
        return []
    try:
        parameter_count: int = int(row[3])
        length: int = int(row[4])
        start: int = int(row[9])
        end: int = int(row[10])
    except ValueError as error:
        logger.error("Unexpected lizard row %r: %s", row, error)
        raise PrepassError("unexpected lizard output") from error
    path: str = PurePosixPath(row[6]).as_posix()
    source: SourceFile | None = by_path.get(path)
    if source is None or not source.touches(start, end):
        return []
    name: str = row[7]
    hits: list[Hit] = []
    if length > thresholds.max_function_lines:
        hits.append(Hit(
            rule=Rule.R1,
            certainty=Certainty.EXACT,
            path=path,
            start=start,
            end=end,
            message=(
                f"`{name}` is {length} lines "
                f"(limit {thresholds.max_function_lines})"
            ),
        ))
    if parameter_count > thresholds.max_parameters:
        hits.append(Hit(
            rule=Rule.R10,
            certainty=Certainty.EXACT,
            path=path,
            start=start,
            end=start,
            message=(
                f"`{name}` takes {parameter_count} parameters "
                f"(limit {thresholds.max_parameters})"
            ),
        ))
    return hits


def collect_hits(
    repo_root: Path,
    sources: list[SourceFile],
    thresholds: Thresholds,
    available_tools: frozenset[str],
) -> tuple[list[Hit], list[str]]:
    """Run every check on the files under review.

    Args:
        repo_root: The repository root.
        sources: The files under review.
        thresholds: The numeric limits.
        available_tools: Names of the installed linters; a missing
            linter's checks are skipped.

    Returns:
        The hits sorted by location, and the Python files that could not
        be parsed (the reviewer checks those by hand).

    Raises:
        PrepassError: If ruff or lizard fails.
    """
    hits: list[Hit] = []
    unparsed: list[str] = []
    python_sources: list[SourceFile] = [
        source for source in sources if source.suffix in PYTHON_SUFFIXES
    ]
    source: SourceFile
    for source in python_sources:
        try:
            hits.extend(python_hits(source, thresholds))
        except SyntaxError as error:
            logger.warning("Cannot parse %s: %s", source.path, error)
            unparsed.append(source.path)
    for source in sources:
        hits.extend(comment_hits(source, source_comments(source), thresholds))
    if "ruff" in available_tools:
        hits.extend(ruff_hits(repo_root, python_sources))
    lizard_sources: list[SourceFile] = [
        source for source in sources if source.suffix in LIZARD_SUFFIXES
    ]
    if "lizard" in available_tools:
        hits.extend(lizard_hits(repo_root, lizard_sources, thresholds))
    return sorted(hits, key=_hit_sort_key), unparsed


def _hit_sort_key(hit: Hit) -> tuple[str, int, int, str]:
    return (hit.path, hit.start, _rule_number(hit.rule.value), hit.message)


def run_prepass(
    out_dir: Path,
    base_ref: str | None,
    config_path: Path | None,
    tools: ToolCheck,
) -> PrepassReport:
    """Write the patch, run every check, and build the report.

    Raises:
        PlanError: If git fails.
        PrepassError: If the config is bad or a check cannot run.
    """
    repo_root: Path = find_repo_root(Path.cwd())
    config: Config = load_config(repo_root, config_path)
    base: str = resolve_base(repo_root, base_ref)
    ignored_dirs: tuple[Path, ...] = artifact_dirs([out_dir / PATCH_FILE_NAME])

    reviewed: list[str]
    skipped: list[SkippedFile]
    reviewed, skipped = select_files(
        list_changed_files(repo_root, base, ignored_dirs),
        repo_root,
        config,
    )
    patch_path: Path = _write_patch(repo_root, base, reviewed, out_dir)
    added_lines: dict[str, frozenset[int]] = parse_added_lines(
        patch_path.read_text(encoding="utf-8"),
    )
    sources: list[SourceFile] = [
        _load_source(repo_root, path, added_lines) for path in reviewed
    ]
    hits: list[Hit]
    unparsed: list[str]
    hits, unparsed = collect_hits(
        repo_root,
        sources,
        config.thresholds,
        frozenset(tools.versions),
    )
    return PrepassReport(
        base=base,
        diff_digest=compute_diff_digest(repo_root, base, ignored_dirs),
        patch_path=patch_path,
        thresholds=config.thresholds,
        tool_versions=tools.versions,
        files=tuple(reviewed),
        skipped=tuple(skipped),
        unparsed=tuple(unparsed),
        hits=tuple(hits),
        best_effort=_best_effort(tools.missing_linters, reviewed),
    )


def _best_effort(
    missing_linters: tuple[LinterTool, ...],
    reviewed: list[str],
) -> tuple[BestEffort, ...]:
    """Return what each missing linter would have checked in this diff."""
    entries: list[BestEffort] = [
        BestEffort(
            tool=tool,
            files=tuple(
                path for path in reviewed
                if PurePosixPath(path).suffix in tool.suffixes
            ),
        )
        for tool in missing_linters
    ]
    return tuple(entry for entry in entries if entry.files)


def _write_patch(
    repo_root: Path,
    base: str,
    paths: list[str],
    out_dir: Path,
) -> Path:
    ignored_dirs: tuple[Path, ...] = (out_dir.resolve(),)
    untracked: frozenset[str] = frozenset(
        list_untracked(repo_root, ignored_dirs),
    )
    patch_text: str = (
        build_patch(repo_root, base, paths, untracked) if paths else ""
    )
    patch_path: Path = out_dir / PATCH_FILE_NAME
    try:
        patch_path.write_text(patch_text, encoding="utf-8")
    except OSError as error:
        logger.error("Cannot write %s: %s", patch_path, error)
        raise PrepassError(f"cannot write {patch_path}") from error
    return patch_path.resolve()


def _load_source(
    repo_root: Path,
    path: str,
    added_lines: dict[str, frozenset[int]],
) -> SourceFile:
    try:
        text: str = (repo_root / path).read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        logger.error("Cannot read %s: %s", path, error)
        raise PrepassError(f"cannot read {path}") from error
    return SourceFile(
        path=path,
        text=text,
        added_lines=added_lines.get(path, frozenset()),
    )


def _write_json(path: Path, data: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        logger.error("Cannot write %s: %s", path, error)
        raise PrepassError(f"cannot write {path}") from error


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Deterministic checks for the readability review.",
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base", help="diff base ref (default: merge-base)")
    parser.add_argument("--config", type=Path, help="thresholds JSON")
    return parser.parse_args(argv)


def _missing_tools_text(missing: tuple[RequiredTool, ...]) -> str:
    lines: list[str] = ["Pre-pass TOOLS_MISSING (git is required). Install:"]
    lines.extend(f"  {tool.name}: {tool.install}" for tool in missing)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    """Run the pre-pass CLI and return its exit code."""
    logging.basicConfig(
        level=logging.WARNING,
        format="readability_prepass: %(message)s",
    )
    args: argparse.Namespace = _parse_args(argv)
    out_dir: Path = args.out
    prepass_path: Path = out_dir / PREPASS_FILE_NAME
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        prepass_path.unlink(missing_ok=True)
        tools: ToolCheck = check_tools()
        if tools.missing:
            _write_json(prepass_path, tools.to_dict())
            print(_missing_tools_text(tools.missing))
            return EXIT_TOOLS_MISSING
        report: PrepassReport = run_prepass(
            out_dir,
            args.base,
            args.config,
            tools,
        )
        _write_json(prepass_path, report.to_dict())
    except (OSError, PlanError, PrepassError) as error:
        logger.error("pre-pass failed: %s", error)
        return EXIT_FAILED
    print(report.summary())
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
