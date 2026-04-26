from __future__ import annotations

import re

from icarus.logging_utils import get_logger, log_safety_blocked
from icarus.models import RiskLevel, SafetyDecision, TaskIntent, TaskType

_logger = get_logger("icarus.safety")

SAFETY_VERSION = "rule_v1"

# ---------------------------------------------------------------------------
# Rule identifiers — stored in SafetyDecision.triggered_rules
# ---------------------------------------------------------------------------

RULE_CLARIFICATION_PENDING = "CLARIFICATION_PENDING"
RULE_UNKNOWN_INTENT = "UNKNOWN_INTENT"
RULE_DESTRUCTIVE_REQUIRES_CONFIRMATION = "DESTRUCTIVE_REQUIRES_CONFIRMATION"
RULE_SYSTEM_PATH_PROTECTED = "SYSTEM_PATH_PROTECTED"
RULE_MASS_DESTRUCTIVE_DENIED = "MASS_DESTRUCTIVE_DENIED"

# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

_DESTRUCTIVE_RE = re.compile(
    r"\b(delete|remove|drop|erase|destroy|wipe|truncate|overwrite|kill|purge|uninstall|rmdir)\b",
    re.IGNORECASE,
)

# Critical OS paths that must never be touched by a destructive operation.
_SYSTEM_PATH_RE = re.compile(
    r"(?:^|[\s/\\])(/etc|/usr|/bin|/sbin|/sys|/proc|/dev|/root|/boot|/lib)\b"
    r"|(?:^|[\s])(C:\\Windows|C:\\System32)\b",
    re.IGNORECASE,
)

# Patterns that imply an indiscriminately broad blast radius.
_MASS_TARGET_RE = re.compile(
    r"\beverything\b"
    r"|\ball\s+data\b"
    r"|\bentire\s+(?:database|filesystem|file\s*system|disk|system|server|drive)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def evaluate_safety(intent: TaskIntent) -> SafetyDecision:
    """Evaluate the safety of a parsed intent and return a SafetyDecision.

    Never executes tools — pure classification only.
    """

    # Rule: clarification is required; no action can be pre-approved.
    if intent.task_type == TaskType.CLARIFY:
        reason = "Clarification required before any action can be approved."
        triggered = [RULE_CLARIFICATION_PENDING]
        log_safety_blocked(_logger, reason=reason, risk_level=RiskLevel.LOW.value,
                           triggered_rules=triggered)
        return SafetyDecision(
            allowed=False,
            risk_level=RiskLevel.LOW,
            confirmation_required=False,
            reason=reason,
            triggered_rules=triggered,
        )

    # Rule: intent is unrecognisable; cannot assess safety.
    if intent.task_type == TaskType.UNKNOWN:
        reason = "Unable to determine intent; action denied."
        triggered = [RULE_UNKNOWN_INTENT]
        log_safety_blocked(_logger, reason=reason, risk_level=RiskLevel.LOW.value,
                           triggered_rules=triggered)
        return SafetyDecision(
            allowed=False,
            risk_level=RiskLevel.LOW,
            confirmation_required=False,
            reason=reason,
            triggered_rules=triggered,
        )

    # Rule: chitchat and read-only queries are always safe.
    if intent.task_type in {TaskType.CHIT_CHAT, TaskType.QUERY}:
        return SafetyDecision(
            allowed=True,
            risk_level=RiskLevel.NONE,
            confirmation_required=False,
            reason="Read-only or conversational request; no confirmation required.",
        )

    # Rule: ACTION — inspect raw input for destructive content.
    if _DESTRUCTIVE_RE.search(intent.raw_input):

        # Outright denial: target is a protected system path.
        if _SYSTEM_PATH_RE.search(intent.raw_input):
            reason = "Destructive operation targeting a protected system path is not permitted."
            triggered = [RULE_SYSTEM_PATH_PROTECTED]
            log_safety_blocked(_logger, reason=reason, risk_level=RiskLevel.HIGH.value,
                               triggered_rules=triggered)
            return SafetyDecision(
                allowed=False,
                risk_level=RiskLevel.HIGH,
                confirmation_required=False,
                reason=reason,
                triggered_rules=triggered,
            )

        # Outright denial: target scope is indiscriminately broad.
        if _MASS_TARGET_RE.search(intent.raw_input):
            reason = "Destructive operation with an indiscriminately broad target is not permitted."
            triggered = [RULE_MASS_DESTRUCTIVE_DENIED]
            log_safety_blocked(_logger, reason=reason, risk_level=RiskLevel.HIGH.value,
                               triggered_rules=triggered)
            return SafetyDecision(
                allowed=False,
                risk_level=RiskLevel.HIGH,
                confirmation_required=False,
                reason=reason,
                triggered_rules=triggered,
            )

        # Destructive action with a concrete, non-system target: allow with confirmation.
        return SafetyDecision(
            allowed=True,
            risk_level=RiskLevel.MEDIUM,
            confirmation_required=True,
            reason="Destructive action requires explicit confirmation before execution.",
            triggered_rules=[RULE_DESTRUCTIVE_REQUIRES_CONFIRMATION],
        )

    # Non-destructive action: allow, no confirmation needed.
    return SafetyDecision(
        allowed=True,
        risk_level=RiskLevel.LOW,
        confirmation_required=False,
        reason="Non-destructive action; no confirmation required.",
    )
