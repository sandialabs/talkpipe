"""What the steps are called and grouped by for someone who has not met them.

A name such as ``keepWhere`` is right in code and says little in a list. The
composer shows the title given here on the canvas and in the component list,
finds a step by the words people use for what it does, and keeps the short
name for scripts, tooltips and exports.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import PurePath
from typing import Any

from talkpipe.app.composer.components import Component

MINE = "My steps"
MODULES = "From your modules"
OTHER = "Everything else"
START = "Start with"

#: The groups in the order the list shows them, roughly the order a workflow
#: goes in, each with its steps' titles and the words that find them.
_GROUPS: dict[str, dict[str, tuple[str, str]]] = {
    START: {
        "readTable": ("Open a table", "csv excel xlsx spreadsheet tsv data file load"),
        "readDocuments": (
            "Open a folder of documents",
            "papers pdf word files folder reports articles load",
        ),
        "echo": ("Fixed values", "text paste example sample test"),
        "rss": ("Read a news feed", "news headlines blog feed"),
        "readEmail": ("Read email", "mail inbox messages"),
        "askText": ("Ask for text at each run", "type question enter input"),
        "askFile": ("Ask for a file at each run", "choose open file input"),
        "range": ("Count through numbers", "sequence numbers"),
        "prompt": ("Type lines while it runs", "chat type input"),
    },
    "Choose rows and columns": {
        "keepWhere": (
            "Keep rows where…",
            (
                "filter select only above below greater less than remove drop exclude "
                "where condition search"
            ),
        ),
        "toDict": ("Keep some columns", "select columns pick fields rename"),
        "firstN": ("Keep the first few", "top head limit"),
        "lambdaFilter": ("Keep where an expression holds", "filter condition"),
        "sortBy": ("Sort", "order rank largest smallest arrange top"),
        "distinctBloomFilter": ("Drop repeats", "duplicates unique distinct"),
        "fillNull": ("Fill empty cells", "blank missing null"),
    },
    "Calculate": {
        "summarizeBy": (
            "Average by group",
            (
                "average mean median group sum total count pivot statistics standard "
                "deviation min max percentile p95 aggregate summarize"
            ),
        ),
        "asNumbers": ("Read as numbers", "convert numeric number text cast units"),
        "lambda": (
            "Work out a value",
            "calculate compute formula expression multiply divide add convert",
        ),
        "describe": ("Describe the values", "statistics overview"),
        "compareAnswers": (
            "Compare with known answers",
            "accuracy check test evaluate correct score validate benchmark baseline",
        ),
    },
    "Ask a language model": {
        "classify": (
            "Sort into my groups",
            "classify label category triage tag assign route ai model",
        ),
        "findInText": (
            "Find facts in text",
            "extract facts values numbers papers literature pull out ai model",
        ),
        "llmPrompt": (
            "Ask a model",
            "summarize translate explain rewrite prompt chat gpt llm ai question",
        ),
        "llmScore": ("Have a model score it", "rate rank grade judge ai"),
        "llmBinaryAnswer": ("Have a model say yes or no", "decide check ai"),
        "llmExtractTerms": ("Have a model list terms", "keywords topics tags ai"),
        "llmEmbed": ("Turn text into a vector", "embedding meaning similar"),
        "llmVisionPrompt": ("Ask a model about a picture", "image photo ai"),
    },
    "Work on text": {
        "splitText": ("Split long text", "chunks pieces"),
        "fillTemplate": ("Fill in a sentence", "template format message"),
        "regexReplace": ("Find and replace", "substitute clean pattern"),
        "htmlToText": ("Take the text from a web page", "html strip"),
        "concat": ("Join columns into text", "combine merge"),
    },
    "Fetch files and pages": {
        "listFiles": ("List files", "folder directory find"),
        "readFile": ("Read each file", "open text pdf word"),
        "downloadURL": ("Fetch a web page", "download url website"),
    },
    "Show and save": {
        "print": ("Print", "show display output see"),
        "showTable": ("Show as a table", "display results view"),
        "writeCsv": ("Save as CSV", "write export excel spreadsheet file"),
        "writeString": ("Save as text", "write file store"),
        "sendEmail": ("Send by email", "mail notify"),
    },
    "Search documents": {
        "searchVectorDatabase": ("Search by meaning", "similar vector find"),
        "makeVectorDatabase": ("Index by meaning", "vector database"),
        "searchFTS": ("Search by word", "keyword find"),
        "indexFTS": ("Index by word", "keyword"),
        "ragToText": ("Answer from documents", "question rag sources"),
    },
}
_FLOW = "Branch, repeat, remember"
_KNOWN = {
    name: (group, title, words)
    for group, steps in _GROUPS.items()
    for name, (title, words) in steps.items()
}
#: Every group there may be, in the order they are listed.
GROUPS = (MINE, *_GROUPS, MODULES, OTHER, _FLOW)
_CAPITAL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def title_of(name: str, kind: str = "segment") -> str:
    """What a step is called on screen. A step without a title of its own
    keeps its name; one kept by the user is ``keep_strong`` → "Keep strong"."""
    if kind in ("source", "segment") and name in _KNOWN:
        return _KNOWN[name][1]
    if kind in ("source", "segment") and "_" in name:
        words = name.replace("_", " ").strip()
        return words[:1].upper() + words[1:]
    return name


#: What a card says about its settings, where that reads better than a list.
_SAID = {
    "keepWhere": "{column} {compare} {value}",
    "summarizeBy": "{value} by {by}",
    "sortBy": "by {column}",
    "asNumbers": "{columns}",
    "classify": "{field}: {labels}",
    "findInText": "{find}",
    "compareAnswers": "{given} against {answer}",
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
    if component.module:
        return MODULES
    return _KNOWN.get(component.name, (OTHER,))[0]


def order_of(component: Component) -> int:
    """Where a step comes in its group: the ones listed above as listed."""
    names = list(_KNOWN)
    return names.index(component.name) if component.name in _KNOWN else len(names)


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
    _, title, words = _KNOWN.get(component.name, ("", component.name, ""))
    named, found = _words(f"{title} {component.name}"), _words(words)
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


def search(components: Iterable[Component], asked: str) -> list[Component]:
    """The steps that answer a search, the best first."""
    ranked = [(matches(c, asked), c) for c in components]
    found = [(rank, c) for rank, c in ranked if rank]
    found.sort(key=lambda pair: (-pair[0], order_of(pair[1]), pair[1].name.lower()))
    return [c for _, c in found]
