from __future__ import annotations

import json
import logging
from typing import Any

from icarus.settings import SETTINGS

# ---------------------------------------------------------------------------
# Event taxonomy — all modules must use these constants; no inline strings
# ---------------------------------------------------------------------------

EVENT_PARSE_STARTED = "parse_started"
EVENT_PARSE_COMPLETED = "parse_completed"
EVENT_SAFETY_BLOCKED = "safety_blocked"
EVENT_CONFIRMATION_REQUESTED = "confirmation_requested"
EVENT_STEP_STARTED = "step_started"
EVENT_STEP_SUCCEEDED = "step_succeeded"
EVENT_STEP_FAILED = "step_failed"
EVENT_SESSION_EXPIRED = "session_expired"
EVENT_SESSION_RESET = "session_reset"
EVENT_UNSUPPORTED_CAPABILITY = "unsupported_capability"

ALL_EVENTS: frozenset[str] = frozenset({
    EVENT_PARSE_STARTED,
    EVENT_PARSE_COMPLETED,
    EVENT_SAFETY_BLOCKED,
    EVENT_CONFIRMATION_REQUESTED,
    EVENT_STEP_STARTED,
    EVENT_STEP_SUCCEEDED,
    EVENT_STEP_FAILED,
    EVENT_SESSION_EXPIRED,
    EVENT_SESSION_RESET,
    EVENT_UNSUPPORTED_CAPABILITY,
})

# ---------------------------------------------------------------------------
# Secret redaction
# ---------------------------------------------------------------------------

_SECRET_SUBSTRINGS: frozenset[str] = frozenset({
    "password", "token", "secret", "api_key", "apikey", "credential",
})
_REDACTED = "[REDACTED]"


def _redact(fields: dict[str, Any]) -> dict[str, Any]:
    return {
        k: _REDACTED if any(s in k.lower() for s in _SECRET_SUBSTRINGS) else v
        for k, v in fields.items()
    }


# ---------------------------------------------------------------------------
# Formatter
# ---------------------------------------------------------------------------

class StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": record.created,
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            "message": record.getMessage(),
        }
        extra = getattr(record, "fields", {})
        if extra:
            payload["fields"] = extra
        return json.dumps(payload, default=str)


# ---------------------------------------------------------------------------
# Logger factory
# ---------------------------------------------------------------------------

def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredFormatter())
        logger.addHandler(handler)
        logger.setLevel(SETTINGS.log_level)
        logger.propagate = False
    return logger


# ---------------------------------------------------------------------------
# Core emit helper
# ---------------------------------------------------------------------------

def emit_event(
    logger: logging.Logger,
    event: str,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    if logger.isEnabledFor(level):
        safe_fields = _redact(fields)
        logger.log(level, event, extra={"event": event, "fields": safe_fields})


# ---------------------------------------------------------------------------
# Per-event helpers — thin wrappers that enforce correct event names and levels
# ---------------------------------------------------------------------------

def log_parse_started(logger: logging.Logger, raw_input: str) -> None:
    emit_event(logger, EVENT_PARSE_STARTED, raw_input_len=len(raw_input))


def log_parse_completed(
    logger: logging.Logger, task_type: str, parser_version: str
) -> None:
    emit_event(
        logger, EVENT_PARSE_COMPLETED,
        task_type=task_type, parser_version=parser_version,
    )


def log_safety_blocked(
    logger: logging.Logger,
    reason: str,
    risk_level: str,
    triggered_rules: list[str],
) -> None:
    emit_event(
        logger, EVENT_SAFETY_BLOCKED,
        level=logging.WARNING,
        reason=reason, risk_level=risk_level, triggered_rules=triggered_rules,
    )


def log_confirmation_requested(logger: logging.Logger, prompt: str) -> None:
    emit_event(logger, EVENT_CONFIRMATION_REQUESTED, prompt=prompt)


def log_step_started(
    logger: logging.Logger, step_id: str, tool_id: str
) -> None:
    emit_event(logger, EVENT_STEP_STARTED, step_id=step_id, tool_id=tool_id)


def log_step_succeeded(
    logger: logging.Logger, step_id: str, tool_id: str, duration_ms: int
) -> None:
    emit_event(
        logger, EVENT_STEP_SUCCEEDED,
        step_id=step_id, tool_id=tool_id, duration_ms=duration_ms,
    )


def log_step_failed(
    logger: logging.Logger,
    step_id: str,
    tool_id: str,
    error_type: str,
    message: str,
) -> None:
    # Distinct from unsupported_capability: this is a runtime execution failure,
    # not a missing feature.
    emit_event(
        logger, EVENT_STEP_FAILED,
        level=logging.ERROR,
        step_id=step_id, tool_id=tool_id,
        error_type=error_type, message=message,
    )


def log_session_expired(logger: logging.Logger, session_id: str) -> None:
    emit_event(
        logger, EVENT_SESSION_EXPIRED,
        level=logging.WARNING,
        session_id=session_id,
    )


def log_session_reset(logger: logging.Logger, session_id: str) -> None:
    emit_event(logger, EVENT_SESSION_RESET, session_id=session_id)


def log_unsupported_capability(
    logger: logging.Logger, capability: str, reason: str
) -> None:
    # Distinct from step_failed: this signals a missing/unimplemented feature,
    # not a runtime error in an otherwise supported operation.
    emit_event(
        logger, EVENT_UNSUPPORTED_CAPABILITY,
        level=logging.WARNING,
        capability=capability, reason=reason,
    )
