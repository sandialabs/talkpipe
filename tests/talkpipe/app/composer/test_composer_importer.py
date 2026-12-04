"""ChatterLang text to a workflow."""

import pytest

from talkpipe.app.composer.importer import add_script, workflow_from_script
from talkpipe.app.composer.model import NODE_HEIGHT, NODE_WIDTH, Workflow, WorkflowError
from talkpipe.app.composer.script import Reference, workflow_script


def names(workflow):
    return [[n.name for n in chain] for chain in workflow.chains()]


def test_a_pipeline_becomes_a_chain():
    w = workflow_from_script(
        'INPUT FROM echo[data="a,b"] | firstN[n=1] | print  # a comment'
    )
    assert names(w) == [["echo", "firstN", "print"]]
    source, first, _ = w.chains()[0]
    assert source.kind == "source"
    assert source.params == {"data": "a,b"}
    assert first.params == {"n": 1}
    assert first.x > source.x
    assert first.y == source.y


def test_what_is_written_comes_back_out():
    text = (
        'INPUT FROM echo[data="say ""hi"""]\n'
        '| toDict[field_list="_:text"]\n'
        "| print;\n"
        "| firstN[n=2]\n"
        "| print"
    )
    assert workflow_script(workflow_from_script(text)).text == text


def test_several_pipelines_are_rows():
    w = workflow_from_script("INPUT FROM echo | print; | firstN | print")
    assert names(w) == [["echo", "print"], ["firstN", "print"]]
    first, second = w.chains()
    assert second[0].y > first[0].y
    assert second[0].kind == "segment"


def test_a_quoted_source_is_the_echo_source():
    w = workflow_from_script('INPUT FROM "ab" | print')
    assert w.chains()[0][0].name == "echo"
    assert w.chains()[0][0].params == {"data": "ab"}


def test_a_quoted_source_with_commas_still_emits_one_item():
    """INPUT FROM "a, b" emits the text whole; echo would split it at commas."""
    from talkpipe.chatterlang import compile as compile_

    w = workflow_from_script('INPUT FROM "Hello, World!" | print')
    assert w.chains()[0][0].params == {"data": "Hello, World!", "delimiter": ""}
    script = workflow_script(w).text
    assert list(compile_(script)()) == ["Hello, World!"]
    keyed = workflow_from_script("INPUT FROM $greeting | print")
    assert keyed.chains()[0][0].params == {
        "data": Reference("$greeting"),
        "delimiter": "",
    }


def test_references_constants_and_arrays_are_kept():
    w = workflow_from_script(
        "CONST N = 3; INPUT FROM echo[data=$some_key] "
        '| firstN[n=N] | llmPrompt[model=@which, tools=[1, "a"]]'
    )
    source, first, prompt = w.chains()[0]
    assert source.params["data"] == Reference("$some_key")
    assert isinstance(source.params["data"], Reference)
    assert first.params == {"n": 3}
    assert prompt.params["model"] == Reference("@which")
    assert 'tools=[1, "a"]' in workflow_script(w).text
    assert "data=$some_key" in workflow_script(w).text


def test_a_dollar_inside_a_string_is_text():
    w = workflow_from_script('INPUT FROM echo[data="cost $x"] | print')
    assert w.chains()[0][0].params == {"data": "cost $x"}
    assert not isinstance(w.chains()[0][0].params["data"], Reference)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("INPUT FROM echo -> both; both -> print", r"named fork \(-> both\)"),
        ("LOOP 2 TIMES { both -> print }", r"named fork \(-> both\)"),
        (
            "INPUT FROM echo\n| fork(print,\nINPUT FROM echo | print)",
            "fork branch with a source of its own",
        ),
        ("INPUT FROM echo | fork(| print, | print)", "does not parse"),
        ("INPUT FROM echo | firstN[n=MISSING]", "MISSING"),
        ("INPUT FROM echo | | print", "does not parse"),
        ("   ", "no script"),
    ],
)
def test_what_cannot_be_drawn_is_refused_and_nothing_changes(text, said):
    w = Workflow()
    w.add("print", "segment")
    with pytest.raises(WorkflowError, match=said):
        add_script(w, text)
    assert len(w.nodes) == 1


def test_adding_goes_below_what_is_there():
    w = workflow_from_script("INPUT FROM echo | print")
    added = add_script(w, "| firstN")
    assert names(w) == [["echo", "print"], ["firstN"]]
    assert added[0].y > max(n.y for n in w.chains()[0])


def test_a_parse_error_names_the_line_it_stopped_on():
    text = "INPUT FROM echo[data=$key]  # fine\n| firstN[n=1\n| print"
    with pytest.raises(WorkflowError, match=r'at line 2 \("\| firstN\[n=1"\)'):
        workflow_from_script(text)


def test_text_that_is_not_a_script_says_what_a_script_looks_like():
    pasted = "chatterlang_script --script 'INPUT FROM echo[data=\"a\"] | print'"
    with pytest.raises(WorkflowError) as refused:
        workflow_from_script(pasted)
    message = str(refused.value)
    assert "starts with INPUT FROM or with |" in message
    assert "at line 1" in message
    assert " at 0:" not in message  # the parser's zero-based position
    # a real script with a mistake gets no such hint
    with pytest.raises(WorkflowError) as refused:
        workflow_from_script("INPUT FROM echo | | print")
    assert "starts with" not in str(refused.value)


def test_a_byte_order_mark_is_not_part_of_the_script():
    workflow = workflow_from_script('﻿INPUT FROM echo[data="a"] | print')
    assert [n.name for n in workflow.chains()[0]] == ["echo", "print"]


def parsed(text):
    from talkpipe.chatterlang.parsers import script_parser

    return script_parser.parse(text).pipelines


@pytest.mark.parametrize(
    "text",
    [
        "INPUT FROM echo | @kept; INPUT FROM @kept | print",
        (
            'INPUT FROM echo[data="1"] | cast[cast_type="int"] | @x; '
            "LOOP 3 TIMES { INPUT FROM @x | scale[multiplier=2] | @x }; "
            "INPUT FROM @x | print"
        ),
        "INPUT FROM echo | fork(scale[multiplier=10], scale | firstN[n=1]) | print",
        "INPUT FROM echo | fork(print, print)",
        "| fork(@a, firstN | @b)",
        '| fork([mode="round_robin", max_queue_size=5] firstN, print) | print',
        "INPUT FROM echo | fork(fork(print, firstN) | toList, firstN) | print",
        # an inner fork that ends where the outer one rejoins
        "| fork(firstN | fork(print, toList), fork(scale, cast), @v) | print",
        "INPUT FROM echo | fork(print, firstN) | fork(toList, scale) | fork(a, b)",
        (
            "LOOP 2 TIMES { LOOP 4 TIMES { INPUT FROM echo | print }; "
            "INPUT FROM @a | fork(scale, cast) | @a }; LOOP 1 TIMES { }; | print"
        ),
        "LOOP 2 TIMES { | firstN }; LOOP 3 TIMES { INPUT FROM echo }",
    ],
)
def test_a_drawn_script_is_written_back_with_the_same_structure(text):
    workflow = workflow_from_script(text)
    assert parsed(workflow_script(workflow).text) == parsed(text)
    # and it is laid out so that nothing overlaps
    spots = [(n.x, n.y) for n in workflow.nodes.values()]
    assert len(set(spots)) == len(spots)


def test_a_fork_is_drawn_with_its_branches_stacked():
    w = workflow_from_script(
        "INPUT FROM echo | fork(scale | cast, firstN, toList) | print | @v"
    )
    echo, fork, scale, cast, first, to_list, out, kept = w.chains()[0]
    assert (fork.kind, kept.kind, kept.name) == ("fork", "variable", "v")
    assert w.outputs_of(fork.id) == [scale.id, first.id, to_list.id]
    assert sorted(w.inputs_of(out.id)) == sorted([cast.id, first.id, to_list.id])
    assert echo.x < fork.x < scale.x < cast.x < out.x < kept.x
    assert scale.x == first.x == to_list.x
    assert scale.y < first.y < to_list.y
    assert scale.y == fork.y == out.y


def test_a_one_branch_fork_keeps_what_follows_it_in_the_branch():
    # fork(a) | b cannot be told from fork(a | b) on the canvas; with one
    # branch the two do the same
    w = workflow_from_script("INPUT FROM echo | fork(firstN) | print")
    assert workflow_script(w).text == "INPUT FROM echo\n| fork(\n  firstN\n  | print\n)"


def test_a_loop_is_drawn_as_a_frame_around_its_pipelines():
    w = workflow_from_script(
        "CONST n = 2; INPUT FROM echo | @x; "
        "LOOP 5 TIMES { CONST m = 3; INPUT FROM @x | firstN[n=n] | scale[multiplier=m] "
        "| @x; INPUT FROM @x | print }; INPUT FROM @x | print"
    )
    (loop,) = w.loops.values()
    assert loop.times == 5
    inside = w.chains(loop.id)
    assert [[n.name for n in c] for c in inside] == [
        ["x", "firstN", "scale", "x"],
        ["x", "print"],
    ]
    assert inside[0][1].params == {"n": 2}
    assert inside[0][2].params == {"multiplier": 3}
    for chain in inside:
        for node in chain:
            assert loop.contains(node.x, node.y)
            assert loop.contains(node.x + NODE_WIDTH, node.y + NODE_HEIGHT)
    before, after = w.chains()[0], w.chains()[-1]
    assert before[0].y + NODE_HEIGHT < loop.y
    assert after[0].y > loop.y + loop.height
    assert after[0].kind == "variable"
    assert not w.inputs_of(after[0].id)


def test_adding_goes_below_frames_too():
    w = workflow_from_script("LOOP 2 TIMES { INPUT FROM echo | print }")
    (loop,) = w.loops.values()
    added = add_script(w, "LOOP 3 TIMES { | firstN }; | print")
    assert all(n.y > loop.y + loop.height for n in added)
    assert [x.times for x in w.loops.values()] == [2, 3]
    assert names(w) == [["echo", "print"], ["firstN"], ["print"]]
    assert len(w.outline()) == 3
