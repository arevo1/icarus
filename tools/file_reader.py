from __future__ import annotations

from pathlib import Path

from icarus.logging_utils import (
    EVENT_STEP_FAILED,
    EVENT_STEP_STARTED,
    EVENT_STEP_SUCCEEDED,
    emit_event,
    get_logger,
)
from icarus.models import (
    ParameterSchema,
    ToolErrorEnvelope,
    ToolManifestEntry,
    ToolOutputEnvelope,
)
from icarus.tools.base import BaseTool, _validate_path

_logger = get_logger("icarus.tools.file_reader")

TOOL_ID = "file_reader"


class FileReaderTool(BaseTool):
    """Reads the text content of a file and returns a normalized output envelope."""

    @property
    def manifest(self) -> ToolManifestEntry:
        return ToolManifestEntry(
            tool_id=TOOL_ID,
            name="File Reader",
            description="Reads the text content of a file at the given absolute path.",
            parameters=[
                ParameterSchema(
                    name="path",
                    type="str",
                    required=True,
                    description="Absolute path of the file to read.",
                )
            ],
            read_only=True,
            destructive=False,
            requires_confirmation=False,
        )

    def run(self, *, path: str, **_: object) -> ToolOutputEnvelope | ToolErrorEnvelope:
        emit_event(_logger, EVENT_STEP_STARTED, tool_id=TOOL_ID)

        err = _validate_path(path)
        if err:
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=err.error_type, message=err.message)
            return err

        p = Path(path).resolve()

        if p.is_dir():
            envelope = ToolErrorEnvelope(
                error_type="IsADirectoryError",
                message=f"Path is a directory, not a file: {path}",
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope

        try:
            text = p.read_text(encoding="utf-8")
        except FileNotFoundError:
            envelope = ToolErrorEnvelope(
                error_type="FileNotFoundError",
                message=f"File not found: {path}",
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope
        except PermissionError:
            envelope = ToolErrorEnvelope(
                error_type="PermissionError",
                message=f"Permission denied reading: {path}",
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope
        except OSError as exc:
            envelope = ToolErrorEnvelope(
                error_type=type(exc).__name__,
                message=str(exc),
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope

        emit_event(_logger, EVENT_STEP_SUCCEEDED, tool_id=TOOL_ID)
        return ToolOutputEnvelope(content={"path": str(p), "text": text})
