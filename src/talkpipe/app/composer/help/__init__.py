"""The composer's built-in help: short pages on the composer and on talkpipe.

Each page is a Markdown file beside this module. A link to another page is
written ``[text](topic:name)``.
"""

from __future__ import annotations

from importlib.resources import files

#: The pages in reading order: (group, name, title).
TOPICS: tuple[tuple[str, str, str], ...] = (
    ("The composer", "start", "Start here"),
    ("The composer", "window", "The window"),
    ("The composer", "building", "Building a workflow"),
    ("The composer", "flow", "Forks, loops and variables"),
    ("The composer", "running", "Running and serving"),
    ("The composer", "asking", "What a run asks and shows"),
    ("The composer", "tabs", "Several workflows at once"),
    ("The composer", "models", "Models and settings"),
    ("The composer", "sharing", "Recipes, saving and export"),
    ("The composer", "keys", "Keyboard shortcuts"),
    ("TalkPipe", "talkpipe", "TalkPipe in brief"),
    ("TalkPipe", "chatterlang", "ChatterLang on one page"),
    ("TalkPipe", "data", "Items and fields"),
    ("TalkPipe", "components", "Components worth knowing"),
    ("TalkPipe", "python", "Using a workflow from Python"),
    ("TalkPipe", "extending", "Components of your own"),
    ("TalkPipe", "more", "Where to read more"),
)


def title(name: str) -> str:
    """The title of the page called ``name``; ``KeyError`` if there is none."""
    for _group, known, text in TOPICS:
        if known == name:
            return text
    raise KeyError(name)


def text(name: str) -> str:
    """The Markdown of the page called ``name``."""
    title(name)  # an unknown name is a KeyError, not a missing file
    return (files(__name__) / f"{name}.md").read_text(encoding="utf-8")
