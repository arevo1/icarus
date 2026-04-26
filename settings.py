from __future__ import annotations

import os
from dataclasses import dataclass


SESSION_TTL_SECONDS: int = 300
LOG_LEVEL: str = "INFO"
LOG_FORMAT: str = "%(asctime)s %(levelname)s %(name)s %(message)s"
DEFAULT_TOOL_TIMEOUT_SECONDS: int = 30
MAX_PLAN_STEPS: int = 20
REQUIRE_CONFIRMATION_FOR_DESTRUCTIVE: bool = True
ALLOW_DRY_RUN: bool = True


@dataclass(frozen=True)
class Settings:
    session_ttl_seconds: int = SESSION_TTL_SECONDS
    log_level: str = LOG_LEVEL
    log_format: str = LOG_FORMAT
    default_tool_timeout_seconds: int = DEFAULT_TOOL_TIMEOUT_SECONDS
    max_plan_steps: int = MAX_PLAN_STEPS
    require_confirmation_for_destructive: bool = REQUIRE_CONFIRMATION_FOR_DESTRUCTIVE
    allow_dry_run: bool = ALLOW_DRY_RUN


def load_settings() -> Settings:
    """Return a Settings instance, with values overridable via environment variables."""
    return Settings(
        session_ttl_seconds=int(
            os.getenv("ICARUS_SESSION_TTL_SECONDS", str(SESSION_TTL_SECONDS))
        ),
        log_level=os.getenv("ICARUS_LOG_LEVEL", LOG_LEVEL),
        log_format=os.getenv("ICARUS_LOG_FORMAT", LOG_FORMAT),
        default_tool_timeout_seconds=int(
            os.getenv("ICARUS_TOOL_TIMEOUT_SECONDS", str(DEFAULT_TOOL_TIMEOUT_SECONDS))
        ),
        max_plan_steps=int(os.getenv("ICARUS_MAX_PLAN_STEPS", str(MAX_PLAN_STEPS))),
        require_confirmation_for_destructive=os.getenv(
            "ICARUS_REQUIRE_CONFIRMATION", "true"
        ).lower()
        not in {"false", "0", "no"},
        allow_dry_run=os.getenv("ICARUS_ALLOW_DRY_RUN", "true").lower()
        not in {"false", "0", "no"},
    )


SETTINGS: Settings = Settings()
