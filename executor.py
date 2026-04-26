from __future__ import annotations

import time

from icarus.logging_utils import (
    get_logger,
    log_step_failed,
    log_step_started,
    log_step_succeeded,
)
from icarus.models import (
    ExecutionResult,
    Plan,
    PlanStatus,
    PlanStep,
    StepResult,
    TERMINAL_PLAN_STATUSES,
    ToolErrorEnvelope,
    ToolOutputEnvelope,
)
from icarus.registry import REGISTRY, ToolRegistry
from icarus.tools.base import BaseTool

_logger = get_logger("icarus.executor")


def _ms(start: float) -> int:
    return max(0, int((time.time() - start) * 1000))


def _validation_failure(
    step_id: str,
    tool_id: str,
    message: str,
    *,
    error_type: str = "InvalidPlan",
    duration_ms: int = 0,
) -> StepResult:
    error = ToolErrorEnvelope(error_type=error_type, message=message)
    log_step_failed(_logger, step_id, tool_id, error.error_type, error.message)
    return StepResult(
        step_id=step_id,
        tool_id=tool_id,
        success=False,
        error=error,
        duration_ms=duration_ms,
    )


class Executor:
    """Executes plan steps in order and captures normalized step results."""

    def __init__(self, registry: ToolRegistry = REGISTRY) -> None:
        self._registry = registry

    def execute(self, plan: Plan) -> ExecutionResult:
        if plan.status in TERMINAL_PLAN_STATUSES:
            return ExecutionResult(
                plan=plan,
                step_results=[],
                final_response=self._terminal_response(plan),
                status=plan.status,
            )

        if not plan.safety.allowed:
            aborted = plan.model_copy(
                update={"steps": [], "status": PlanStatus.ABORTED}
            )
            return ExecutionResult(
                plan=aborted,
                step_results=[],
                final_response="Plan was denied by safety evaluation and was not executed.",
                status=PlanStatus.ABORTED,
            )

        if plan.safety.confirmation_required and plan.status != PlanStatus.RUNNING:
            gated = (
                plan
                if plan.status == PlanStatus.NEEDS_CONFIRMATION
                else plan.model_copy(update={"status": PlanStatus.NEEDS_CONFIRMATION})
            )
            return ExecutionResult(
                plan=gated,
                step_results=[],
                final_response="Confirmation required. Plan has not been approved for execution.",
                status=PlanStatus.NEEDS_CONFIRMATION,
            )

        if not plan.steps:
            aborted = plan.model_copy(update={"status": PlanStatus.ABORTED})
            return ExecutionResult(
                plan=aborted,
                step_results=[],
                final_response="Plan contains no executable steps.",
                status=PlanStatus.ABORTED,
            )

        validation_error = self._validate_steps(plan.steps)
        if validation_error is not None:
            failed = plan.model_copy(update={"status": PlanStatus.FAILED})
            return ExecutionResult(
                plan=failed,
                step_results=[validation_error],
                final_response=validation_error.error.message,
                status=PlanStatus.FAILED,
            )

        running = (
            plan
            if plan.status == PlanStatus.RUNNING
            else plan.model_copy(update={"status": PlanStatus.RUNNING})
        )

        step_results: list[StepResult] = []
        for step in running.steps:
            result = self._execute_step(
                step,
                confirmation_approved=running.safety.confirmation_required,
            )
            step_results.append(result)
            if not result.success:
                final_plan = running.model_copy(update={"status": PlanStatus.FAILED})
                return ExecutionResult(
                    plan=final_plan,
                    step_results=step_results,
                    final_response=self._build_response(step_results),
                    status=PlanStatus.FAILED,
                )

        final_plan = running.model_copy(update={"status": PlanStatus.COMPLETED})
        return ExecutionResult(
            plan=final_plan,
            step_results=step_results,
            final_response=self._build_success_response(step_results),
            status=PlanStatus.COMPLETED,
        )

    def _validate_steps(self, steps: list[PlanStep]) -> StepResult | None:
        seen: set[str] = set()
        all_ids = {step.step_id for step in steps}
        completed: set[str] = set()

        for step in steps:
            if step.step_id in seen:
                return _validation_failure(
                    step.step_id,
                    step.tool_id,
                    f"Plan contains duplicate step_id '{step.step_id}'.",
                )
            seen.add(step.step_id)

            missing = [dep for dep in step.depends_on if dep not in all_ids]
            if missing:
                return _validation_failure(
                    step.step_id,
                    step.tool_id,
                    f"Step '{step.step_id}' depends on unknown steps: {missing}.",
                )

            unresolved = [dep for dep in step.depends_on if dep not in completed]
            if unresolved:
                return _validation_failure(
                    step.step_id,
                    step.tool_id,
                    (
                        f"Step '{step.step_id}' depends on steps that have not run yet: "
                        f"{unresolved}."
                    ),
                )

            completed.add(step.step_id)

        return None

    def _execute_step(
        self,
        step: PlanStep,
        *,
        confirmation_approved: bool,
    ) -> StepResult:
        start = time.time()

        try:
            tool = self._registry.get(step.tool_id)
        except Exception as exc:
            return _validation_failure(
                step.step_id,
                step.tool_id,
                str(exc),
                error_type=type(exc).__name__,
                duration_ms=_ms(start),
            )

        if tool.manifest.destructive and not confirmation_approved:
            return _validation_failure(
                step.step_id,
                step.tool_id,
                "Destructive step is not approved for execution.",
                error_type="ConfirmationRequired",
                duration_ms=_ms(start),
            )

        log_step_started(_logger, step.step_id, step.tool_id)

        try:
            raw = tool.run(**step.parameters)
        except Exception as exc:
            return _validation_failure(
                step.step_id,
                step.tool_id,
                str(exc),
                error_type=type(exc).__name__,
                duration_ms=_ms(start),
            )

        return self._normalize_step_result(step, tool, raw, _ms(start))

    def _normalize_step_result(
        self,
        step: PlanStep,
        tool: BaseTool,
        raw: object,
        duration_ms: int,
    ) -> StepResult:
        output = self._normalize_output(raw)
        if output is not None:
            log_step_succeeded(_logger, step.step_id, tool.manifest.tool_id, duration_ms)
            return StepResult(
                step_id=step.step_id,
                tool_id=tool.manifest.tool_id,
                success=True,
                output=output,
                duration_ms=duration_ms,
            )

        error = self._normalize_error(raw)
        if error is not None:
            log_step_failed(
                _logger,
                step.step_id,
                tool.manifest.tool_id,
                error.error_type,
                error.message,
            )
            return StepResult(
                step_id=step.step_id,
                tool_id=tool.manifest.tool_id,
                success=False,
                error=error,
                duration_ms=duration_ms,
            )

        malformed = ToolErrorEnvelope(
            error_type="MalformedToolOutput",
            message=(
                f"Tool '{tool.manifest.tool_id}' returned data that could not be "
                "normalized as ToolOutputEnvelope or ToolErrorEnvelope."
            ),
            details={"returned_type": type(raw).__name__},
        )
        log_step_failed(
            _logger,
            step.step_id,
            tool.manifest.tool_id,
            malformed.error_type,
            malformed.message,
        )
        return StepResult(
            step_id=step.step_id,
            tool_id=tool.manifest.tool_id,
            success=False,
            error=malformed,
            duration_ms=duration_ms,
        )

    @staticmethod
    def _normalize_output(raw: object) -> ToolOutputEnvelope | None:
        try:
            if isinstance(raw, ToolOutputEnvelope):
                return ToolOutputEnvelope.model_validate(raw.model_dump())
            if isinstance(raw, dict):
                return ToolOutputEnvelope.model_validate(raw)
        except Exception:
            return None
        return None

    @staticmethod
    def _normalize_error(raw: object) -> ToolErrorEnvelope | None:
        try:
            if isinstance(raw, ToolErrorEnvelope):
                return ToolErrorEnvelope.model_validate(raw.model_dump())
            if isinstance(raw, dict):
                return ToolErrorEnvelope.model_validate(raw)
        except Exception:
            return None
        return None

    @staticmethod
    def _terminal_response(plan: Plan) -> str:
        if plan.status == PlanStatus.COMPLETED:
            return "Plan already completed."
        if plan.status == PlanStatus.FAILED:
            return "Plan already failed."
        if plan.status == PlanStatus.ABORTED:
            if not plan.safety.allowed:
                return "Plan was denied by safety evaluation."
            if plan.intent.clarification_needed:
                question = plan.intent.clarification_question or "Clarification is required."
                return f"Clarification needed: {question}"
            return "Plan was aborted."
        return f"Plan is already terminal: {plan.status.value}."

    @staticmethod
    def _build_success_response(results: list[StepResult]) -> str:
        if len(results) == 1 and results[0].output and results[0].output.message:
            return results[0].output.message
        count = len(results)
        noun = "step" if count == 1 else "steps"
        return f"Executed {count} {noun} successfully."

    @staticmethod
    def _build_response(results: list[StepResult]) -> str:
        failed = next((result for result in results if not result.success), None)
        if failed is None:
            return Executor._build_success_response(results)
        message = failed.error.message if failed.error else "Unknown error."
        return f"Execution failed at step '{failed.step_id}': {message}"


EXECUTOR: Executor = Executor()
