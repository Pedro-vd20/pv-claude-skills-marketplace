"""Rule IDs, severity tiers, and verdict logic for the readability review.

Shared by readability_prepass.py and readability_gate.py so both agree on
which rules block a change. The rule text itself lives in
agents/readability-reviewer.md.
"""

from __future__ import annotations

from enum import Enum


class Rule(Enum):
    """A readability rule, numbered as in the reviewer agent."""

    R1 = "R1"
    R2 = "R2"
    R3 = "R3"
    R4 = "R4"
    R5 = "R5"
    R6 = "R6"
    R7 = "R7"
    R8 = "R8"
    R9 = "R9"
    R10 = "R10"
    R11 = "R11"
    R12 = "R12"
    R13 = "R13"


class Severity(Enum):
    """How much an item blocks the change.

    MUST_FIX blocks it. SHOULD_FIX doesn't. WARNING doesn't either, but
    whoever called the reviewer must show it to the user.
    """

    MUST_FIX = "MUST_FIX"
    SHOULD_FIX = "SHOULD_FIX"
    WARNING = "WARNING"


class Verdict(Enum):
    """The review's overall verdict."""

    PASS = "PASS"
    PASS_WITH_NOTES = "PASS_WITH_NOTES"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"


class Certainty(Enum):
    """How far a pre-pass hit can be trusted without the reviewer."""

    EXACT = "exact"
    LEAD = "lead"


# R1-R8 are the owner's hard rules; R9-R13 are advisory.
MUST_FIX_RULES: frozenset[Rule] = frozenset({
    Rule.R1,
    Rule.R2,
    Rule.R3,
    Rule.R4,
    Rule.R5,
    Rule.R6,
    Rule.R7,
    Rule.R8,
})


def severity_for(rule: Rule) -> Severity:
    """Return the severity every finding under this rule must carry."""
    if rule in MUST_FIX_RULES:
        return Severity.MUST_FIX
    return Severity.SHOULD_FIX


def expected_verdict(severities: list[Severity]) -> Verdict:
    """Return the verdict that a set of finding severities implies.

    Args:
        severities: The severity of every reported finding.

    Returns:
        CHANGES_REQUESTED if any finding is MUST_FIX, PASS_WITH_NOTES if
        there are only SHOULD_FIX findings, and PASS if there are none.
    """
    if Severity.MUST_FIX in severities:
        return Verdict.CHANGES_REQUESTED
    if severities:
        return Verdict.PASS_WITH_NOTES
    return Verdict.PASS
