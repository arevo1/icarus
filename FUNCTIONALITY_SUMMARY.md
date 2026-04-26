# Icarus Current Functionality Summary

This document describes what the current codebase does, how the pieces fit
together, and how to start it from the command line.

## High-Level Purpose

Icarus is currently a small MVP orchestration loop for handling one
natural-language request at a time.

It is not yet a general assistant. It can classify a request, evaluate basic
safety rules, build a small execution plan, optionally require confirmation,
and run a registered tool.

The currently supported real capabilities are:

- Read a text file from an absolute path.
- Delete a single file from an absolute path, after confirmation.
- Recognize simple greetings or conversational messages.
- Truthfully abort unsupported or unsafe requests instead of pretending they ran.

## Main Entry Point

The CLI entry point is:

```text
icarus/main.py
```

It exposes a command shaped like:

```powershell
python -m icarus.main "<request>"
```

The command accepts:

- A natural-language request.
- `--session-id` to choose an orchestrator session id.
- `--approve` to approve a pending confirmation.
- `--deny` to deny a pending confirmation.

The CLI prints either:

- A confirmation prompt, if the plan needs approval.
- The final execution response, if execution completed, failed, or aborted.

## Runtime Flow

The main flow is:

1. `main.py` parses CLI arguments.
2. `orchestrator.py` receives the request.
3. `intent_parser.py` classifies the request.
4. `safety.py` evaluates risk and confirmation requirements.
5. `planner.py` creates an executable plan if the capability exists.
6. `executor.py` validates and executes plan steps.
7. `registry.py` resolves tool ids to actual tool implementations.
8. Tool output or errors are normalized into contract models.

## Core Modules

### `main.py`

Provides the command-line interface.

It delegates all real work to the shared global orchestrator:

```python
orchestrator.ORCHESTRATOR
```

If a request needs confirmation, it prints the confirmation prompt and exits
successfully without executing the destructive operation.

### `orchestrator.py`

Coordinates the complete request lifecycle:

- Parses intent.
- Applies safety evaluation.
- Creates a plan.
- Stores pending confirmation state in memory.
- Executes safe plans immediately.
- Resumes confirmation-gated plans when approved or denied.

Sessions expire after the configured TTL. The default session id used by the
CLI is:

```text
cli
```

Important limitation: confirmation state is stored in memory. Because every CLI
invocation starts a new Python process, approving a delete from a second CLI
command does not currently find the first command's pending confirmation.
Approval works when using the orchestrator inside the same Python process.

### `intent_parser.py`

Classifies raw user input with rule-based regex matching.

The recognized task types are:

- `chit_chat`
- `query`
- `action`
- `clarify`
- `unknown`

Examples:

- `hello` becomes `chit_chat`.
- `read "C:\path\file.txt"` becomes `query`.
- `delete "C:\path\file.txt"` becomes destructive `action`.
- `delete it` becomes `clarify` because the target is vague.
- Unrecognized text becomes `unknown`.

The parser also extracts simple entities:

- Quoted strings.
- Path-like strings.

### `safety.py`

Applies safety rules after intent parsing.

Current behavior:

- Chitchat and read-only queries are allowed.
- Unknown intent is denied.
- Clarification-needed intent is denied until clarified.
- Destructive actions require explicit confirmation.
- Destructive actions targeting protected system paths are denied.
- Broad destructive requests such as deleting everything are denied.

The safety layer never executes tools. It only returns a `SafetyDecision`.

### `planner.py`

Turns an intent and safety decision into a `Plan`.

Current planning rules:

- Chitchat creates a completed zero-step plan.
- Read/query requests with a path create a one-step `file_reader` plan.
- Delete requests with a path create a one-step `file_delete` plan requiring confirmation.
- Unsupported actions create an aborted zero-step plan.

The planner only uses tools that exist in the active registry. It does not
invent capabilities.

### `executor.py`

Runs plan steps in order.

It handles:

- Terminal plan statuses.
- Safety-denied plans.
- Confirmation-gated plans.
- Empty plans.
- Duplicate step ids.
- Unknown dependencies.
- Unknown tool ids.
- Malformed tool output.

All tool results are normalized into either:

- `ToolOutputEnvelope`
- `ToolErrorEnvelope`

### `registry.py`

Stores the active tool set.

The default registry currently registers:

- `file_reader`
- `file_delete`

The planner and executor resolve tools through this registry rather than
importing concrete tools directly.

### `tools/file_reader.py`

Reads UTF-8 text from an absolute file path.

It rejects:

- Empty paths.
- Malformed paths.
- Relative paths.
- Path traversal with `..`.
- Directories.
- Missing files.
- Files that cannot be read due to permissions.

On success, it returns a `ToolOutputEnvelope` containing:

- The resolved path.
- The file text.

Current CLI limitation: the CLI prints a generic success message for reads
instead of printing the file text, although the text exists in the internal
execution result.

### `tools/file_delete.py`

Permanently deletes a single regular file.

It rejects:

- Empty paths.
- Malformed paths.
- Relative paths.
- Path traversal with `..`.
- Missing files.
- Directories.
- Files that cannot be deleted due to permissions.

It is marked destructive in its tool manifest and requires confirmation before
execution.

## Shared Contract

Most shared models are re-exported by:

```text
icarus/models.py
```

The real definitions live in:

```text
../frozen_contract.py
```

The contract currently defines:

- Task types.
- Risk levels.
- Plan statuses.
- Confirmation decisions.
- Execution modes.
- Tool manifests.
- Plans and plan steps.
- Tool output and error envelopes.
- Execution results.
- Orchestrator results.
- Session state.

The contract uses Pydantic validators to enforce consistency.

## Logging

`logging_utils.py` emits structured JSON logs.

The event taxonomy includes:

- `parse_started`
- `parse_completed`
- `safety_blocked`
- `confirmation_requested`
- `step_started`
- `step_succeeded`
- `step_failed`
- `session_expired`
- `session_reset`
- `unsupported_capability`

Secrets are redacted when field names include terms such as `password`,
`token`, `secret`, `api_key`, or `credential`.

## How To Start It

Use the virtual environment from the project root, not the system Python.

From PowerShell:

```powershell
cd C:\Users\bosea\Desktop\Icarus\icarus_improved
.\.venv\Scripts\python.exe -m icarus.main "hello"
```

Expected output:

```text
Plan already completed.
```

The program also emits JSON logs to stderr.

## Example Read Command

When using a Windows path in PowerShell, quote the path inside the request and
escape the inner quotes:

```powershell
.\.venv\Scripts\python.exe -m icarus.main "read `"C:\Users\bosea\Desktop\Icarus\icarus_improved\README.md`""
```

Expected current output:

```text
Executed 1 step successfully.
```

The internal tool result contains the file text, but the CLI does not currently
print it.

## Example Delete Command

Requesting deletion returns a confirmation prompt:

```powershell
.\.venv\Scripts\python.exe -m icarus.main "delete `"C:\path\to\file.txt`""
```

Expected output:

```text
Approve deletion of C:\path\to\file.txt?
```

Current limitation: approving with a separate CLI invocation usually does not
work because pending confirmation state is in process memory.

This command:

```powershell
.\.venv\Scripts\python.exe -m icarus.main --approve
```

will normally return:

```text
No pending confirmation found for this session.
```

That is because the second command starts a fresh Python process with a fresh
global orchestrator.

## Unsupported Requests

Requests such as these are recognized but not executed:

```text
create "C:\path\file.txt"
write "C:\path\file.txt"
update "C:\path\file.txt"
move "C:\path\file.txt"
```

The planner logs an unsupported capability event and returns an aborted plan.

## Known Quirks

- Run the CLI from `C:\Users\bosea\Desktop\Icarus\icarus_improved`, not from
  inside the `icarus` package directory.
- Use `.\.venv\Scripts\python.exe`; the system Python may not have `pydantic`.
- Unquoted Windows paths can be parsed incorrectly. Prefer quoted paths.
- Read commands currently print a generic success message rather than file text.
- CLI confirmation approval is not persistent across processes.
- Some old pytest temp directories in and around the repo have permission issues.
  Broad test discovery may fail unless those directories are ignored or cleaned up.

## Test Status Observed

The codebase contains a substantial `tests/` directory covering:

- Models.
- Settings.
- Logging.
- Intent parsing.
- Safety rules.
- Tools.
- Registry.
- Planner.
- Executor.
- Orchestrator.
- CLI.
- Integration flow.

During manual checking, the virtual environment had `pydantic` installed and the
CLI could start successfully. Full test execution was blocked by permission
errors involving pytest temp directories on this machine.

