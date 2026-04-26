from __future__ import annotations

import time
import uuid

from icarus.executor import Executor
from icarus.intent_parser import parse_intent
from icarus.logging_utils import (
    get_logger,
    log_confirmation_requested,
    log_session_expired,
    log_session_reset,
)
from icarus.models import (
    ConfirmationRequest,
    ConfirmationDecision,
    ExecutionResult,
    OrchestratorResult,
    Plan,
    PlanStatus,
    SessionState,
)
from icarus.planner import Planner
from icarus.registry import REGISTRY, ToolRegistry
from icarus.safety import evaluate_safety
from icarus.settings import SETTINGS, Settings

_logger = get_logger("icarus.orchestrator")


class Orchestrator:
    """Coordinates parse, safety, planning, confirmation, and execution."""

    def __init__(
        self,
        registry: ToolRegistry = REGISTRY,
        settings: Settings = SETTINGS,
        executor: Executor | None = None,
    ) -> None:
        self._registry = registry
        self._settings = settings
        self._planner = Planner(registry=registry)
        self._executor = executor if executor is not None else Executor(registry=registry)
        self._sessions: dict[str, SessionState] = {}

    def handle(self, user_input: str, session_id: str) -> OrchestratorResult:
        session = self._active_session(session_id)
        if session is None:
            session = self._new_session(session_id)

        intent = self._normalize_intent_paths(parse_intent(user_input))
        safety = evaluate_safety(intent)
        plan = self._planner.create_plan(intent, safety)
        session = session.model_copy(
            update={
                "last_user_input": user_input,
                "pending_plan": None,
                "pending_confirmation": ConfirmationRequest(),
                "last_updated_at": time.time(),
            }
        )

        if plan.status == PlanStatus.NEEDS_CONFIRMATION:
            confirmation = self._confirmation_for(plan)
            self._sessions[session_id] = session.model_copy(
                update={
                    "pending_plan": plan,
                    "pending_confirmation": confirmation,
                    "last_updated_at": time.time(),
                    "expires_at": self._expires_at(),
                }
            )
            log_confirmation_requested(_logger, confirmation.prompt or "")
            return OrchestratorResult(confirmation=confirmation)

        self._sessions[session_id] = session.model_copy(
            update={"last_updated_at": time.time(), "expires_at": self._expires_at()}
        )
        return OrchestratorResult(execution=self._executor.execute(plan))

    def resume_confirmation(
        self,
        session_id: str,
        approved: bool,
    ) -> OrchestratorResult:
        session = self._active_session(session_id)
        if session is None or session.pending_plan is None:
            return OrchestratorResult(execution=self._empty_resume_result(session_id))

        plan = session.pending_plan
        self._sessions.pop(session_id, None)

        if approved:
            approved_plan = plan.model_copy(update={"status": PlanStatus.RUNNING})
            return OrchestratorResult(execution=self._executor.execute(approved_plan))

        aborted = plan.model_copy(update={"status": PlanStatus.ABORTED})
        return OrchestratorResult(
            execution=ExecutionResult(
                plan=aborted,
                step_results=[],
                final_response="Confirmation denied. Plan was aborted and not executed.",
                status=PlanStatus.ABORTED,
            )
        )

    def reset_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        log_session_reset(_logger, session_id)

    def _active_session(self, session_id: str) -> SessionState | None:
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.expires_at is not None and session.expires_at <= time.time():
            self._sessions.pop(session_id, None)
            log_session_expired(_logger, session_id)
            return None
        return session

    def _new_session(self, session_id: str) -> SessionState:
        now = time.time()
        session = SessionState(
            session_id=session_id,
            created_at=now,
            last_updated_at=now,
            expires_at=now + self._settings.session_ttl_seconds,
        )
        self._sessions[session_id] = session
        return session

    def _expires_at(self) -> float:
        return time.time() + self._settings.session_ttl_seconds

    @staticmethod
    def _confirmation_for(plan: Plan) -> ConfirmationRequest:
        target = ""
        if plan.steps:
            raw_target = plan.steps[0].parameters.get("path", "")
            target = str(raw_target)
        prompt = f"Approve execution of this destructive plan?"
        if target:
            prompt = f"Approve deletion of {target}?"
        return ConfirmationRequest(
            required=True,
            prompt=prompt,
            decision=ConfirmationDecision.PENDING,
        )

    @staticmethod
    def _normalize_intent_paths(intent):
        quoted = intent.entities.get("quoted", [])
        if not quoted:
            return intent

        quoted_path = next(
            (str(value) for value in quoted if Orchestrator._looks_absolute_path(str(value))),
            None,
        )
        if quoted_path is None:
            return intent

        paths = [quoted_path]
        paths.extend(str(path) for path in intent.entities.get("paths", []) if str(path) != quoted_path)
        entities = dict(intent.entities)
        entities["paths"] = paths
        return intent.model_copy(update={"entities": entities})

    @staticmethod
    def _looks_absolute_path(value: str) -> bool:
        return value.startswith("/") or (
            len(value) >= 3
            and value[1] == ":"
            and value[2] in {"/", "\\"}
            and value[0].isalpha()
        )

    @staticmethod
    def _empty_resume_result(session_id: str) -> ExecutionResult:
        intent = parse_intent(
            f"resume confirmation for unavailable session {uuid.uuid4()} {session_id}"
        )
        safety = evaluate_safety(intent)
        plan = Plan(intent=intent, safety=safety, steps=[], status=PlanStatus.ABORTED)
        return ExecutionResult(
            plan=plan,
            step_results=[],
            final_response="No pending confirmation found for this session.",
            status=PlanStatus.ABORTED,
        )


ORCHESTRATOR: Orchestrator = Orchestrator()
