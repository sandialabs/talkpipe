"""LLM-driven next-segment suggestions for the workbench.

Model/source resolution follows the workbench-specific hierarchy, falling
back to the same defaults ``llmPrompt`` uses:

1. workspace ``settings.json`` (set from the workbench settings UI)
2. ``TALKPIPE_workbench_suggest_source`` / ``_model`` (CLI flags / env)
3. ``TALKPIPE_default_model_name`` / ``_source`` (standard TalkPipe config)

The adapter is used statelessly via ``complete_text_without_context``; the
model is asked for a small JSON array, and any suggested segment name that
is not actually registered gets dropped (hallucination filter).
"""

import json
import logging
import re
import threading
import time
from typing import Any

from talkpipe import catalog
from talkpipe.chatterlang import registry
from talkpipe.chatterlang.compiler import CompileError
from talkpipe.llm.config import getPromptAdapter

# Explicit re-export: suggest_api reads (and tests monkeypatch) this through
# the suggest module.
from talkpipe.llm.config import getPromptSources as getPromptSources
from talkpipe.pipe.signature import Type, Unknown, describe
from talkpipe.util.config import get_config
from talkpipe.util.constants import (
    TALKPIPE_MODEL_NAME,
    TALKPIPE_SOURCE,
    WORKBENCH_LLM_SUGGESTIONS,
    WORKBENCH_SUGGEST_MODEL,
    WORKBENCH_SUGGEST_SOURCE,
)

logger = logging.getLogger(__name__)

SYNTAX_CRIB = """\
ChatterLang syntax crib:
- A pipeline is stages joined by `|`; pipelines are separated by `;`.
- Pipelines start with `INPUT FROM <source>[params]` (or `NEW <source>`), or with `|` to read user input.
- Segments transform items: `segmentName[param="value", other=3]`.
- `@name` stores/reads a variable; `CONST name = value` defines a constant; `LOOP n TIMES { ... }` repeats.
"""


def _truthy(value: object, default: bool = True) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() not in ("false", "0", "no", "off", "")


def resolve_llm_status(
    settings: dict[str, Any] | None = None,
) -> tuple[tuple[str, str] | None, str | None]:
    """Resolve the suggestion LLM.

    Returns ``((source, model), None)`` on success, or ``(None, reason)``
    with a human-readable reason when no usable LLM is configured.
    """
    settings = settings or {}
    cfg = get_config()
    if not _truthy(cfg.get(WORKBENCH_LLM_SUGGESTIONS), default=True):
        return None, "LLM suggestions disabled (--no-llm-suggestions)"
    source = (
        settings.get("suggest_source")
        or cfg.get(WORKBENCH_SUGGEST_SOURCE)
        or cfg.get(TALKPIPE_SOURCE)
    )
    model = (
        settings.get("suggest_model")
        or cfg.get(WORKBENCH_SUGGEST_MODEL)
        or cfg.get(TALKPIPE_MODEL_NAME)
    )
    if not source or not model:
        # Named providers are examples, not an exhaustive list — plugins can
        # register additional sources. The eliza toy adapter is left out.
        known = ", ".join(s for s in getPromptSources() if s != "eliza")
        return None, (
            "no LLM endpoint configured — suggestions need a provider "
            f"(such as {known}, ...) and a model name; set them in Settings "
            "(⚙), with --suggest-source/--suggest-model, or via the default "
            "model config"
        )
    if source not in getPromptSources():
        logger.warning(f"Unknown suggestion LLM source: {source}")
        known = ", ".join(getPromptSources())
        return None, f"unknown LLM source '{source}' (known sources: {known})"
    return (source, model), None


def resolve_llm(settings: dict[str, Any] | None = None) -> tuple[str, str] | None:
    """Resolve (source, model) for suggestions, or None if unavailable."""
    resolved, _ = resolve_llm_status(settings)
    return resolved


def unreachable_reason(source: str, model: str) -> str:
    """An actionable message for a configured-but-unreachable model."""
    # A missing or broken provider dependency surfaces as an ImportError from
    # the adapter's is_available(). That is a different problem than
    # connectivity, so give the install hint instead of the misleading "not
    # reachable" text, which would send the user chasing
    # TALKPIPE_OLLAMA_SERVER_URL / `ollama pull`. The hint is rebuilt from the
    # configured source name rather than echoing the exception, whose text can
    # carry module paths (information exposure); the verbatim error is in the
    # server log via check_availability.
    with _availability_lock:
        cause = _availability_cause.get((source, model))
    if isinstance(cause, ImportError):
        return (
            f"the '{source}' provider's package is not installed in the "
            f'workbench environment — try: pip install "talkpipe[{source}]" '
            "(the exact import error is in the workbench server log)"
        )
    if source == "ollama":
        from talkpipe.util.constants import OLLAMA_SERVER_URL

        url = get_config().get(OLLAMA_SERVER_URL) or "http://localhost:11434"
        return (
            f"model '{model}' not reachable at {url} — if your Ollama server "
            "runs on another host, set TALKPIPE_OLLAMA_SERVER_URL and restart "
            "the workbench"
        )
    return f"model '{model}' not reachable via {source} (check credentials and connectivity)"


_availability_cache: dict[tuple[str, str], tuple[bool, float]] = {}
# Records the exception (if any) from the most recent failed availability check,
# so unreachable_reason can distinguish a missing dependency from a connectivity
# problem. Kept in step with _availability_cache.
_availability_cause: dict[tuple[str, str], Exception | None] = {}
# Guards both dicts so they are updated together (the FastAPI threadpool can
# run several suggestion requests at once).
_availability_lock = threading.Lock()
AVAILABILITY_TTL_SECONDS = 60


def check_availability(source: str, model: str) -> bool:
    """Whether the adapter reports itself available (cached ~60s)."""
    key = (source, model)
    now = time.monotonic()
    with _availability_lock:
        cached = _availability_cache.get(key)
    if cached and now - cached[1] < AVAILABILITY_TTL_SECONDS:
        return cached[0]
    cause: Exception | None = None
    try:
        adapter = getPromptAdapter(source)(model=model)
        available = bool(adapter.is_available())
    except Exception as e:
        logger.info(f"Suggestion LLM unavailable ({source}/{model}): {e}")
        available = False
        cause = e
    with _availability_lock:
        _availability_cache[key] = (available, now)
        _availability_cause[key] = cause
    return available


def invalidate_availability_cache() -> None:
    with _availability_lock:
        _availability_cache.clear()
        _availability_cause.clear()


def _registered_names() -> set[str]:
    return set(registry.input_registry.available_names) | set(
        registry.segment_registry.available_names
    )


# ---------------------------------------------------------------------------
# Cursor-position grammar
#
# The same classification the editor uses for autocomplete, applied server
# side so the LLM can be told what is grammatically valid at the cursor and
# its answers can be filtered/inserted accordingly.

_KEYWORDS = {"INPUT", "FROM", "NEW", "CONST", "SET", "LOOP", "TIMES"}


def _strip_comments(text: str) -> str:
    return "\n".join(
        line[: line.index("#")] if "#" in line else line for line in text.split("\n")
    )


def _trailing_name(text: str) -> str | None:
    """The identifier (``[A-Za-z_]\\w*``) ending ``text``, ignoring trailing
    whitespace — a linear scan rather than an unanchored ``...\\s*$`` regex,
    which backtracks polynomially on adversarial input.
    """
    text = text.rstrip()
    start = len(text)
    while start > 0 and (text[start - 1] == "_" or text[start - 1].isalnum()):
        start -= 1
    run = text[start:]
    for i, ch in enumerate(run):
        if ch == "_" or ch.isalpha():
            return run[i:]
    return None


def _drop_partial_word(text: str) -> str:
    """Remove a trailing run of ``@``/word characters (a word mid-typing)."""
    end = len(text)
    while end > 0 and (text[end - 1] in "@_" or text[end - 1].isalnum()):
        end -= 1
    return text[:end]


def _previous_component(stmt: str) -> str | None:
    no_brackets = re.sub(r"\[[^\]]*\]?", "", stmt)
    stages = no_brackets.split("|")
    for stage in reversed(stages):
        name = _trailing_name(stage)
        if name and name not in _KEYWORDS:
            return name
    return None


def classify_cursor(script: str, cursor_offset: int) -> dict[str, Any]:
    """Grammatical position of the cursor within its statement.

    Returns ``{"context", "enclosing", "prev"}`` where context is one of:

    - ``"brackets"``: inside a component's ``[...]`` (enclosing = its name)
    - ``"source_position"``: right after ``INPUT FROM`` / ``NEW``
    - ``"pipe_stage"``: right after a ``|`` (prev = preceding component)
    - ``"after_stage"``: after a complete stage, no trailing pipe yet
    - ``"statement_start"``: an empty statement (start of script or after ;)
    """
    cursor_offset = max(0, min(cursor_offset, len(script)))
    stmt = _strip_comments(script[:cursor_offset]).split(";")[-1]
    # Drop any partial word the user is mid-typing at the cursor.
    stmt = _drop_partial_word(stmt)

    depth = 0
    bracket_idx = -1
    for i, ch in enumerate(stmt):
        if ch == "[":
            depth += 1
            if depth == 1:
                bracket_idx = i
        elif ch == "]":
            if depth > 0:
                depth -= 1
            if depth == 0:
                bracket_idx = -1
    if depth > 0:
        return {
            "context": "brackets",
            "enclosing": _trailing_name(stmt[:bracket_idx]),
            "prev": None,
        }

    if re.search(r"(?:INPUT\s+FROM|NEW(?:\s+FROM)?)\s*$", stmt, re.IGNORECASE):
        return {"context": "source_position", "enclosing": None, "prev": None}

    if re.search(r"\|\s*$", stmt):
        return {
            "context": "pipe_stage",
            "enclosing": None,
            "prev": _previous_component(stmt),
        }

    if stmt.strip():
        return {
            "context": "after_stage",
            "enclosing": None,
            "prev": _previous_component(stmt),
        }

    return {"context": "statement_start", "enclosing": None, "prev": None}


_CONTEXT_INSTRUCTIONS = {
    "brackets": (
        "The cursor is inside the parameter brackets of '{enclosing}'. "
        'Every suggestion must have "segment" set to "{enclosing}" and '
        "params_hint set to parameter assignments for it, using only its "
        "documented parameter names."
    ),
    "source_position": (
        "The cursor is right after INPUT FROM, so only SOURCES are "
        "valid here — never suggest a segment."
    ),
    "pipe_stage": (
        "The cursor is at the start of a new pipe stage, so only "
        "SEGMENTS are valid here — never suggest a source."
    ),
    "after_stage": (
        "The cursor is after a complete stage; the next thing will be "
        "piped, so only SEGMENTS are valid — never suggest a source."
    ),
    "statement_start": (
        "The cursor is at the start of a new pipeline. It must begin "
        "either with `INPUT FROM <source>` or with `| <segment>` "
        "(to read interactive user input)."
    ),
}


def fitting_segments(
    script: str, cursor_offset: int, context_info: dict[str, Any]
) -> tuple[Type, list[catalog.Candidate]] | None:
    """The type of the items reaching the cursor and the segments whose
    declared types accept them.

    ``None`` when that cannot be narrowed down: the cursor is not at a pipe
    stage, the script before it does not parse, or nothing is known about
    the items there. Segments that declare nothing are always included.
    """
    if context_info["context"] not in ("pipe_stage", "after_stage"):
        return None
    before = _drop_partial_word(script[: max(0, min(cursor_offset, len(script)))])
    try:
        incoming = catalog.emitted_type(before.rstrip().removesuffix("|"))
    except CompileError:
        # the script so far does not parse, or names an unknown component
        return None
    if isinstance(incoming, Unknown):
        return None
    return incoming, catalog.can_follow(incoming)


def _fit_note(incoming: Type, fitting: list[catalog.Candidate], limit: int = 60) -> str:
    """Prompt text: what reaches the cursor and which segments accept it."""
    typed = [c for c in fitting if c.fit != "unknown"]
    # those that had to be pointed at a field say the most; keep them first
    typed = sorted(typed, key=lambda c: not c.params)[:limit]
    return (
        f"The items reaching the cursor are: {describe(incoming)}. Segments "
        "whose input type accepts them, written with the parameters that "
        "make them fit (suggest only segments that can take these items):\n"
        + ", ".join(c.chatterlang() for c in typed)
    )


def _fitting_names(
    fitting: tuple[Type, list[catalog.Candidate]] | None,
) -> set[str] | None:
    if fitting is None:
        return None
    return {name for c in fitting[1] for name in (c.name, *c.aliases)}


def _valid_types_for(context: str) -> set[str]:
    if context == "source_position":
        return {"source"}
    if context in ("pipe_stage", "after_stage"):
        return {"segment"}
    return {"source", "segment"}


def _component_type_of(name: str) -> str | None:
    if name in registry.segment_registry.available_names:
        return "segment"
    if name in registry.input_registry.available_names:
        return "source"
    return None


def insert_text_for(
    context_info: dict[str, Any], name: str, params_hint: str, comp_type: str | None
) -> str:
    """The exact text to insert at the cursor for a suggestion."""
    params = f"[{params_hint}]" if params_hint else ""
    context = context_info["context"]
    if context == "brackets":
        return params_hint or ""
    if context == "source_position":
        return f"{name}{params}"
    if context == "after_stage":
        return f" | {name}{params}"
    if context == "statement_start" and comp_type == "source":
        return f"INPUT FROM {name}{params}"
    if context == "statement_start":
        return f"| {name}{params}"
    return f"{name}{params}"  # pipe_stage


def _component_lines(reference: dict[str, Any]) -> str:
    lines = []
    for comp in reference["components"]:
        if comp.get("error"):
            continue
        summary = comp.get("summary") or ""
        kind = ", ".join(filter(None, (comp["type"], comp.get("category"))))
        lines.append(f"- {comp['name']} ({kind}): {summary}"[:160])
    return "\n".join(lines)


_builtin_records_cache: list[dict[str, Any]] | None = None


def builtin_pipeline_records() -> list[dict[str, Any]]:
    """The built-in examples and seed scripts as pipeline records.

    Used as few-shot material when the user's workspace is empty or has
    nothing similar to the current script (the cold-start case).
    """
    global _builtin_records_cache
    if _builtin_records_cache is not None:
        return _builtin_records_cache
    from talkpipe.app.chatterlang_workbench import EXAMPLE_SCRIPTS
    from talkpipe.app.workbench.corpus import SEED_SCRIPTS_DIR

    records = [
        {
            "name": example["name"],
            "description": example.get("description", ""),
            "script": example["code"],
        }
        for examples in EXAMPLE_SCRIPTS.values()
        for example in examples
    ]
    if SEED_SCRIPTS_DIR.is_dir():
        records.extend(
            {
                "name": path.stem.replace("__", ": ").replace("_", " "),
                "description": "built-in tutorial script",
                "script": path.read_text(encoding="utf-8"),
            }
            for path in sorted(SEED_SCRIPTS_DIR.glob("*.script"))
        )
    _builtin_records_cache = records
    return records


def _rank_by_similarity(
    current: set[str], records: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    from talkpipe.app.workbench.corpus import mine_script

    scored = []
    for record in records:
        other = {
            name for chain in mine_script(record.get("script", "")) for name in chain
        }
        if not other:
            continue
        score = (len(current & other) / len(current | other)) if current else 0
        scored.append((score, record))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if current:
        scored = [pair for pair in scored if pair[0] > 0] or scored
    return [record for _, record in scored[:limit]]


def _similar_pipelines(
    script: str, saved: list[dict[str, Any]], limit: int = 3
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(user_matches, builtin_fill): few-shot pipelines for the prompt.

    The user's own saved pipelines rank first (Jaccard similarity of
    component-name sets); when they yield fewer than ``limit``, the built-in
    examples/seeds fill the remaining slots so the model always sees complete,
    well-formed ChatterLang even on a fresh workspace.
    """
    from talkpipe.app.workbench.corpus import mine_script

    current = {name for chain in mine_script(script) for name in chain}
    user_matches = _rank_by_similarity(current, saved, limit)
    builtin_fill = []
    if len(user_matches) < limit:
        builtin_fill = _rank_by_similarity(
            current, builtin_pipeline_records(), limit - len(user_matches)
        )
    return user_matches, builtin_fill


def _signature_line(comp: dict[str, Any]) -> str:
    """A compact full signature for one component."""
    params = "; ".join(
        f"{p['name']}: {p.get('type') or 'any'}"
        + (f" = {p['default']}" if p.get("default") is not None else "")
        + (f" — {p['description']}" if p.get("description") else "")
        for p in comp.get("params", [])
    )
    line = f"{comp['name']} ({comp['type']}): {comp.get('summary') or ''}"
    if params:
        line += f"\n    params: {params}"
    return line


def _candidate_signatures(
    reference: dict[str, Any],
    context_info: dict[str, Any],
    stats: dict[str, Any] | None,
    limit: int = 8,
    fitting: set[str] | None = None,
) -> list[str]:
    """Full signatures for the components most plausible at the cursor.

    The one-liner list gives the model breadth; these give it the parameter
    names/types/defaults it needs to write a correct params_hint for the
    components it is actually likely to pick.
    """
    by_name = {comp["name"]: comp for comp in reference["components"]}
    context = context_info["context"]

    if context == "brackets":
        comp = by_name.get(context_info.get("enclosing") or "")
        return [_signature_line(comp)] if comp else []

    valid_types = _valid_types_for(context)
    ranked: list[str] = []
    if context in ("pipe_stage", "after_stage") and stats:
        prev = context_info.get("prev")
        followers = (stats.get("bigrams") or {}).get(prev, {})
        ranked = [name for name, _ in sorted(followers.items(), key=lambda kv: -kv[1])]
    if len(ranked) < limit and stats:
        ranked += [
            name
            for name, _ in sorted(
                (stats.get("starts") or {}).items(), key=lambda kv: -kv[1]
            )
            if name not in ranked
        ]

    lines = []
    for name in ranked:
        comp = by_name.get(name)
        if not comp or comp.get("error"):
            continue
        comp_type = "source" if comp["type"] == "source" else "segment"
        if comp_type not in valid_types:
            continue
        if fitting is not None and name not in fitting:
            continue
        lines.append(_signature_line(comp))
        if len(lines) >= limit:
            break
    return lines


def build_prompt(
    script: str,
    cursor_offset: int,
    reference: dict[str, Any],
    saved: list[dict[str, Any]],
    max_suggestions: int,
    stats: dict[str, Any] | None = None,
    context_info: dict[str, Any] | None = None,
) -> str:
    cursor_offset = max(0, min(cursor_offset, len(script)))
    marked = script[:cursor_offset] + "<CURSOR>" + script[cursor_offset:]
    context_info = context_info or classify_cursor(script, cursor_offset)

    parts = [
        (
            "You suggest the next component in a ChatterLang pipeline. "
            "The user is editing the script below; <CURSOR> marks their cursor."
        ),
        SYNTAX_CRIB,
        "Available components:",
        _component_lines(reference),
    ]

    fitting = fitting_segments(script, cursor_offset, context_info)
    signatures = _candidate_signatures(
        reference, context_info, stats, fitting=_fitting_names(fitting)
    )
    if fitting is not None:
        parts.append(_fit_note(*fitting))
    if signatures:
        parts.append(
            "Most likely candidates at this position, with their full "
            "parameter signatures (prefer these, and use only their "
            "documented parameter names):\n" + "\n".join(signatures)
        )

    user_matches, builtin_fill = _similar_pipelines(script, saved)
    if user_matches:
        parts.append("Pipelines this user previously saved (for style and habits):")
        parts.extend(
            f"### {record.get('name', '')}: {record.get('description', '')}\n"
            f"{record.get('script', '')}"
            for record in user_matches
        )
    if builtin_fill:
        parts.append("Built-in example pipelines (for reference):")
        parts.extend(
            f"### {record.get('name', '')}: {record.get('description', '')}\n"
            f"{record.get('script', '')}"
            for record in builtin_fill
        )

    parts.append("Current script:\n" + marked)
    parts.append(
        "Cursor context: "
        + _CONTEXT_INSTRUCTIONS[context_info["context"]].format(
            enclosing=context_info.get("enclosing") or "the component"
        )
    )
    parts.append(
        f"Respond with ONLY a JSON array of at most {max_suggestions} objects, "
        'each {"segment": "<component name from the list above>", '
        '"params_hint": "<example params or empty string>", '
        '"rationale": "<one short sentence>"}. '
        "In params_hint, string values must be double-quoted "
        '(e.g. field="text") and only documented parameter names may be used. '
        "No other text."
    )
    return "\n\n".join(parts)


def parse_suggestions(
    raw: str,
    max_suggestions: int,
    context_info: dict[str, Any] | None = None,
    fitting: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract and validate the JSON array from the model output.

    Suggestions are dropped when the name isn't registered (hallucination)
    or isn't grammatically valid at the cursor (e.g. a source mid-pipeline).
    Each surviving suggestion is annotated with its component ``type`` and
    the exact ``insert`` text for the cursor position.
    """
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        raise ValueError("no JSON array in model output")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, list):
        raise ValueError("model output is not a JSON array")

    context_info = context_info or {
        "context": "statement_start",
        "enclosing": None,
        "prev": None,
    }
    valid_types = _valid_types_for(context_info["context"])
    enclosing = context_info.get("enclosing")

    suggestions = []
    for entry in parsed[: max_suggestions * 3]:
        if not isinstance(entry, dict):
            continue
        segment = str(entry.get("segment", "")).strip()
        comp_type = _component_type_of(segment)
        if comp_type is None:
            logger.info(f"Dropping hallucinated suggestion: {segment!r}")
            continue
        if context_info["context"] == "brackets":
            if segment != enclosing:
                logger.info(f"Dropping out-of-brackets suggestion: {segment!r}")
                continue
        elif comp_type not in valid_types:
            logger.info(
                f"Dropping {comp_type} {segment!r}: invalid in "
                f"{context_info['context']} context"
            )
            continue
        elif fitting is not None and segment not in fitting:
            logger.info(f"Dropping {segment!r}: its input type does not fit here")
            continue
        params_hint = str(entry.get("params_hint", "") or "")
        suggestions.append(
            {
                "segment": segment,
                "type": comp_type,
                "params_hint": params_hint,
                "rationale": str(entry.get("rationale", "") or ""),
                "insert": insert_text_for(
                    context_info, segment, params_hint, comp_type
                ),
            }
        )
        if len(suggestions) >= max_suggestions:
            break
    return suggestions


def suggest(
    script: str,
    cursor_offset: int,
    reference: dict[str, Any],
    saved: list[dict[str, Any]],
    settings: dict[str, Any] | None = None,
    max_suggestions: int = 4,
    stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce the /api/suggest response payload."""
    resolved, reason = resolve_llm_status(settings)
    if not resolved:
        return {
            "available": False,
            "source": None,
            "model": None,
            "suggestions": [],
            "error": reason,
        }
    source, model = resolved
    if not check_availability(source, model):
        return {
            "available": False,
            "source": source,
            "model": model,
            "suggestions": [],
            "error": unreachable_reason(source, model),
        }

    context_info = classify_cursor(script, cursor_offset)
    prompt = build_prompt(
        script,
        cursor_offset,
        reference,
        saved,
        max_suggestions,
        stats=stats,
        context_info=context_info,
    )
    try:
        adapter = getPromptAdapter(source)(model=model)
        # Generous cap: on "thinking" models (e.g. gemma4) the budget covers
        # reasoning tokens too — 600 leaves no room for the actual answer.
        raw = adapter.complete_text_without_context(
            prompt, temperature=0.2, max_tokens=2500
        )
    except Exception as e:
        # The exception text is logged, not returned: adapter/network errors
        # can carry URLs and library internals (information exposure).
        logger.exception(f"Suggestion LLM call failed ({source}/{model})")
        return {
            "available": True,
            "source": source,
            "model": model,
            "suggestions": [],
            "error": (
                f"the request to {source} model '{model}' failed "
                f"({type(e).__name__}) — check that the provider is running "
                "and the model name is correct; the full error is in the "
                "workbench server log"
            ),
        }
    try:
        suggestions = parse_suggestions(
            raw,
            max_suggestions,
            context_info,
            _fitting_names(fitting_segments(script, cursor_offset, context_info)),
        )
    except (ValueError, json.JSONDecodeError) as e:
        logger.info(f"Unparseable suggestion output: {e}")
        return {
            "available": True,
            "source": source,
            "model": model,
            "suggestions": [],
            "error": "unparseable model output",
        }
    return {
        "available": True,
        "source": source,
        "model": model,
        "suggestions": suggestions,
        "error": None,
    }
