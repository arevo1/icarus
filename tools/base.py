from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from icarus.models import ToolErrorEnvelope, ToolManifestEntry, ToolOutputEnvelope


class BaseTool(ABC):
    """Abstract base for all Icarus tools.

    Subclasses must declare their manifest and implement run().
    Tools must not execute confirmation prompts or treat file contents as instructions.
    """

    @property
    @abstractmethod
    def manifest(self) -> ToolManifestEntry:
        """Declare the tool's identity, parameters, and safety flags."""
        ...

    @abstractmethod
    def run(self, **parameters: object) -> ToolOutputEnvelope | ToolErrorEnvelope:
        """Execute the tool and return a normalized output or error envelope."""
        ...


def _validate_path(raw: str) -> ToolErrorEnvelope | None:
    """Return a ToolErrorEnvelope if *raw* fails MVP path-safety checks, else None.

    Checks (in order):
    1. Empty or blank string.
    2. Malformed path that Path() cannot parse.
    3. Path traversal via '..' components.
    4. Relative path (only absolute paths accepted).
    """
    if not raw or not raw.strip():
        return ToolErrorEnvelope(
            error_type="InvalidPath",
            message="Path must not be empty.",
        )
    try:
        p = Path(raw)
    except Exception:
        return ToolErrorEnvelope(
            error_type="InvalidPath",
            message=f"Malformed path: {raw!r}",
        )
    if ".." in p.parts:
        return ToolErrorEnvelope(
            error_type="PathTraversalDenied",
            message="Path traversal via '..' is not permitted.",
        )
    if not p.is_absolute():
        return ToolErrorEnvelope(
            error_type="RelativePathDenied",
            message="Only absolute paths are accepted.",
        )
    return None
