#!/usr/bin/env python3
"""Deterministic pass/fail gate for a security-review pipeline run.

An automated coding loop must not trust a model's claim that a review is
complete. This gate checks the pipeline's machine-readable result against
the plan produced by security_plan.py, and against the current code:

1. Freshness: the diff being gated is the diff that was planned. Code
   that changed after the review fails the gate.
2. Coverage: every planned area was reviewed, and a required cross-area
   review did not fail.
3. Consistency: the verdict matches the findings (any CRITICAL or HIGH
   finding requires CHANGES_REQUESTED).
4. Verdict: CHANGES_REQUESTED fails. PASS_WITH_NOTES passes unless
   --block-on-notes is given.

Prints one JSON object and exits 0 (pass), 1 (fail), or 2 (unreadable
or malformed input, which is also a failure).

Usage:
    security_gate.py --plan PLAN.json --result RESULT.json
                     [--block-on-notes] [--skip-freshness]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from security_plan import PlanError
from security_plan import artifact_dirs
from security_plan import compute_diff_digest
from security_plan import find_repo_root


logger: logging.Logger = logging.getLogger("security_gate")

EXIT_PASS: int = 0
EXIT_FAIL: int = 1
EXIT_BAD_INPUT: int = 2
RESULT_SCHEMA_VERSION: int = 1


class Verdict(Enum):
    """The pipeline's overall verdict."""

    PASS = "PASS"
    PASS_WITH_NOTES = "PASS_WITH_NOTES"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"


class Severity(Enum):
    """Finding severity, as reported by the pipeline."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class CrossAreaStatus(Enum):
    """Whether the cross-area review was needed and how it went."""

    NOT_NEEDED = "not_needed"
    DONE = "done"
    FAILED = "failed"


BLOCKING_SEVERITIES: frozenset[Severity] = frozenset({
    Severity.CRITICAL,
    Severity.HIGH,
})


class InputError(Exception):
    """Raised when the plan or result file is missing or malformed."""


@dataclass(frozen=True)
class PlannedArea:
    """One area from the plan."""

    area_id: str
    file_count: int


@dataclass(frozen=True)
class PlanView:
    """The parts of plan.json the gate needs."""

    base: str
    diff_digest: str
    areas: tuple[PlannedArea, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanView:
        areas: tuple[PlannedArea, ...] = tuple(
            PlannedArea(area_id=area["id"], file_count=area["file_count"])
            for area in data["areas"]
        )
        return cls(
            base=data["base"],
            diff_digest=data["diff_digest"],
            areas=areas,
        )


@dataclass(frozen=True)
class Finding:
    """One reported finding."""

    finding_id: str
    severity: Severity
    location: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Finding:
        return cls(
            finding_id=data["id"],
            severity=Severity(data["severity"]),
            location=data["location"],
        )


@dataclass(frozen=True)
class ResultView:
    """The pipeline's result.json."""

    plan_digest: str
    verdict: Verdict
    areas_reviewed: frozenset[str]
    cross_area_review: CrossAreaStatus
    findings: tuple[Finding, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResultView:
        return cls(
            plan_digest=data["plan_digest"],
            verdict=Verdict(data["verdict"]),
            areas_reviewed=frozenset(data["areas_reviewed"]),
            cross_area_review=CrossAreaStatus(data["cross_area_review"]),
            findings=tuple(
                Finding.from_dict(item) for item in data["findings"]
            ),
        )


@dataclass(frozen=True)
class GateOutcome:
    """The gate's decision and the reasons behind it."""

    passed: bool
    reasons: tuple[str, ...]
    areas_planned: int
    areas_reviewed: int
    files_planned: int
    files_reviewed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": "pass" if self.passed else "fail",
            "reasons": list(self.reasons),
            "coverage": {
                "areas_planned": self.areas_planned,
                "areas_reviewed": self.areas_reviewed,
                "files_planned": self.files_planned,
                "files_reviewed": self.files_reviewed,
            },
        }


def load_json_object(path: Path) -> dict[str, Any]:
    """Read a JSON object from a file.

    Raises:
        InputError: If the file is unreadable, not JSON, or not an object.
    """
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.error("Cannot read %s: %s", path, error)
        raise InputError(f"cannot read {path}") from error
    if not isinstance(raw, dict):
        raise InputError(f"{path} must contain a JSON object")
    return raw


def load_views(
    plan_path: Path,
    result_path: Path,
) -> tuple[PlanView, ResultView]:
    """Parse the plan and result files into typed views.

    Raises:
        InputError: If either file is missing a field or has a bad value.
    """
    plan_data: dict[str, Any] = load_json_object(plan_path)
    result_data: dict[str, Any] = load_json_object(result_path)
    try:
        plan: PlanView = PlanView.from_dict(plan_data)
        result: ResultView = ResultView.from_dict(result_data)
    except (KeyError, TypeError, ValueError) as error:
        logger.error("Malformed plan or result: %r", error)
        raise InputError(f"malformed plan or result: {error!r}") from error
    return plan, result


def freshness_reasons(
    plan: PlanView,
    result: ResultView,
    ignored_dirs: tuple[Path, ...],
) -> list[str]:
    """Check that the result covers the plan and the plan covers the code.

    Args:
        plan: The plan the review was run against.
        result: The pipeline's result.
        ignored_dirs: Artifact directories left out of the diff digest.

    Raises:
        PlanError: If the current diff cannot be computed.
    """
    reasons: list[str] = []
    if result.plan_digest != plan.diff_digest:
        reasons.append("result does not belong to this plan (digest mismatch)")
    repo_root: Path = find_repo_root(Path.cwd())
    current_digest: str = compute_diff_digest(
        repo_root,
        plan.base,
        ignored_dirs,
    )
    if current_digest != plan.diff_digest:
        reasons.append("code changed since the plan was made; re-run review")
    return reasons


def coverage_reasons(plan: PlanView, result: ResultView) -> list[str]:
    """Check that every planned area was reviewed."""
    planned_ids: list[str] = [area.area_id for area in plan.areas]
    missing: list[str] = [
        area_id for area_id in planned_ids
        if area_id not in result.areas_reviewed
    ]
    reasons: list[str] = []
    if missing:
        reasons.append(f"areas not reviewed: {', '.join(missing)}")
    unknown: list[str] = sorted(result.areas_reviewed - set(planned_ids))
    if unknown:
        reasons.append(f"result names areas not in the plan: {unknown}")
    if result.cross_area_review is CrossAreaStatus.FAILED:
        reasons.append("cross-area review failed")
    return reasons


def verdict_reasons(
    result: ResultView,
    *,
    block_on_notes: bool,
) -> list[str]:
    """Check the verdict's consistency and apply the pass policy.

    Args:
        result: The pipeline result.
        block_on_notes: When True, PASS_WITH_NOTES also fails the gate.
    """
    reasons: list[str] = []
    blocking: list[str] = [
        finding.finding_id
        for finding in result.findings
        if finding.severity in BLOCKING_SEVERITIES
    ]
    if blocking and result.verdict is not Verdict.CHANGES_REQUESTED:
        reasons.append(
            f"verdict {result.verdict.value} contradicts blocking "
            f"findings {blocking}",
        )
    if result.verdict is Verdict.CHANGES_REQUESTED:
        reasons.append("verdict is CHANGES_REQUESTED")
    if block_on_notes and result.verdict is Verdict.PASS_WITH_NOTES:
        reasons.append("verdict is PASS_WITH_NOTES and notes are blocking")
    return reasons


def evaluate(
    plan: PlanView,
    result: ResultView,
    *,
    block_on_notes: bool,
    check_freshness: bool,
    ignored_dirs: tuple[Path, ...] = (),
) -> GateOutcome:
    """Run every gate check and combine the results.

    Args:
        plan: The plan the review was run against.
        result: The pipeline's result.
        block_on_notes: When True, PASS_WITH_NOTES fails the gate.
        check_freshness: When False, skip comparing against the current
            code (for gating a stored result after the fact).
        ignored_dirs: Artifact directories left out of the diff digest.

    Returns:
        The gate decision; it passes only if no check produced a reason.

    Raises:
        PlanError: If freshness is checked and git fails.
    """
    reasons: list[str] = []
    if check_freshness:
        reasons.extend(freshness_reasons(plan, result, ignored_dirs))
    reasons.extend(coverage_reasons(plan, result))
    reasons.extend(verdict_reasons(result, block_on_notes=block_on_notes))

    reviewed: list[PlannedArea] = [
        area for area in plan.areas if area.area_id in result.areas_reviewed
    ]
    return GateOutcome(
        passed=not reasons,
        reasons=tuple(reasons),
        areas_planned=len(plan.areas),
        areas_reviewed=len(reviewed),
        files_planned=sum(area.file_count for area in plan.areas),
        files_reviewed=sum(area.file_count for area in reviewed),
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Gate a security-review result against its plan.",
    )
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument(
        "--block-on-notes",
        action="store_true",
        help="fail on PASS_WITH_NOTES too",
    )
    parser.add_argument(
        "--skip-freshness",
        action="store_true",
        help="don't compare the plan against the current code",
    )
    return parser.parse_args(argv)


def _print_failure(reason: str) -> None:
    print(json.dumps({"gate": "fail", "reasons": [reason]}))


def main(argv: list[str]) -> int:
    """Run the gate CLI and return its exit code."""
    logging.basicConfig(
        level=logging.WARNING,
        format="security_gate: %(message)s",
    )
    args: argparse.Namespace = _parse_args(argv)
    try:
        plan: PlanView
        result: ResultView
        plan, result = load_views(args.plan, args.result)
    except InputError as error:
        logger.error("gate input error: %s", error)
        _print_failure(str(error))
        return EXIT_BAD_INPUT

    try:
        outcome: GateOutcome = evaluate(
            plan,
            result,
            block_on_notes=args.block_on_notes,
            check_freshness=not args.skip_freshness,
            ignored_dirs=artifact_dirs([args.plan, args.result]),
        )
    except PlanError as error:
        logger.error("freshness check failed: %s", error)
        _print_failure(f"freshness check failed: {error}")
        return EXIT_BAD_INPUT

    print(json.dumps(outcome.to_dict()))
    return EXIT_PASS if outcome.passed else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
