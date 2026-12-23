"""Sources and segments that ask the user something or show them something.

They work wherever the pipeline runs: a typed answer and a line of text in a
terminal, a dialog and a gauge in the ChatterLang Composer. See
:mod:`talkpipe.pipe.interact`.
"""

import base64
import contextlib
import itertools
import os
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Annotated, Any

from talkpipe.chatterlang.registry import register_segment, register_source
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import segment, source
from talkpipe.pipe.interact import (
    InteractionCancelled,
    ask,
    declare_interaction,
    show,
)
from talkpipe.pipe.signature import PathStr, UrlStr, also_reads, declare_io, same
from talkpipe.util import data_manipulation

_KEY = "Configuration key that answers instead of the user when it is set"
_DEFAULT = "The answer when nobody is there to ask"


@register_source("askFile")
@declare_category(
    "input", title="Ask for a file at each run", words="choose open file input"
)
@declare_interaction("asks")
@source()
def askFile(
    label: Annotated[str, "What to ask"] = "Choose a file",
    patterns: Annotated[
        str | None, 'File name patterns to offer, such as "*.txt *.md"'
    ] = None,
    directory: Annotated[bool, "If True, ask for a folder instead of a file"] = False,
    key: Annotated[str | None, _KEY] = None,
    default: Annotated[PathStr | None, _DEFAULT] = None,
) -> Iterator[PathStr]:
    """Ask the user for a file (or a folder) and emit its path.

    A dialog in the ChatterLang Composer, a typed path in a terminal. Emits
    nothing when the user cancels.
    """
    with contextlib.suppress(InteractionCancelled):
        yield ask(
            "directory" if directory else "open_file",
            key=key,
            default=default,
            label=label,
            patterns=patterns,
        )


@register_source("askUrl")
@declare_category(
    "input", title="Ask for a web address at each run", words="url link website input"
)
@declare_interaction("asks")
@source()
def askUrl(
    label: Annotated[str, "What to ask"] = "Web address",
    key: Annotated[str | None, _KEY] = None,
    default: Annotated[UrlStr | None, _DEFAULT] = None,
) -> Iterator[UrlStr]:
    """Ask the user for a web address and emit it.

    Asks again until what is typed is an address. Emits nothing when the user
    cancels.
    """
    with contextlib.suppress(InteractionCancelled):
        yield ask("text", key=key, default=default, label=label, format="url")


@register_source("askText")
@declare_category(
    "input", title="Ask for text at each run", words="type question enter input"
)
@declare_interaction("asks")
@source()
def askText(
    label: Annotated[str, "What to ask"] = "Text",
    key: Annotated[str | None, _KEY] = None,
    default: Annotated[str | None, _DEFAULT] = None,
) -> Iterator[str]:
    """Ask the user for a line of text, once, and emit it.

    Emits nothing when the user cancels. For a conversation, where a line is
    asked for again and again, use ``prompt``.
    """
    with contextlib.suppress(InteractionCancelled):
        yield ask("text", key=key, default=default, label=label)


@register_source("askChoice")
@declare_category(
    "input", title="Ask for a choice at each run", words="pick select option menu input"
)
@declare_interaction("asks")
@source()
def askChoice(
    options: Annotated[str, "The choices, separated by commas"],
    label: Annotated[str, "What to ask"] = "Choose one",
    key: Annotated[str | None, _KEY] = None,
    default: Annotated[str | None, _DEFAULT] = None,
) -> Iterator[str]:
    """Ask the user to pick one of several choices and emit the one picked.

    Emits nothing when the user cancels.
    """
    with contextlib.suppress(InteractionCancelled):
        yield ask("choice", key=key, default=default, label=label, options=options)


@register_segment("showGauge")
@declare_category("output", title="Show on a gauge", words="dial number display")
@declare_interaction("shows")
@declare_io(also_reads(same(), "field"))
@segment()
def showGauge(
    items: Iterable[Any],
    field: Annotated[str, "Field holding the number; _ is the item itself"] = "_",
    low: Annotated[float, "The value at the empty end of the gauge"] = 0,
    high: Annotated[float, "The value at the full end of the gauge"] = 1,
    title: Annotated[str, "The gauge's title"] = "Gauge",
) -> Iterator[Any]:
    """Show a number from each item on a gauge and pass the item on.

    The gauge moves as items arrive: on the ChatterLang Composer's Dashboard,
    or on one line of a terminal.
    """
    for item in items:
        value = data_manipulation.extract_property(item, field, fail_on_missing=True)
        show(title, "gauge", value=value, low=low, high=high)
        yield item


@register_segment("showProgress")
@declare_category("output", title="Show progress", words="count bar display")
@declare_interaction("shows")
@declare_io(same())
@segment()
def showProgress(
    items: Iterable[Any],
    total: Annotated[int | None, "How many items are expected, if known"] = None,
    title: Annotated[str, "The display's title"] = "Progress",
) -> Iterator[Any]:
    """Show how many items have passed, of ``total`` when that is known, and
    pass each item on."""
    show(title, "progress", done=0, total=total)
    for done, item in enumerate(items, 1):
        show(title, "progress", done=done, total=total)
        yield item


@register_segment("showTable")
@declare_category("output", title="Show as a table", words="display results view")
@declare_interaction("shows")
@declare_io(also_reads(same(), "field_list"))
@segment()
def showTable(
    items: Iterable[Any],
    field_list: Annotated[
        str | None,
        "Comma-separated fields to show as columns; all of a dictionary's when not set",
    ] = None,
    title: Annotated[str, "The table's title"] = "Table",
) -> Iterator[Any]:
    """Show each item as a row of a table and pass the item on."""
    columns: list[str] | None = None
    for item in items:
        if field_list is not None:
            row = data_manipulation.toDict(item, field_list)
        elif isinstance(item, dict):
            row = item
        else:
            row = {"item": item}
        if columns is None:
            columns = [str(name) for name in row]
            show(title, "table", columns=columns, add=[])
        show(title, "table", add=[[row.get(name, "") for name in columns]])
        yield item


@register_segment("showImage")
@declare_category("output", title="Show a picture", words="image photo display")
@declare_interaction("shows")
@declare_io(also_reads(same(), "field"))
@segment()
def showImage(
    items: Iterable[Any],
    field: Annotated[str, "Field holding the image; _ is the item itself"] = "_",
    title: Annotated[str, "The display's title"] = "Image",
) -> Iterator[Any]:
    """Show the image of each item (a file path, bytes, or an image that
    loadImage read) and pass the item on. The latest image replaces the one
    before."""
    for item in items:
        image = data_manipulation.extract_property(item, field, fail_on_missing=True)
        data = getattr(image, "data", image)
        if isinstance(data, (bytes, bytearray)):
            show(title, "image", data=base64.b64encode(data).decode("ascii"))
        elif isinstance(data, (str, Path)):
            show(title, "image", path=os.path.abspath(os.path.expanduser(data)))
        else:
            raise TypeError(
                f"showImage needs a file path, bytes or an image that loadImage "
                f"read, not {type(image).__name__}"
            )
        yield item


@register_segment("saveAs")
@declare_category("output", title="Ask where to save", words="write file store")
@declare_interaction("asks")
@declare_io(same())
@segment()
def saveAs(
    items: Iterable[Any],
    label: Annotated[str, "What to ask"] = "Save as",
    patterns: Annotated[
        str | None, 'File name patterns to offer, such as "*.txt"'
    ] = None,
    key: Annotated[str | None, _KEY] = None,
    default: Annotated[PathStr | None, _DEFAULT] = None,
) -> Iterator[Any]:
    """Ask where to save, then write each item to that file as a line of text
    and pass it on.

    The question is put when the first item arrives, so a run that produces
    nothing asks nothing. When the user cancels, the run ends there. The file
    is written anew by each run: served, every submission is a run of its
    own, so the file holds the latest submission's items.
    """
    iterator = iter(items)
    for first in iterator:  # only to wait for the first item
        try:
            path = ask(
                "save_file", key=key, default=default, label=label, patterns=patterns
            )
        except InteractionCancelled:
            return
        with open(os.path.expanduser(path), "w", encoding="utf-8") as f:
            for item in itertools.chain([first], iterator):
                f.write(f"{item}\n")
                yield item
