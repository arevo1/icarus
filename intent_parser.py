from __future__ import annotations

import re
from typing import Any

from icarus.logging_utils import get_logger, log_parse_completed, log_parse_started
from icarus.models import TaskIntent, TaskType

_logger = get_logger("icarus.intent_parser")

PARSER_VERSION = "rule_v1"

# ---------------------------------------------------------------------------
# Compiled patterns — order of application matters (see parse_intent)
# ---------------------------------------------------------------------------

_CHIT_CHAT_RE = re.compile(
    r'^\s*(hi+|hello+|hey+|howdy|sup|yo)\s*[!.]?\s*$'
    r'|^\s*(how are you|what\'s up|whats up)\b'
    r'|^\s*good\s+(morning|afternoon|evening|day)\b'
    r'|\b(thanks?|thank you|cheers|goodbye|bye|see\s+you)\s*[!.]?\s*$',
    re.IGNORECASE,
)

_DESTRUCTIVE_RE = re.compile(
    r'\b(delete|remove|drop|erase|destroy|wipe|truncate|overwrite|kill|purge|uninstall|rmdir)\b',
    re.IGNORECASE,
)

_QUERY_RE = re.compile(
    r'\b(read|list|show|get|find|search|display|describe|check|fetch|view|count|print)\b'
    r'|\b(what|which|how|where|who|when)\b',
    re.IGNORECASE,
)

_ACTION_RE = re.compile(
    r'\b(create|write|update|modify|rename|copy|move|add|set|send|run|execute'
    r'|start|stop|restart|install|configure|build|deploy|upload|download|save|open|append)\b',
    re.IGNORECASE,
)

# A concrete object is a path, filename-with-extension, or quoted string.
_CONCRETE_OBJECT_RE = re.compile(
    r'[/\\][a-zA-Z0-9_\-./\\]+'           # Unix/Windows paths
    r'|\b[a-zA-Z0-9_\-]+\.[a-zA-Z]{1,5}\b'  # filenames: report.txt
    r'|"[^"]+"'                             # "quoted string"
    r"|'[^']+'",                            # 'quoted string'
    re.IGNORECASE,
)

# Words that make an object vague when they are the only content words present.
_VAGUE_OBJECT_WORDS: frozenset[str] = frozenset({
    "it", "that", "this", "them", "those", "these",
    "thing", "things", "stuff", "something", "anything", "everything",
    "here", "there", "one", "ones",
})

_STOP_WORDS: frozenset[str] = frozenset({
    "please", "can", "could", "would", "should", "i", "me", "my",
    "will", "the", "a", "an", "is", "are", "was", "were", "be", "been",
    "to", "from", "for", "with", "in", "on", "at", "by", "of", "and",
    "or", "but", "not", "no", "yes", "do", "did", "have", "has", "had",
    "want", "need", "like", "just", "go", "make", "let", "get",
    "all", "some", "any", "every", "you", "help", "now", "then",
    "also", "how", "also",
})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _object_is_vague(text: str) -> bool:
    """Return True if the text contains no concrete object beyond vague pronouns."""
    if _CONCRETE_OBJECT_RE.search(text):
        return False
    stripped = _DESTRUCTIVE_RE.sub("", text.lower())
    words = set(re.findall(r'\b[a-z]+\b', stripped))
    content_words = words - _STOP_WORDS
    return len(content_words) == 0 or content_words.issubset(_VAGUE_OBJECT_WORDS)


def _first_match(text: str, pattern: re.Pattern[str]) -> str:
    m = pattern.search(text)
    return m.group(0).lower() if m else ""


def _extract_entities(text: str) -> dict[str, Any]:
    entities: dict[str, Any] = {}
    quoted = re.findall(r'"([^"]+)"|\'([^\']+)\'', text)
    quoted_values = [a or b for a, b in quoted if a or b]
    if quoted_values:
        entities["quoted"] = quoted_values
    paths = re.findall(r'[/\\][a-zA-Z0-9_\-./\\]+', text)
    if paths:
        entities["paths"] = paths
    return entities


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_intent(raw_input: str) -> TaskIntent:
    """Classify *raw_input* into a TaskIntent without performing safety or execution."""
    log_parse_started(_logger, raw_input)

    text = raw_input.strip()
    entities = _extract_entities(text)

    # 1. Chitchat — social phrases that need no further processing.
    if _CHIT_CHAT_RE.search(text):
        result = TaskIntent(
            raw_input=raw_input,
            user_intent="Social or conversational message; no task to execute.",
            task_type=TaskType.CHIT_CHAT,
            entities=entities,
            clarification_needed=False,
            reasoning_summary="Input matches a social greeting, farewell, or acknowledgement pattern.",
            parser_version=PARSER_VERSION,
        )
        log_parse_completed(_logger, task_type=TaskType.CHIT_CHAT.value, parser_version=PARSER_VERSION)
        return result

    # 2. Destructive verbs — checked before query/action to avoid misclassification.
    if _DESTRUCTIVE_RE.search(text):
        verb = _first_match(text, _DESTRUCTIVE_RE) or "destructive operation"
        if _object_is_vague(text):
            result = TaskIntent(
                raw_input=raw_input,
                user_intent=(
                    f"User wants to perform a destructive operation ({verb}), "
                    "but the target is unspecified or vague."
                ),
                task_type=TaskType.CLARIFY,
                entities=entities,
                clarification_needed=True,
                clarification_question=(
                    f"What exactly would you like to {verb}? Please specify the target."
                ),
                reasoning_summary=(
                    f"Destructive verb '{verb}' detected but no concrete target found "
                    "(only vague pronouns or no object)."
                ),
                parser_version=PARSER_VERSION,
            )
            log_parse_completed(_logger, task_type=TaskType.CLARIFY.value, parser_version=PARSER_VERSION)
            return result

        result = TaskIntent(
            raw_input=raw_input,
            user_intent=f"User wants to perform a destructive operation: {verb}.",
            task_type=TaskType.ACTION,
            entities=entities,
            clarification_needed=False,
            reasoning_summary=(
                f"Destructive verb '{verb}' detected with a concrete, identifiable target."
            ),
            parser_version=PARSER_VERSION,
        )
        log_parse_completed(_logger, task_type=TaskType.ACTION.value, parser_version=PARSER_VERSION)
        return result

    # 3. Query — read-only retrieval or inspection.
    if _QUERY_RE.search(text):
        verb = _first_match(text, _QUERY_RE) or "query"
        result = TaskIntent(
            raw_input=raw_input,
            user_intent=f"User wants to retrieve or inspect information ({verb}).",
            task_type=TaskType.QUERY,
            entities=entities,
            clarification_needed=False,
            reasoning_summary=(
                f"Query verb or interrogative '{verb}' matched; no destructive intent detected."
            ),
            parser_version=PARSER_VERSION,
        )
        log_parse_completed(_logger, task_type=TaskType.QUERY.value, parser_version=PARSER_VERSION)
        return result

    # 4. Non-destructive action.
    if _ACTION_RE.search(text):
        verb = _first_match(text, _ACTION_RE) or "action"
        result = TaskIntent(
            raw_input=raw_input,
            user_intent=f"User wants to perform a non-destructive operation: {verb}.",
            task_type=TaskType.ACTION,
            entities=entities,
            clarification_needed=False,
            reasoning_summary=f"Non-destructive action verb '{verb}' matched.",
            parser_version=PARSER_VERSION,
        )
        log_parse_completed(_logger, task_type=TaskType.ACTION.value, parser_version=PARSER_VERSION)
        return result

    # 5. Unknown — nothing recognised.
    result = TaskIntent(
        raw_input=raw_input,
        user_intent="Unable to determine intent from input.",
        task_type=TaskType.UNKNOWN,
        entities=entities,
        clarification_needed=False,
        reasoning_summary="No recognisable pattern (chit-chat, destructive, query, or action) matched.",
        parser_version=PARSER_VERSION,
    )
    log_parse_completed(_logger, task_type=TaskType.UNKNOWN.value, parser_version=PARSER_VERSION)
    return result
