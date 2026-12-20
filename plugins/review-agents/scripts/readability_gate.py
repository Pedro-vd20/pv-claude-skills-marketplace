#!/usr/bin/env python3
"""Deterministic pass/fail gate for a readability-review pipeline run.

An automated loop must not trust a model's claim that a review is
complete. This gate checks the pipeline's result.json against the
pre-pass report and the current code:

1. Pre-pass: it ran (COMPLETE, or DEGRADED when a linter is missing).
   Each file a missing linter would have checked must carry a WARNING
   from the reviewer saying that check was best effort. WARNING is the
   severity for items that don't block the change but must reach the
   user: the gate passes, prints them, and sets `needs_human_review`, so
   whoever called the review must surface them.
2. Freshness: the result belongs to this pre-pass, and the code has not
   changed since. Code edited after review fails the gate.
3. Pre-pass coverage: the reviewer decided every pre-pass hit. Exact
   hits must be confirmed as findings under the same rule; leads may be
   dismissed, with a reason.
4. Consistency: each finding's severity matches its rule (R1-R8 are
   MUST_FIX, R9-R13 SHOULD_FIX), and the verdict matches the findings.
5. Verdict: CHANGES_REQUESTED fails. PASS_WITH_NOTES passes unless
   --block-on-notes is given. Warnings pass unless --block-on-warnings
   is given.

Prints one JSON object and exits 0 (pass), 1 (fail), or 2 (unreadable
or malformed input, which is also a failure).

Usage:
    readability_gate.py --prepass PREPASS.json --result RESULT.json
                        [--block-on-notes] [--block-on-warnings]
                        [--skip-freshness]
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

from readability_rules import Certainty
from readability_rules import Rule
from readability_rules import Severity
from readability_rules import Verdict
from readability_rules import expected_verdict
from readability_rules import severity_for
from security_plan import PlanError
from security_plan import artifact_dirs
from security_plan import compute_diff_digest
from security_plan import find_repo_root


logger: logging.Logger = logging.getLogger("readability_gate")

EXIT_PASS: int = 0
EXIT_FAIL: int = 1
EXIT_BAD_INPUT: int = 2
PREPASS_COMPLETE: str = "COMPLETE"
PREPASS_DEGRADED: str = "DEGRADED"
PREPASS_RAN: frozenset[str] = frozenset({PREPASS_COMPLETE, PREPASS_DEGRADED})
RESULT_REVIEWED: str = "REVIEWED"


class Decision(Enum):
    """What the reviewer did with a pre-pass hit."""

    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"


class InputError(Exception):
    """Raised when the pre-pass or result file is missing or malformed."""


@dataclass(frozen=True)
class PrepassHit:
    """One hit from prepass.json."""

    hit_id: str
    rule: Rule
    certainty: Certainty

    @classmethod
    def from_dict(cls: type[PrepassHit], data: dict[str, Any]) -> PrepassHit:
        """Build a hit from its prepass.json entry."""
        return cls(
            hit_id=data["id"],
            rule=Rule(data["rule"]),
            certainty=Certainty(data["certainty"]),
        )


@dataclass(frozen=True)
class BestEffortFile:
    """A file a missing linter would have checked."""

    tool: str
    path: str


@dataclass(frozen=True)
class PrepassView:
    """The parts of prepass.json the gate needs."""

    status: str
    base: str
    diff_digest: str
    hits: tuple[PrepassHit, ...]
    best_effort: tuple[BestEffortFile, ...]

    @classmethod
    def from_dict(
        cls: type[PrepassView],
        data: dict[str, Any],
    ) -> PrepassView:
        """Build the view; a TOOLS_MISSING report has no digest or hits."""
        status: str = data["status"]
        if status not in PREPASS_RAN:
            return cls(
                status=status,
                base="",
                diff_digest="",
                hits=(),
                best_effort=(),
            )
        return cls(
            status=status,
            base=data["base"],
            diff_digest=data["diff_digest"],
            hits=tuple(PrepassHit.from_dict(item) for item in data["hits"]),
            best_effort=tuple(
                BestEffortFile(tool=entry["tool"], path=path)
                for entry in data.get("best_effort", [])
                for path in entry["files"]
            ),
        )


@dataclass(frozen=True)
class Finding:
    """One finding in result.json."""

    finding_id: str
    severity: Severity
    rule: Rule

    @classmethod
    def from_dict(cls: type[Finding], data: dict[str, Any]) -> Finding:
        """Build a finding from its result.json entry."""
        return cls(
            finding_id=data["id"],
            severity=Severity(data["severity"]),
            rule=Rule(data["rule"]),
        )


@dataclass(frozen=True)
class HitDecision:
    """The reviewer's decision on one pre-pass hit."""

    hit_id: str
    decision: Decision
    finding_id: str | None
    reason: str

    @classmethod
    def from_dict(
        cls: type[HitDecision],
        data: dict[str, Any],
    ) -> HitDecision:
        """Build a decision from its result.json entry."""
        return cls(
            hit_id=data["id"],
            decision=Decision(data["decision"]),
            finding_id=data.get("finding"),
            reason=str(data.get("reason", "")).strip(),
        )


@dataclass(frozen=True)
class ReviewWarning:
    """A WARNING the reviewer raised: passes, but a human must see it."""

    warning_id: str
    tool: str
    location: str
    message: str

    @property
    def path(self: ReviewWarning) -> str:
        """Return the file part of the location."""
        return self.location.split(":", 1)[0]

    @classmethod
    def from_dict(
        cls: type[ReviewWarning],
        data: dict[str, Any],
    ) -> ReviewWarning:
        """Build a warning from its result.json entry.

        Raises:
            ValueError: If the entry's severity is not WARNING.
        """
        if Severity(data["severity"]) is not Severity.WARNING:
            raise ValueError(f"{data['id']}: warnings must be WARNING")
        return cls(
            warning_id=data["id"],
            tool=data.get("tool") or "",
            location=data["location"],
            message=data["message"],
        )

    def to_dict(self: ReviewWarning) -> dict[str, str]:
        """Return the warning as printed in the gate's output."""
        return {
            "id": self.warning_id,
            "severity": Severity.WARNING.value,
            "location": self.location,
            "message": self.message,
        }


@dataclass(frozen=True)
class ResultView:
    """The pipeline's result.json."""

    prepass_digest: str
    status: str
    verdict: Verdict
    findings: tuple[Finding, ...]
    decisions: tuple[HitDecision, ...]
    warnings: tuple[ReviewWarning, ...]

    @classmethod
    def from_dict(cls: type[ResultView], data: dict[str, Any]) -> ResultView:
        """Build the view from the parsed result.json object."""
        return cls(
            prepass_digest=data["prepass_digest"],
            status=data["status"],
            verdict=Verdict(data["verdict"]),
            findings=tuple(
                Finding.from_dict(item) for item in data["findings"]
            ),
            decisions=tuple(
                HitDecision.from_dict(item) for item in data["prepass"]
            ),
            warnings=tuple(
                ReviewWarning.from_dict(item)
                for item in data.get("warnings", [])
            ),
        )


@dataclass(frozen=True)
class GatePolicy:
    """Which checks run and which verdicts block."""

    block_on_notes: bool
    block_on_warnings: bool
    check_freshness: bool


@dataclass(frozen=True)
class GateOutcome:
    """The gate's decision and the reasons behind it."""

    passed: bool
    reasons: tuple[str, ...]
    finding_count: int
    must_fix_count: int
    hit_count: int
    dismissed_count: int
    warnings: tuple[ReviewWarning, ...]

    def to_dict(self: GateOutcome) -> dict[str, Any]:
        """Return the JSON object the gate prints."""
        return {
            "gate": "pass" if self.passed else "fail",
            "reasons": list(self.reasons),
            "needs_human_review": bool(self.warnings),
            "warnings": [warning.to_dict() for warning in self.warnings],
            "counts": {
                "findings": self.finding_count,
                "must_fix": self.must_fix_count,
                "prepass_hits": self.hit_count,
                "dismissed_leads": self.dismissed_count,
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
    prepass_path: Path,
    result_path: Path,
) -> tuple[PrepassView, ResultView]:
    """Parse the pre-pass and result files into typed views.

    Raises:
        InputError: If either file is missing a field or has a bad value.
    """
    prepass_data: dict[str, Any] = load_json_object(prepass_path)
    result_data: dict[str, Any] = load_json_object(result_path)
    try:
        prepass: PrepassView = PrepassView.from_dict(prepass_data)
        result: ResultView = ResultView.from_dict(result_data)
    except (KeyError, TypeError, ValueError) as error:
        logger.error("Malformed pre-pass or result: %r", error)
        raise InputError(f"malformed pre-pass or result: {error!r}") from error
    return prepass, result


def freshness_reasons(
    prepass: PrepassView,
    result: ResultView,
    ignored_dirs: tuple[Path, ...],
) -> list[str]:
    """Check that the result covers the pre-pass, and it the current code.

    Raises:
        PlanError: If the current diff cannot be computed.
    """
    reasons: list[str] = []
    if result.prepass_digest != prepass.diff_digest:
        reasons.append("result does not belong to this pre-pass")
    repo_root: Path = find_repo_root(Path.cwd())
    current_digest: str = compute_diff_digest(
        repo_root,
        prepass.base,
        ignored_dirs,
    )
    if current_digest != prepass.diff_digest:
        reasons.append("code changed since the pre-pass; re-run review")
    return reasons


def coverage_reasons(prepass: PrepassView, result: ResultView) -> list[str]:
    """Check that every pre-pass hit has exactly one valid decision."""
    findings: dict[str, Finding] = {
        finding.finding_id: finding for finding in result.findings
    }
    decisions: dict[str, HitDecision] = {
        decision.hit_id: decision for decision in result.decisions
    }
    reasons: list[str] = []
    if len(decisions) != len(result.decisions):
        reasons.append("a pre-pass hit has more than one decision")
    hit_ids: set[str] = {hit.hit_id for hit in prepass.hits}
    unknown: list[str] = sorted(set(decisions) - hit_ids)
    if unknown:
        reasons.append(f"decisions name unknown pre-pass hits: {unknown}")
    hit: PrepassHit
    for hit in prepass.hits:
        reason: str | None = _decision_problem(
            hit,
            decisions.get(hit.hit_id),
            findings,
        )
        if reason is not None:
            reasons.append(reason)
    return reasons


def _decision_problem(
    hit: PrepassHit,
    decision: HitDecision | None,
    findings: dict[str, Finding],
) -> str | None:
    if decision is None:
        return f"{hit.hit_id}: no decision"
    if decision.decision is Decision.DISMISSED:
        if hit.certainty is Certainty.EXACT:
            return f"{hit.hit_id}: exact hit dismissed"
        if not decision.reason:
            return f"{hit.hit_id}: dismissed without a reason"
        return None
    finding: Finding | None = findings.get(decision.finding_id or "")
    if finding is None:
        return f"{hit.hit_id}: confirmed into a missing finding"
    if finding.rule is not hit.rule:
        return (
            f"{hit.hit_id}: {hit.rule.value} hit confirmed as "
            f"{finding.rule.value} finding {finding.finding_id}"
        )
    return None


def warning_reasons(prepass: PrepassView, result: ResultView) -> list[str]:
    """Check that every best-effort file carries a WARNING for its tool."""
    warned: set[tuple[str, str]] = {
        (warning.tool, warning.path) for warning in result.warnings
    }
    return [
        f"no WARNING for the best-effort {item.tool} check of {item.path}"
        for item in prepass.best_effort
        if (item.tool, item.path) not in warned
    ]


def consistency_reasons(result: ResultView) -> list[str]:
    """Check severities against rules, and the verdict against both."""
    reasons: list[str] = [
        f"{finding.finding_id}: {finding.rule.value} findings are "
        f"{severity_for(finding.rule).value}"
        for finding in result.findings
        if finding.severity is not severity_for(finding.rule)
    ]
    expected: Verdict = expected_verdict(
        [severity_for(finding.rule) for finding in result.findings],
    )
    if result.verdict is not expected:
        reasons.append(
            f"verdict {result.verdict.value} should be {expected.value}",
        )
    return reasons


def policy_reasons(result: ResultView, policy: GatePolicy) -> list[str]:
    """Apply the pass policy to the verdict and warnings."""
    reasons: list[str] = []
    if result.verdict is Verdict.CHANGES_REQUESTED:
        reasons.append("verdict is CHANGES_REQUESTED")
    is_notes: bool = result.verdict is Verdict.PASS_WITH_NOTES
    if policy.block_on_notes and is_notes:
        reasons.append("verdict is PASS_WITH_NOTES and notes are blocking")
    if policy.block_on_warnings and result.warnings:
        reasons.append("review has WARNINGs and warnings are blocking")
    return reasons


def evaluate(
    prepass: PrepassView,
    result: ResultView,
    policy: GatePolicy,
    ignored_dirs: tuple[Path, ...] = (),
) -> GateOutcome:
    """Run every gate check and combine the results.

    Args:
        prepass: The pre-pass report the review used.
        result: The pipeline's result.
        policy: What blocks the gate. With check_freshness False, the
            result isn't compared against the current code (for gating
            a stored result after the fact).
        ignored_dirs: Artifact directories left out of the diff digest.

    Returns:
        The gate decision; it passes only if no check produced a reason.

    Raises:
        PlanError: If freshness is checked and git fails.
    """
    reasons: list[str] = []
    if prepass.status not in PREPASS_RAN:
        reasons.append(f"pre-pass status is {prepass.status}")
    elif policy.check_freshness:
        reasons.extend(freshness_reasons(prepass, result, ignored_dirs))
    if result.status != RESULT_REVIEWED:
        reasons.append(f"result status is {result.status}")
    reasons.extend(coverage_reasons(prepass, result))
    reasons.extend(warning_reasons(prepass, result))
    reasons.extend(consistency_reasons(result))
    reasons.extend(policy_reasons(result, policy))
    return GateOutcome(
        passed=not reasons,
        reasons=tuple(reasons),
        finding_count=len(result.findings),
        must_fix_count=sum(
            1 for finding in result.findings
            if severity_for(finding.rule) is Severity.MUST_FIX
        ),
        hit_count=len(prepass.hits),
        dismissed_count=sum(
            1 for decision in result.decisions
            if decision.decision is Decision.DISMISSED
        ),
        warnings=result.warnings,
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Gate a readability-review result against its pre-pass.",
    )
    parser.add_argument("--prepass", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument(
        "--block-on-notes",
        action="store_true",
        help="fail on PASS_WITH_NOTES too",
    )
    parser.add_argument(
        "--block-on-warnings",
        action="store_true",
        help="fail when the review has WARNINGs (best-effort checks)",
    )
    parser.add_argument(
        "--skip-freshness",
        action="store_true",
        help="don't compare the pre-pass against the current code",
    )
    return parser.parse_args(argv)


def _print_failure(reason: str) -> None:
    print(json.dumps({"gate": "fail", "reasons": [reason]}))


def main(argv: list[str]) -> int:
    """Run the gate CLI and return its exit code."""
    logging.basicConfig(
        level=logging.WARNING,
        format="readability_gate: %(message)s",
    )
    args: argparse.Namespace = _parse_args(argv)
    try:
        prepass: PrepassView
        result: ResultView
        prepass, result = load_views(args.prepass, args.result)
        outcome: GateOutcome = evaluate(
            prepass,
            result,
            GatePolicy(
                block_on_notes=args.block_on_notes,
                block_on_warnings=args.block_on_warnings,
                check_freshness=not args.skip_freshness,
            ),
            ignored_dirs=artifact_dirs([args.prepass, args.result]),
        )
    except InputError as error:
        logger.error("gate input error: %s", error)
        _print_failure(str(error))
        return EXIT_BAD_INPUT
    except PlanError as error:
        logger.error("freshness check failed: %s", error)
        _print_failure(f"freshness check failed: {error}")
        return EXIT_BAD_INPUT
    print(json.dumps(outcome.to_dict()))
    return EXIT_PASS if outcome.passed else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
