from __future__ import annotations

from icarus.logging_utils import get_logger, log_unsupported_capability
from icarus.models import ToolManifestEntry
from icarus.tools.base import BaseTool
from icarus.tools.file_delete import FileDeleteTool
from icarus.tools.file_reader import FileReaderTool

_logger = get_logger("icarus.registry")


# ---------------------------------------------------------------------------
# Registry-specific exceptions
# ---------------------------------------------------------------------------

class DuplicateToolError(ValueError):
    """Raised when the same tool_id is registered more than once."""


class ToolNotFoundError(LookupError):
    """Raised when a requested tool_id is not present in the registry."""


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class ToolRegistry:
    """Maps tool_id → BaseTool instance.

    Single source of truth for which tools are available to the planner and
    executor.  Planners and executors must not import concrete tool classes
    directly; they must resolve capabilities through this registry.
    """

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def register(self, tool: BaseTool) -> None:
        """Add *tool* to the registry.

        Raises DuplicateToolError if a tool with the same tool_id is already
        registered.  Silent overwrite is not permitted.
        """
        tool_id = tool.manifest.tool_id
        if tool_id in self._tools:
            raise DuplicateToolError(
                f"Tool '{tool_id}' is already registered. "
                "Duplicate registration is not permitted."
            )
        self._tools[tool_id] = tool

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, tool_id: str) -> BaseTool:
        """Return the tool registered under *tool_id*.

        Raises ToolNotFoundError (and emits an unsupported-capability event)
        if the tool_id is absent.
        """
        tool = self._tools.get(tool_id)
        if tool is None:
            log_unsupported_capability(
                _logger,
                capability=tool_id,
                reason="tool not registered",
            )
            raise ToolNotFoundError(
                f"No tool registered with id '{tool_id}'."
            )
        return tool

    # ------------------------------------------------------------------
    # Manifest queries
    # ------------------------------------------------------------------

    def active_manifests(self) -> list[ToolManifestEntry]:
        """Return manifests for every registered tool whose enabled flag is True."""
        return [t.manifest for t in self._tools.values() if t.manifest.enabled]

    def all_tool_ids(self) -> list[str]:
        """Return tool_ids for all registered tools, including disabled ones."""
        return list(self._tools.keys())

    # ------------------------------------------------------------------
    # Dunder helpers
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, tool_id: str) -> bool:
        return tool_id in self._tools


# ---------------------------------------------------------------------------
# Default registry — pre-loaded with all MVP tools
# ---------------------------------------------------------------------------

REGISTRY: ToolRegistry = ToolRegistry()
REGISTRY.register(FileReaderTool())
REGISTRY.register(FileDeleteTool())
