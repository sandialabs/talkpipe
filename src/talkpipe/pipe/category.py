"""What a source or segment is for: the category it declares.

A component says in one word what kind of thing it does, next to its own
code, as it declares its types. Tools that list components group them by it:
the catalog (:mod:`talkpipe.catalog`), the generated reference and the
ChatterLang Composer. Like declared types, it is optional.

The declaration is one class attribute, ``__category__``: a category, or a
dictionary with ``category`` and, if wanted, ``title`` and ``words``.
:func:`declare_category` sets it. A plugin that must also run on a release
without this module sets the attribute itself; those releases ignore it.
"""

from __future__ import annotations

import difflib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, TypeVar

__all__ = [
    "CATEGORIES",
    "Category",
    "category_of",
    "declare_category",
    "declare_setup",
    "heading_of",
    "is_setup",
]

logger = logging.getLogger(__name__)

#: The categories talkpipe knows and the heading each is listed under, in the
#: order a pipeline is usually built. Scripts, plugins and saved data name
#: them, so one may be added but not renamed.
CATEGORIES: dict[str, str] = {
    "input": "Start with",
    "items": "Choose items and fields",
    "calculate": "Calculate",
    "model": "Ask a language model",
    "text": "Work on text",
    "convert": "Change the form of the data",
    "files": "Fetch files and pages",
    "output": "Show and save",
    "search": "Search documents",
    "flow": "Control the run",
}


@dataclass(frozen=True)
class Category:
    """What a component declares. Every part is empty when it says nothing."""

    #: One of ``CATEGORIES``, or a plugin's own.
    name: str = ""
    #: What the component is called in a list for people ("Keep items where…").
    title: str = ""
    #: Other words people use for what it does, to find it by.
    words: str = ""


_C = TypeVar("_C")


def declare_category(
    category: str, *, title: str = "", words: str = ""
) -> Callable[[_C], _C]:
    """Declare what a source or segment is for.

    Stack it above ``@segment`` / ``@source``, or put it on a class, as with
    ``declare_io``::

        @register_segment("shout")
        @declare_category("text", title="Make it loud", words="uppercase capitals")
        @segment()
        def shout(items): ...

    ``category`` is one of :data:`CATEGORIES`. Another one is accepted and
    gets a heading of its own, after those; one that looks like a misspelling
    is logged as a warning. ``title`` is what a list for people calls the
    component, and ``words`` are more words to find it by.

    A subclass is in the category of its base class until it declares its
    own. It does not inherit the title or the words, which say what the base
    class does.
    """
    _warn_of_misspelling(category)

    def apply(component: _C) -> _C:
        component.__category__ = {  # type: ignore[attr-defined]  # set on any class
            "category": category,
            "title": title,
            "words": words,
        }
        return component

    return apply


def category_of(component: Any) -> Category:
    """What ``component`` (a source or segment class) declares it is for."""
    name = _part(getattr(component, "__category__", None), "category")
    if name:
        _warn_of_misspelling(name)
    own = getattr(component, "__dict__", {}).get("__category__")
    return Category(name, _part(own, "title"), _part(own, "words"))


def declare_setup() -> Callable[[_C], _C]:
    """Declare that a segment does its work when the script is built and
    nothing with the items of a run: it defines something another step
    uses (a tool, a prompt, a setting) and passes its items on unchanged.

    Such a segment can stand as a statement of its own, ``| defineIt[...];``,
    ahead of the pipeline that uses what it defines. A tool that feeds a
    script its input (the composer's input box, ``--stdin``) then knows that
    this statement asks for none::

        @register_segment("defineIt")
        @declare_setup()
        @segment()
        def defineIt(items, name): ...
    """

    def apply(component: _C) -> _C:
        component.__setup__ = True  # type: ignore[attr-defined]  # set on any class
        return component

    return apply


def is_setup(component: Any) -> bool:
    """Whether ``component`` declares that it only sets something up."""
    return getattr(component, "__setup__", False) is True


def heading_of(category: str) -> str:
    """What to list a category under: a plugin's own is its name, capitalized."""
    return CATEGORIES.get(category) or category[:1].upper() + category[1:]


def _part(declared: Any, key: str) -> str:
    """One part of a ``__category__``; empty for anything but text."""
    if isinstance(declared, str):
        declared = {"category": declared}
    value = declared.get(key) if isinstance(declared, dict) else None
    return value.strip() if isinstance(value, str) else ""


@lru_cache(maxsize=256)  # once for each word
def _warn_of_misspelling(category: str) -> None:
    if category in CATEGORIES:
        return
    close = difflib.get_close_matches(category.lower(), CATEGORIES, n=1, cutoff=0.75)
    if close:
        logger.warning(
            f"The category '{category}' is not one of talkpipe's. "
            f"Did you mean '{close[0]}'?"
        )
