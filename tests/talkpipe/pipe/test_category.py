"""What components declare they are for (talkpipe.pipe.category)."""

from collections import Counter

import pytest

from talkpipe import catalog
from talkpipe.chatterlang import registry
from talkpipe.pipe import category
from talkpipe.pipe.category import (
    CATEGORIES,
    Category,
    category_of,
    declare_category,
    heading_of,
)
from talkpipe.pipe.core import AbstractSegment, segment
from talkpipe.pipe.signature import as_type, declare_io


def _builtins():
    for kind, reg in (
        ("source", registry.input_registry),
        ("segment", registry.segment_registry),
    ):
        for name, cls in sorted(reg.all.items()):
            module = getattr(cls, "_original_func", cls).__module__
            if module.startswith("talkpipe.") and (
                name not in registry.DEPRECATED_ALIASES
            ):
                yield kind, name, category_of(cls)


@pytest.mark.parametrize(("kind", "name", "about"), list(_builtins()))
def test_every_builtin_declares_its_category(kind, name, about):
    assert about.name in CATEGORIES, (
        f"The {kind} {name} declares no category of talkpipe's. Add "
        "@declare_category(...) under its @register_... line."
    )
    assert about.title, f"The {kind} {name} has no title."


def test_no_two_builtins_of_a_kind_share_a_title():
    titles = Counter((kind, about.title) for kind, _, about in _builtins())
    assert [title for title, count in titles.items() if count > 1] == []


def test_a_component_declares_with_a_decorator_or_an_attribute():
    @declare_category("text", title="Make it loud", words="capitals")
    @segment()
    def shout(items):
        yield from items

    @segment()
    def whisper(items):
        yield from items

    assert category_of(whisper) == Category()
    whisper.__category__ = "text"
    assert category_of(whisper) == Category("text")
    whisper.__category__ = {"category": "text", "title": "Make it quiet"}
    assert category_of(whisper) == Category("text", "Make it quiet")
    whisper.__category__ = 7  # nothing to read is no reason to fail
    assert category_of(whisper) == Category()
    assert category_of(shout) == Category("text", "Make it loud", "capitals")


def test_a_subclass_is_in_the_category_but_has_its_own_title():
    @declare_category("model", title="Ask a model", words="ai")
    class Ask(AbstractSegment):
        def transform(self, items):
            yield from items

    class AskNicely(Ask):
        pass

    assert category_of(AskNicely) == Category("model")


def test_a_category_of_a_plugins_own_is_kept_and_a_misspelling_named(caplog):
    category._warn_of_misspelling.cache_clear()
    declare_category("control instruments")
    assert not caplog.records
    assert heading_of("control instruments") == "Control instruments"
    declare_category("modle")
    declare_category("modle")
    assert [r.getMessage() for r in caplog.records] == [
        "The category 'modle' is not one of talkpipe's. Did you mean 'model'?"
    ]


def test_the_catalog_reports_it():
    found = catalog.signature_of("keepWhere")
    assert (found.category, found.title) == ("items", "Keep items where…")
    assert "filter" in found.words
    assert found.to_dict()["category"] == "items"
    assert catalog.category_of("classify").name == "model"
    with pytest.raises(KeyError):
        catalog.category_of("noSuchStep")
    assert {s.name for s in catalog.segments() if s.category == "calculate"} >= {
        "summarizeBy",
        "scale",
    }


def test_declarations_below_the_decorator_count_too():
    @segment()
    @declare_category("text", title="Below")
    @declare_io(emits=int)
    def below(items):
        yield from items

    assert category_of(below).title == "Below"
    assert str(below().describe_io().emits) == str(as_type(int))
