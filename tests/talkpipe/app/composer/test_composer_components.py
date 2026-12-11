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
