from __future__ import annotations

import uuid

from icarus.logging_utils import get_logger, log_unsupported_capability
from icarus.models import (
    Plan,
    PlanStatus,
    PlanStep,
    SafetyDecision,
    TaskIntent,
    TaskType,
)
from icarus.registry import REGISTRY, ToolRegistry

_logger = get_logger("icarus.planner")

PLANNER_VERSION = "rule_v1"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _extract_path(intent: TaskIntent) -> str | None:
    """Return the first usable path from intent entities, or None.

    Prefers explicit path strings (Unix/Windows) over quoted strings.
    """
    paths = intent.entities.get("paths", [])
    if paths:
        return str(paths[0])
    quoted = intent.entities.get("quoted", [])
    if quoted:
        return str(quoted[0])
    return None


def _zero_step(
    intent: TaskIntent,
    safety: SafetyDecision,
    status: PlanStatus,
) -> Plan:
    return Plan(
        intent=intent,
        safety=safety,
        steps=[],
        status=status,
        planner_version=PLANNER_VERSION,
    )


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

class Planner:
    """Converts a parsed, safety-evaluated intent into an executable Plan.

    Rules:
    - Does not execute tools.
    - Does not ask for confirmation directly.
    - Does not fabricate capabilities absent from the registry.
    - Only uses tools present in the registry's active manifest.
    """

    def __init__(self, registry: ToolRegistry = REGISTRY) -> None:
        self._registry = registry

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_plan(self, intent: TaskIntent, safety: SafetyDecision) -> Plan:
        """Produce a Plan for *intent* given its *safety* evaluation."""
        active_ids = {m.tool_id for m in self._registry.active_manifests()}

        # ── 1. Safety denied (covers CLARIFY, UNKNOWN, hard denials) ──────────
        if not safety.allowed:
            return _zero_step(intent, safety, PlanStatus.ABORTED)

        # ── 2. Chitchat ────────────────────────────────────────────────────────
        # No execution implied; COMPLETED is truthful per STATE_MACHINE.md.
        if intent.task_type == TaskType.CHIT_CHAT:
            return _zero_step(intent, safety, PlanStatus.COMPLETED)

        # ── 3. Query → file_reader ─────────────────────────────────────────────
        if intent.task_type == TaskType.QUERY:
            path = _extract_path(intent)
            if path and "file_reader" in active_ids:
                step = PlanStep(
                    step_id=str(uuid.uuid4()),
                    tool_id="file_reader",
                    parameters={"path": path},
                    description=f"Read file at {path}",
                )
                return Plan(
                    intent=intent,
                    safety=safety,
                    steps=[step],
                    status=PlanStatus.PENDING,
                    planner_version=PLANNER_VERSION,
                )
            log_unsupported_capability(
                _logger,
                capability="file_reader",
                reason=(
                    "no extractable path in entities"
                    if not path
                    else "file_reader not in active registry"
                ),
            )
            return _zero_step(intent, safety, PlanStatus.ABORTED)

        # ── 4. Action ─────────────────────────────────────────────────────────
        if intent.task_type == TaskType.ACTION:
            if safety.confirmation_required:
                # Destructive: map to file_delete if a path is available.
                path = _extract_path(intent)
                if path and "file_delete" in active_ids:
                    step = PlanStep(
                        step_id=str(uuid.uuid4()),
                        tool_id="file_delete",
                        parameters={"path": path},
                        description=f"Delete file at {path}",
                    )
                    return Plan(
                        intent=intent,
                        safety=safety,
                        steps=[step],
                        status=PlanStatus.NEEDS_CONFIRMATION,
                        planner_version=PLANNER_VERSION,
                    )
                log_unsupported_capability(
                    _logger,
                    capability="file_delete",
                    reason=(
                        "no extractable path in entities"
                        if not path
                        else "file_delete not in active registry"
                    ),
                )
            else:
                # Non-destructive action: no tool in registry handles this yet.
                log_unsupported_capability(
                    _logger,
                    capability="non_destructive_action",
                    reason="no registry tool supports this action type",
                )
            return _zero_step(intent, safety, PlanStatus.ABORTED)

        # ── 5. Fallback (unhandled task type) ──────────────────────────────────
        log_unsupported_capability(
            _logger,
            capability=intent.task_type.value,
            reason="no planning rule for this task type",
        )
        return _zero_step(intent, safety, PlanStatus.ABORTED)


# ---------------------------------------------------------------------------
# Default planner — uses the shared default registry
# ---------------------------------------------------------------------------

PLANNER: Planner = Planner()
