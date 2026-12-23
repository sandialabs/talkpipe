"""How the steps are called, grouped and found in the composer.

Each step declares what it is for, its title and the words that find it
(``talkpipe.pipe.category``). A name such as ``keepWhere`` is right in code
and says little in a list, so the composer shows the title on the canvas and
in the component list, and keeps the name for scripts, tooltips and exports.
What is here is the composer's own: the groups that are no category, which
steps come first, and what a card says about its settings.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from contextlib import suppress
from pathlib import PurePath
from typing import Any, cast

from talkpipe import catalog
from talkpipe.app.composer.components import Component
from talkpipe.pipe.category import CATEGORIES, heading_of

MINE = "My steps"
MODULES = "From your modules"
OTHER = "Everything else"
START = CATEGORIES["input"]
_FLOW = "Branch, repeat, remember"

#: The steps to list first in their group, in this order. The rest of a group
#: follows by name.
_FIRST = (
    *("readTable", "readDocuments", "echo", "rss", "readEmail", "askText"),
    *("askFile", "range", "prompt"),
    *("keepWhere", "toDict", "firstN", "lambdaFilter", "sortBy"),
    *("distinctBloomFilter", "fillNull"),
    *("summarizeBy", "asNumbers", "lambda", "describe", "compareAnswers"),
    *("classify", "findInText", "llmPrompt", "llmScore", "llmBinaryAnswer"),
    *("llmExtractTerms", "llmEmbed", "llmVisionPrompt"),
    *("splitText", "fillTemplate", "regexReplace", "htmlToText", "concat"),
    *("listFiles", "readFile", "downloadURL"),
    *("print", "showTable", "writeCsv", "writeString", "sendEmail"),
    *("searchVectorDatabase", "makeVectorDatabase", "searchFTS"),
    *("indexFTS", "ragToText"),
)
_CAPITAL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def title_of(name: str, kind: str = "segment") -> str:
    """What a step is called on screen. A step without a title of its own
    keeps its name; one kept by the user is ``keep_strong`` → "Keep strong"."""
    if kind not in ("source", "segment"):
        return name
    # not every caller knows which of the two it has
    for look in (kind, "source" if kind == "segment" else "segment"):
        with suppress(KeyError):
            if title := catalog.category_of(name, cast(catalog.Kind, look)).title:
                return title
    if "_" in name:
        words = name.replace("_", " ").strip()
        return words[:1].upper() + words[1:]
    return name


#: What a card says about its settings, where that reads better than a list.
_SAID = {
    "keepWhere": "{field} {compare} {value}",
    "summarizeBy": "{value} by {by}",
    "sortBy": "by {field}",
    "asNumbers": "{fields}",
    "classify": "{field}: {labels}",
    "findInText": "{find}",
    "compareAnswers": "{check} against {known}",
}


def settings_text(name: str, params: Mapping[str, Any]) -> str:
    """The settings of a step on its card, in a few words."""
    given = {k: v for k, v in params.items() if v is not None}
    said = _SAID.get(name)
    if said is not None:
        try:
            return said.format_map(given)
        except KeyError:
            pass  # one of them is not set yet: list the ones that are
    if name in ("readTable", "readDocuments") and given.get("path"):
        return PurePath(str(given["path"])).name
    return ", ".join(f"{k}={v}" for k, v in given.items())


def group_of(component: Component, mine: bool = False) -> str:
    if component.kind not in ("source", "segment"):
        return _FLOW
    if mine:
        return MINE
    if component.category:
        return heading_of(component.category)
    if component.module:
        return MODULES
    return START if component.kind == "source" else OTHER


def groups(components: Iterable[Component]) -> list[str]:
    """Every group there may be, in the order they are listed: a plugin's own
    categories come after talkpipe's."""
    known = list(CATEGORIES.values())
    own = {heading_of(c.category) for c in components if c.category} - {*known}
    return [MINE, *known, *sorted(own), MODULES, OTHER, _FLOW]


def order_of(component: Component) -> int:
    """Where a step comes in its group: the first ones as listed above."""
    name = component.name
    return _FIRST.index(name) if name in _FIRST else len(_FIRST)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _CAPITAL.sub(" ", text).lower())


def matches(component: Component, asked: str) -> int:
    """How well a step answers a search; 0 when it does not. Every word asked
    for must start a word of its title, name, search words or summary."""
    wanted = _words(asked)
    if not wanted:
        return 1
    if asked.strip().lower() in component.name.lower():
        return 4
    named = _words(f"{component.title} {component.name}")
    found = _words(component.words)
    told = _words(component.summary)

    def rank(word: str) -> int:
        for value, among in ((3, named), (2, found), (1, told)):
            if any(w.startswith(word) for w in among):
                return value
        # "averages", "plotting": the word without its ending
        stem = word[:-1] if word.endswith("s") else word
        return 1 if len(stem) > 3 and any(w == stem for w in named + found) else 0

    ranks = [rank(word) for word in wanted if word not in _SMALL]
    return min(ranks, default=0)


_SMALL = frozenset(
    [
        "a",
        "an",
        "and",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "my",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    ]
)


def closest(components: Iterable[Component], asked: str) -> list[Component]:
    """For when no step has every word asked for: those with the most of them."""
    words = [w for w in _words(asked) if w not in _SMALL]
    hits = [(sum(matches(c, w) > 1 for w in words), c) for c in components]
    most = max((n for n, _ in hits), default=0)
    return [c for n, c in hits if n and n == most]


def search(components: Iterable[Component], asked: str) -> list[Component]:
    """The steps that answer a search, the best first."""
    ranked = [(matches(c, asked), c) for c in components]
    found = [(rank, c) for rank, c in ranked if rank]
    found.sort(key=lambda pair: (-pair[0], order_of(pair[1]), pair[1].name.lower()))
    return [c for _, c in found]
