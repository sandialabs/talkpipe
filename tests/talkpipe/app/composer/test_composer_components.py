import os
from pathlib import Path

import pytest

from talkpipe.app.composer import components


def test_what_can_come_before_a_step_is_worked_out_once():
    first = components.fits_before("print", {})
    assert first is not None
    assert first[("source", "echo")].status != "no"
    assert components.fits_before("print") is first


def test_components_cover_sources_and_segments():
    found = {(c.kind, c.name): c for c in components.load_components()}
    assert ("source", "echo") in found
    prompt = found[("segment", "llmPrompt")]
    assert prompt.summary
    assert prompt.param("set_as") is not None
    assert prompt.param("process_metadata") is None
    assert ("segment", "fileToText") not in found  # deprecated alias
    assert components.find_component("echo", "source") is found[("source", "echo")]
    assert components.find_component("echo", "segment") is None


def test_a_script_that_does_not_parse_is_one_error():
    analysis = components.analyse("INPUT FROM [")
    assert [i.severity for i in analysis.issues] == ["error"]
    assert analysis.issues[0].line == 0  # about the script, not its first step
    assert components.analyse("  ") == components.Analysis()


def test_a_configuration_key_this_machine_lacks_is_not_a_problem():
    script = "INPUT FROM echo[data=$a_key_nobody_set]\n| print"
    assert components.analyse(script).issues == ()


def test_a_configuration_key_does_not_switch_the_guidance_off():
    script = 'INPUT FROM echo[data="a.pdf"]\n| readFile\n| llmPrompt[model=$a_key_nobody_set]'
    assert components.analyse(script).emits_at(3) == "str"
    assert components.fits_after(script)["print"].status == "yes"


def test_components_carry_their_types():
    read = components.find_component("readFile", "segment")
    assert read.declared
    assert read.emits.startswith("ExtractionResult")
    assert components.find_component("echo", "source").emits == "str"
    assert not components.find_component("lambda", "segment").declared


def test_types_that_wait_on_a_required_parameter_are_not_called_undeclared():
    """cast emits whatever cast_type says: not "does not declare its types"."""
    by_name = {(c.kind, c.name): c for c in components.load_components()}
    cast = by_name[("segment", "cast")]
    assert cast.declared
    assert cast.emits == "depends on cast_type"
    # lambda's types are unknown whatever its optional parameters say
    assert not by_name[("segment", "lambda")].declared


def test_fits_after_a_pipeline():
    fits = components.fits_after('INPUT FROM echo[data="a.pdf"]\n| readFile')
    assert fits["llmPrompt"].status == "yes"
    assert fits["llmPrompt"].params == {"field": "content"}
    assert fits["llmPrompt"].emits == "str"
    assert fits["scale"].status == "no"
    assert fits["lambda"].status == "unknown"
    after_text = components.fits_after('INPUT FROM echo[data="a"]')
    assert after_text["addToLanceDB"].status == "no"


def test_analysis_places_types_and_mismatches_on_lines():
    script = 'INPUT FROM echo[data="a"]\n| llmPrompt[set_as="x"]'
    analysis = components.analyse(script)
    assert analysis.emits_at(1) == "str"
    assert [(i.line, i.severity) for i in analysis.issues] == [(2, "mismatch")]
    assert "set_as" in analysis.issues[0].message


def test_flow_constructs_are_offered_beside_the_components():
    flow = {c.kind: c for c in components.flow_components()}
    assert [c.name for c in flow.values()] == ["Variable", "Fork", "Loop"]
    assert flow["variable"].param("name").required
    assert flow["loop"].param("times").required
    assert [p.name for p in flow["fork"].params] == [
        "mode",
        "max_queue_size",
        "num_threads",
    ]


def test_analysis_lists_what_every_stage_emits_in_order():
    script = (
        'INPUT FROM echo[data="1"]\n| cast[cast_type="int"]\n| fork(\n'
        "  scale,\n  toList\n)\n| @kept;\nINPUT FROM @kept\n| print"
    )
    analysis = components.analyse(script)
    # stages: echo, cast, scale, toList, fork, @kept, @kept, print
    assert analysis.sequence == (
        "str",
        "int",
        "int | float",
        "list[int]",
        "int | float | list[int]",
        "int | float | list[int]",
        "int | float | list[int]",
        "int | float | list[int]",
    )
    assert analysis.emits_at(3) == "int | float | list[int]"  # the fork's line
    assert (
        components.fits_after(script.rsplit("\n", 1)[0])["scale"].status == "possible"
    )


# -- extra module files ------------------------------------------------------

SEGMENT = '''
@register_segment("{name}")
@segment()
def {name}(items{extra}):
    """{doc}"""
    yield from items
'''


@pytest.fixture
def module(tmp_path):
    """Writes a module file of the segments named, as (name, doc, extra
    parameters) or just a name, each time a little later than the last."""
    path = tmp_path / "mine.py"
    later = [0]

    def write(*segments, ending=""):
        text = "from talkpipe import register_segment, segment\n"
        for one in segments:
            name, doc, extra = (one, "A segment.", "") if isinstance(one, str) else one
            text += SEGMENT.format(name=name, doc=doc, extra=extra)
        path.write_text(text + ending)
        later[0] += 10
        stamp = path.stat().st_mtime + later[0]
        os.utime(path, (stamp, stamp))
        return str(path)

    yield write
    components.sync_modules([])


def test_a_changed_module_file_is_loaded_again(module):
    path = module(("modA", "First.", ""))
    assert [m.path for m in components.sync_modules([path])] == [path]
    found = components.find_component("modA", "segment")
    assert (found.summary, found.module, found.out_of_sync) == ("First.", path, "")
    assert components.sync_modules([path]) == []  # unchanged: nothing to do
    module(("modA", "Second.", ", times: int = 2"))
    assert components.sync_modules([path])
    found = components.find_component("modA", "segment")
    assert found.summary == "Second."
    assert found.param("times") is not None


def test_what_a_module_no_longer_registers_goes(module):
    path = module("modKept", "modRenamed")
    components.sync_modules([path])
    assert components.find_component("modRenamed", "segment") is not None
    module("modKept", "modNewName")
    components.sync_modules([path])
    assert components.find_component("modRenamed", "segment") is None
    assert components.find_component("modNewName", "segment") is not None
    assert [name for _, name in components.modules()[0].provides] == [
        "modKept",
        "modNewName",
    ]


def test_a_module_no_longer_named_is_unloaded(module):
    path = module("modGone")
    components.sync_modules([path])
    gone = components.sync_modules([])
    assert [m.path for m in gone] == [path]
    assert components.modules() == []
    assert components.find_component("modGone", "segment") is None


def test_replacing_a_component_is_noted_and_undone_with_the_module(module):
    from talkpipe.chatterlang import registry

    original = registry.segment_registry.get("print")
    path = module(("print", "Mine.", ""))
    components.sync_modules([path])
    mine = components.find_component("print", "segment")
    assert mine.summary == "Mine."
    assert mine.replaces == "the built-in segment"
    assert components.module_for(path).replaces("segment", "print")
    assert components.module_problems() == []  # a note, not a failure
    # loading it again is not replacing its own component
    module(("print", "Mine again.", ""))
    components.sync_modules([path])
    assert components.find_component("print", "segment").replaces == (
        "the built-in segment"
    )
    components.sync_modules([])
    assert registry.segment_registry.get("print") is original
    assert components.find_component("print", "segment").replaces == ""


def test_one_module_replacing_anothers_component_names_the_file(module, tmp_path):
    first = module("modShared")
    second = tmp_path / "second.py"
    second.write_text(Path(first).read_text())
    components.sync_modules([first, str(second)])
    assert components.find_component("modShared", "segment").replaces == (
        "the segment from mine.py"
    )
    # without the first, the second replaces nothing
    components.sync_modules([str(second)])
    found = components.find_component("modShared", "segment")
    assert (found.module, found.replaces) == (str(second), "")


def test_a_module_that_stops_loading_keeps_its_last_good_version(module):
    from talkpipe.chatterlang import registry

    path = module(("modGood", "Good.", ""))
    components.sync_modules([path])
    good = registry.segment_registry.get("modGood")
    # registers two components, then fails
    module(
        ("modGood", "Changed.", ""), "modHalf", ending="\nraise RuntimeError('no')\n"
    )
    components.sync_modules([path])
    loaded = components.module_for(path)
    assert loaded.status == "out of sync"
    assert "no" in loaded.error
    assert components.module_problems() == [f"{path}: {loaded.error}"]
    found = components.find_component("modGood", "segment")
    assert found.summary == "Good."
    assert found.out_of_sync == loaded.error
    assert registry.segment_registry.get("modGood") is good
    assert components.find_component("modHalf", "segment") is None
    # fixed: in sync again
    module(("modGood", "Fixed.", ""))
    components.sync_modules([path])
    assert components.module_for(path).status == "loaded"
    found = components.find_component("modGood", "segment")
    assert (found.summary, found.out_of_sync) == ("Fixed.", "")


def test_a_module_that_never_loaded_is_not_loaded(module, tmp_path):
    path = module("modNever", ending="\nraise RuntimeError('no')\n")
    missing = str(tmp_path / "missing.py")
    assert components.load_modules([path, missing]) == [
        f"{path}: RuntimeError: no",
        f"{missing}: the file does not exist",
    ]
    assert [m.status for m in components.modules()] == ["not loaded", "not loaded"]
    assert components.find_component("modNever", "segment") is None


def test_a_module_file_that_disappears_is_out_of_sync(module):
    path = module("modVanishing")
    components.sync_modules([path])
    os.remove(path)
    components.sync_modules([path])
    assert components.module_for(path).status == "out of sync"
    assert components.find_component("modVanishing", "segment") is not None
