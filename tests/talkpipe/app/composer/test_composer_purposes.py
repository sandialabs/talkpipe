"""How the composer groups and names steps by what they declare."""

from talkpipe.app.composer import purposes
from talkpipe.app.composer.components import Component, load_components


def test_the_steps_listed_first_exist_and_have_a_category():
    found = {c.name: c for c in load_components()}
    for name in purposes._FIRST:
        assert found[name].category


def test_a_step_is_grouped_by_what_it_declares():
    def group(kind="segment", mine=False, **about):
        return purposes.group_of(Component("x", kind, **about), mine)

    assert group(category="items") == "Choose items and fields"
    assert group(category="items", module="m.py") == "Choose items and fields"
    assert group(category="items", module="m.py", mine=True) == purposes.MINE
    assert group(module="m.py") == purposes.MODULES
    assert group() == purposes.OTHER
    assert group(kind="source") == purposes.START
    assert group(kind="fork") == purposes._FLOW


def test_a_plugins_own_category_gets_a_heading_after_talkpipes():
    plugin = Component("x", "segment", category="lab instruments")
    listed = purposes.groups([plugin])
    assert purposes.group_of(plugin) == "Lab instruments"
    assert listed.index("Control the run") + 1 == listed.index("Lab instruments")
    assert listed.index("Lab instruments") < listed.index(purposes.MODULES)


def test_titles_and_search_words_are_the_ones_declared():
    assert purposes.title_of("keepWhere") == "Keep items where…"
    assert purposes.title_of("readTable") == "Open a table"  # whichever kind it is
    assert purposes.title_of("keep_strong") == "Keep strong"
    assert purposes.title_of("noSuchStep") == "noSuchStep"
    assert purposes.search(load_components(), "average")[0].name == "summarizeBy"
