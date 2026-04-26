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

_logger = get_logger("icarus.tools.file_delete")

TOOL_ID = "file_delete"


class FileDeleteTool(BaseTool):
    """Permanently deletes a single regular file.

    Destructive — must be confirmed before the executor calls run().
    Refuses to delete directories; deletes symlinks (not their targets).
    """

    @property
    def manifest(self) -> ToolManifestEntry:
        return ToolManifestEntry(
            tool_id=TOOL_ID,
            name="File Delete",
            description="Permanently deletes a single file at the given absolute path.",
            parameters=[
                ParameterSchema(
                    name="path",
                    type="str",
                    required=True,
                    description="Absolute path of the file to delete.",
                )
            ],
            read_only=False,
            destructive=True,
            requires_confirmation=True,
        )

    def run(self, *, path: str, **_: object) -> ToolOutputEnvelope | ToolErrorEnvelope:
        emit_event(_logger, EVENT_STEP_STARTED, tool_id=TOOL_ID)

        err = _validate_path(path)
        if err:
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=err.error_type, message=err.message)
            return err

        p = Path(path).resolve()

        if not p.exists():
            envelope = ToolErrorEnvelope(
                error_type="FileNotFoundError",
                message=f"File not found: {path}",
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope

        if p.is_dir():
            envelope = ToolErrorEnvelope(
                error_type="IsADirectoryError",
                message=f"Will not delete a directory: {path}",
            )
            emit_event(_logger, EVENT_STEP_FAILED, tool_id=TOOL_ID,
                       error_type=envelope.error_type, message=envelope.message)
            return envelope

        try:
            p.unlink()
        except PermissionError:
            envelope = ToolErrorEnvelope(
                error_type="PermissionError",
                message=f"Permission denied deleting: {path}",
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
        return ToolOutputEnvelope(acknowledged=True, message=f"Deleted: {str(p)}")
