import json

import pytest

from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.model import NODE_HEIGHT, NODE_WIDTH, Workflow, WorkflowError
from talkpipe.app.composer.script import (
    Reference,
    format_value,
    node_text,
    parse_value,
    script_into,
    script_up_to,
    value_text,
    workflow_script,
)


def build():
    w = Workflow()
    src = w.add("echo", "source", 0, 0, {"data": "a,b"})
    up = w.add("toDict", "segment", 200, 0, {"field_list": "_:text"})
    out = w.add("print", "segment", 400, 0)
    w.connect(src.id, up.id)
    w.connect(up.id, out.id)
    return w, src, up, out


def test_chain_becomes_one_pipeline_with_a_node_per_line():
    w, src, up, out = build()
    script = workflow_script(w)
    assert script.text == (
        'INPUT FROM echo[data="a,b"]\n| toDict[field_list="_:text"]\n| print'
    )
    assert script.node_at_line == {1: src.id, 2: up.id, 3: out.id}
    assert script_up_to(w, up.id).endswith('| toDict[field_list="_:text"]')


def test_separate_chains_are_ordered_top_to_bottom():
    w, *_ = build()
    w.add("firstN", "segment", 0, 300, {"n": 2})
    lone = w.add("rss", "source", 0, 150)
    script = workflow_script(w)
    assert script.text.split(";\n")[1:] == ["INPUT FROM rss", "| firstN[n=2]"]
    assert script.line_of_node[lone.id] == 4


def test_links_keep_the_workflow_a_set_of_chains():
    w, src, up, out = build()
    assert "source" in w.can_connect(up.id, src.id)
    assert "loop" in w.can_connect(out.id, up.id)
    assert "itself" in w.can_connect(up.id, up.id)
    with pytest.raises(WorkflowError):
        w.connect(out.id, src.id)
    other = w.add("firstN", "segment")
    w.connect(src.id, other.id)  # replaces src -> toDict
    assert w.downstream_of(src.id) == other.id
    assert w.upstream_of(up.id) is None
    assert w.tail_of(up.id) == out.id
    assert w.path_to(out.id) == [up.id, out.id]


def test_removing_a_node_drops_its_links():
    w, _src, up, _out = build()
    w.remove(up.id)
    assert w.links == []
    assert len(w.chains()) == 2


def test_round_trips_through_json():
    w, _, up, _ = build()
    up.params["limit"] = Reference("$limit")
    again = Workflow.from_dict(json.loads(json.dumps(w.to_dict())))
    assert workflow_script(again).text == workflow_script(w).text
    assert isinstance(again.nodes[up.id].params["limit"], Reference)
    with pytest.raises(WorkflowError):
        Workflow.from_dict({"something": "else"})
    with pytest.raises(WorkflowError):
        Workflow.from_dict({"format": 99, "nodes": []})


@pytest.mark.parametrize(
    ("text", "annotation", "expected"),
    [
        ("", "str", None),
        ("  ", "int", None),
        ("3", "int", 3),
        ("3", "int | float", 3),
        ("3", "float", 3.0),
        ("2.5", "int | float", 2.5),
        ("3", "str | None", "3"),
        ("3", "", 3),
        ("true", "bool", True),
        ("False", "bool | None", False),
        ("hello", "str", "hello"),
        ("true", "str", "true"),
        ("@docs", "str", Reference("@docs")),
        ("$model", "str | None", Reference("$model")),
        ('""', "str", ""),
    ],
)
def test_parse_value(text, annotation, expected):
    value = parse_value(text, annotation)
    assert value == expected
    assert type(value) is type(expected)


def test_the_empty_string_survives_the_form():
    # shown as "" so that storing the form again keeps it, not "not set"
    assert value_text("") == '""'
    assert parse_value(value_text(""), "str") == ""
    assert value_text(None) == ""


def test_values_are_written_as_chatterlang_literals():
    assert format_value('say "hi"') == '"say ""hi"""'
    assert format_value(True) == "True"
    assert format_value(1.5) == "1.5"
    assert format_value(Reference("@x")) == "@x"
    w = Workflow()
    node = w.add("llmPrompt", "segment", params={"field": "q", "set_as": None, "n": 2})
    assert node_text(node) == 'llmPrompt[field="q", n=2]'


@pytest.mark.parametrize(
    "data",
    [
        {"format": 1, "nodes": [{"id": "n1"}], "links": []},  # a step with no name
        {"format": 1, "nodes": ["n1"], "links": []},
        {"format": 1, "nodes": [], "links": [["n1"]]},
        {"format": "new", "nodes": []},
    ],
)
def test_a_damaged_file_is_refused_with_a_message(data):
    with pytest.raises(WorkflowError, match="not a talkpipe-composer workflow"):
        Workflow.from_dict(data)


def test_settings_are_saved_with_the_workflow():
    w = Workflow()
    w.add("print", "segment")
    assert "settings" not in w.to_dict()
    w.settings["modules"] = ["~/mine.py"]
    w.settings["serve"] = {"title": "T", "fields": [{"name": "q"}]}
    again = Workflow.from_dict(w.to_dict())
    assert again.modules == ["~/mine.py"]
    assert again.serve_settings == {"title": "T", "fields": [{"name": "q"}]}
    again.settings["serve"]["fields"].append({"name": "x"})
    assert len(w.serve_settings["fields"]) == 1  # a copy, not shared


# -- forks ---------------------------------------------------------------


def forked():
    """echo -> fork -> (scale | firstN -> cast) -> toList -> print"""
    w = Workflow()
    src = w.add("echo", "source", 0, 0, {"data": "1,2"})
    fork = w.add("fork", "fork", 200, 0)
    top = w.add("scale", "segment", 400, 0, {"multiplier": 2})
    low = w.add("firstN", "segment", 400, 100)
    low2 = w.add("cast", "segment", 600, 100)
    join = w.add("toList", "segment", 800, 0)
    out = w.add("print", "segment", 1000, 0)
    for up, down in (
        (src, fork),
        (fork, top),
        (fork, low),
        (low, low2),
        (top, join),
        (low2, join),
        (join, out),
    ):
        w.connect(up.id, down.id)
    return w, {n.name: n for n in (src, fork, top, low, low2, join, out)}


FORKED = """INPUT FROM echo[data="1,2"]
| fork(
  scale[multiplier=2],
  firstN
  | cast
)
| toList
| print"""


def test_a_fork_is_written_inline_with_a_step_per_line():
    w, n = forked()
    script = workflow_script(w)
    assert script.text == FORKED
    assert script.line_of_node[n["fork"].id] == 2
    assert script.node_at_line[5] == n["cast"].id
    assert 6 not in script.node_at_line  # the closing parenthesis
    assert script.line_of_node[n["toList"].id] == 7
    # talkpipe lists a fork's stage after its branches
    order = [w.nodes[i].name for i in script.order]
    assert order == ["echo", "scale", "firstN", "cast", "fork", "toList", "print"]
    assert [x.name for x in w.chains()[0]] == [
        "echo",
        "fork",
        "scale",
        "firstN",
        "cast",
        "toList",
        "print",
    ]


def test_branches_are_written_from_the_top_down():
    w, n = forked()
    n["scale"].y, n["firstN"].y = 300, 0
    assert workflow_script(w).text.splitlines()[2:5] == [
        "  firstN",
        "  | cast,",
        "  scale[multiplier=2]",
    ]


def test_what_feeds_a_step_in_and_after_a_fork():
    w, n = forked()
    assert w.feeder_of(n["scale"].id) == n["echo"].id  # what the fork receives
    assert w.feeder_of(n["cast"].id) == n["firstN"].id
    assert w.feeder_of(n["toList"].id) == n["fork"].id  # what the fork emits
    assert w.feeder_of(n["echo"].id) is None
    assert w.joins() == {n["fork"].id: n["toList"].id}
    start = 'INPUT FROM echo[data="1,2"]'
    # a branch receives what the fork receives, so the fork is not in the way
    assert script_up_to(w, n["fork"].id) == start
    assert script_into(w, n["scale"].id) == start
    assert script_up_to(w, n["cast"].id) == start + "\n| firstN\n| cast"
    # after the branches rejoin, the whole fork is what came before
    assert script_into(w, n["toList"].id) == FORKED.rsplit("\n", 2)[0]
    assert script_up_to(w, n["toList"].id) == FORKED.rsplit("\n", 1)[0]
    assert script_into(w, n["echo"].id) == ""


def test_links_into_a_step_rejoin_branches_or_replace():
    w, n = forked()
    # an outsider cannot be linked into the step where branches rejoin
    other = w.add("echo", "source", 0, 500)
    stray = w.add("firstN", "segment", 200, 500)
    w.connect(other.id, stray.id)
    assert "branches rejoin" in w.can_connect(stray.id, n["toList"].id)
    # nor the fork itself: a branch needs a step
    assert "at least one step" in w.can_connect(n["fork"].id, n["toList"].id)
    assert "loop of links" in w.can_connect(n["print"].id, n["fork"].id)
    assert "already linked" in w.can_connect(n["fork"].id, n["scale"].id)
    # a third branch rejoins at the same step
    third = w.add("firstN", "segment", 400, 200)
    w.connect(n["fork"].id, third.id)
    assert w.loose_ends() == [(third.id, n["toList"].id)]
    w.connect(third.id, n["toList"].id)
    assert len(w.inputs_of(n["toList"].id)) == 3
    assert w.loose_ends() == []
    # outside a fork a second input still replaces the first
    w.connect(stray.id, n["print"].id)
    assert w.inputs_of(n["print"].id) == [stray.id]
    # and only a fork has more than one link out
    w.connect(other.id, n["print"].id)
    assert w.outputs_of(other.id) == [n["print"].id]


def test_the_branches_of_a_fork_rejoin_at_one_step_only():
    w, n = forked()
    a = w.add("firstN", "segment", 400, 300)
    b = w.add("firstN", "segment", 400, 400)
    elsewhere = w.add("print", "segment", 800, 300)
    for up, down in ((n["fork"], a), (n["fork"], b), (a, elsewhere)):
        w.connect(up.id, down.id)
    assert "rejoin at one step only" in w.can_connect(b.id, elsewhere.id)
    assert "toList" in w.can_connect(b.id, elsewhere.id)


def test_a_fork_inside_a_branch_can_end_where_the_outer_fork_rejoins():
    w, n = forked()
    inner = w.add("fork", "fork", 600, 300)
    one = w.add("firstN", "segment", 800, 300, {"n": 1})
    two = w.add("firstN", "segment", 800, 400, {"n": 2})
    for up, down in (
        (n["scale"], inner),  # replaces scale -> toList
        (inner, one),
        (inner, two),
        (one, n["toList"]),
        (two, n["toList"]),
    ):
        w.connect(up.id, down.id)
    assert w.joins() == {n["fork"].id: n["toList"].id}
    assert (
        workflow_script(w).text
        == """INPUT FROM echo[data="1,2"]
| fork(
  scale[multiplier=2]
  | fork(
    firstN[n=1],
    firstN[n=2]
  ),
  firstN
  | cast
)
| toList
| print"""
    )
    assert w.feeder_of(n["toList"].id) == n["fork"].id
    assert w.loose_ends() == []


def test_taking_a_fork_or_a_branch_away_leaves_something_writable():
    w, n = forked()
    w.disconnect(n["fork"].id, n["firstN"].id)
    # the detached branch no longer rejoins: it is a pipeline of its own
    assert w.inputs_of(n["toList"].id) == [n["scale"].id]
    assert [[x.name for x in c] for c in w.chains()] == [
        ["echo", "fork", "scale", "toList", "print"],
        ["firstN", "cast"],
    ]
    w, n = forked()
    w.remove(n["fork"].id)
    assert w.inputs_of(n["toList"].id) == [n["scale"].id]  # the topmost stays
    assert len(w.chains()) == 3
    w, n = forked()
    w.connect(n["echo"].id, n["firstN"].id)  # echo's one output moves
    assert w.outputs_of(n["echo"].id) == [n["firstN"].id]
    assert sorted(len(c) for c in w.chains()) == [3, 4]


def test_a_fork_without_branches_is_left_out_of_the_script():
    w = Workflow()
    src = w.add("echo", "source")
    fork = w.add("fork", "fork")
    w.connect(src.id, fork.id)
    script = workflow_script(w)
    assert script.text == "INPUT FROM echo"
    assert fork.id not in script.line_of_node
    lone = Workflow()
    lone.add("fork", "fork")
    assert workflow_script(lone).text == ""
    fork.params["mode"] = "round_robin"
    out = w.add("print", "segment")
    w.connect(fork.id, out.id)
    assert workflow_script(w).text == (
        'INPUT FROM echo\n| fork([mode="round_robin"]\n  print\n)'
    )


# -- variables and loops -------------------------------------------------


def looped():
    """@x set, doubled three times in a loop, then printed."""
    w = Workflow()
    src = w.add("echo", "source", 40, 40, {"data": "1"})
    keep = w.add("x", "variable", 320, 40)
    loop = w.add_loop(20, 160, times=3)
    loop.width, loop.height = 900, 200
    read = w.add("x", "variable", 60, 220)
    double = w.add("scale", "segment", 340, 220, {"multiplier": 2})
    back = w.add("x", "variable", 620, 220)
    last = w.add("x", "variable", 40, 420)
    out = w.add("print", "segment", 320, 420)
    for up, down in ((src, keep), (read, double), (double, back), (last, out)):
        w.connect(up.id, down.id)
    return w, loop, {"read": read, "double": double, "last": last, "out": out}


LOOPED = """INPUT FROM echo[data="1"]
| @x;
LOOP 3 TIMES {
  INPUT FROM @x
  | scale[multiplier=2]
  | @x
};
INPUT FROM @x
| print"""


def test_variables_and_a_loop_are_written():
    w, loop, n = looped()
    script = workflow_script(w)
    assert script.text == LOOPED
    assert script.line_of_node[loop.id] == 3
    assert 3 not in script.node_at_line  # the loop's own lines
    assert 7 not in script.node_at_line
    assert script.node_at_line[5] == n["double"].id
    assert script.line_of_node[n["out"].id] == 9
    assert len(script.order) == len(w.nodes)
    assert [[x.name for x in c] for c in w.chains()] == [
        ["echo", "x"],
        ["x", "scale", "x"],
        ["x", "print"],
    ]
    assert [x.id for x in w.outline()] == ["n1", loop.id, n["last"].id]
    assert [x.id for x in w.outline(loop.id)] == [n["read"].id]


def test_what_a_variable_holds_comes_from_the_pipelines_before():
    w, _loop, n = looped()
    # inside the loop: everything above, and the loop itself, since what a
    # pass stores is what the next pass reads
    assert script_up_to(w, n["double"].id) == (
        LOOPED.rsplit(";", 1)[0] + ";\nINPUT FROM @x\n| scale[multiplier=2]"
    )
    assert script_up_to(w, n["out"].id) == LOOPED
    assert script_into(w, n["out"].id) == LOOPED.rsplit("\n", 1)[0]


def test_a_pipeline_is_in_the_loop_its_first_step_lies_in():
    w, loop, n = looped()
    n["double"].y = 900  # only the first step counts
    assert len(w.outline(loop.id)) == 1
    n["read"].y = loop.y + loop.height - NODE_HEIGHT / 2 + 5  # its centre is out
    assert w.outline(loop.id) == []
    assert workflow_script(w).text.splitlines()[2:4] == ["LOOP 3 TIMES {", "};"]
    loop.params["times"] = "often"
    assert loop.times is None
    assert "LOOP 1 TIMES {" in workflow_script(w).text
    w.remove(loop.id)  # the frame goes, its pipelines stay
    assert len(w.nodes) == 7
    assert not w.loops


def test_loops_nest():
    w, loop, n = looped()
    inner = w.add_loop(loop.x + 10, loop.y + 40, times=2)
    inner.width, inner.height = 600, 140
    assert w.container_of(inner) == loop.id
    assert w.container_of(n["read"]) == inner.id
    assert [x.id for x in w.outline(loop.id)] == [inner.id]
    assert workflow_script(w).text.splitlines()[2:9] == [
        "LOOP 3 TIMES {",
        "  LOOP 2 TIMES {",
        "    INPUT FROM @x",
        "    | scale[multiplier=2]",
        "    | @x",
        "  }",
        "};",
    ]
    held = {x.id for x in w.contents(loop.id)}
    assert held == {inner.id, n["read"].id, n["double"].id, "n5"}


def test_tidy_stacks_branches_and_frames_loops():
    w, n = forked()
    before = workflow_script(w).text
    w.tidy()
    assert workflow_script(w).text == before
    assert n["scale"].y == n["fork"].y
    assert n["firstN"].y > n["scale"].y
    assert n["scale"].x == n["firstN"].x > n["fork"].x
    assert n["toList"].x > n["cast"].x
    assert n["toList"].y == n["fork"].y
    w, loop, n = looped()
    for node in w.nodes.values():
        node.x += 31
    before = workflow_script(w).text
    bottom = w.tidy()
    assert workflow_script(w).text == before
    assert loop.contains(n["double"].x, n["double"].y + NODE_HEIGHT)
    assert n["last"].y > loop.y + loop.height
    assert bottom > n["last"].y


def test_forks_variables_and_loops_are_saved():
    w, n = forked()
    assert w.to_dict()["format"] == 2
    again = Workflow.from_dict(json.loads(json.dumps(w.to_dict())))
    assert workflow_script(again).text == FORKED
    assert again.nodes[n["fork"].id].kind == "fork"
    w, loop, _ = looped()
    data = json.loads(json.dumps(w.to_dict()))
    assert data["format"] == 2
    assert data["loops"][0]["times"] == 3
    again = Workflow.from_dict(data)
    assert workflow_script(again).text == LOOPED
    assert (again.loops[loop.id].width, again.loops[loop.id].height) == (900, 200)


def test_a_straight_workflow_is_still_saved_in_the_first_format():
    w, *_ = build()
    data = w.to_dict()
    assert data["format"] == 1
    assert "loops" not in data
    # a file written before forks, variables and loops existed
    old = {
        "format": 1,
        "nodes": [
            {
                "id": "n1",
                "name": "echo",
                "kind": "source",
                "params": {},
                "x": 0,
                "y": 0,
            },
            {"id": "n2", "name": "print", "kind": "segment", "params": {}},
        ],
        "links": [["n1", "n2"]],
    }
    opened = Workflow.from_dict(old)
    assert workflow_script(opened).text == "INPUT FROM echo\n| print"
    assert opened.to_dict()["links"] == [["n1", "n2"]]


def test_links_a_file_should_not_have_are_dropped_on_opening():
    data = {
        "format": 2,
        "nodes": [
            {"id": "a", "name": "echo", "kind": "source"},
            {"id": "b", "name": "echo", "kind": "source"},
            {"id": "c", "name": "print", "kind": "segment"},
            {"id": "d", "name": "print", "kind": "segment"},
        ],
        # two inputs that are not branches of a fork, a second output, a circle
        "links": [["a", "c"], ["b", "c"], ["a", "d"], ["c", "d"], ["d", "c"]],
    }
    w = Workflow.from_dict(data)
    assert w.links == [("a", "c"), ("c", "d")]


def test_any_sequence_of_edits_leaves_every_step_written_once():
    import random

    from talkpipe.chatterlang.parsers import script_parser

    rng = random.Random(7)
    for _ in range(40):
        w = Workflow()
        for i in range(12):
            kind = rng.choice(
                ["source", "segment", "segment", "variable", "fork", "fork"]
            )
            w.add(
                "echo" if kind == "source" else "print",
                kind,
                i * 10,
                rng.randrange(400),
            )
        for _ in range(60):
            a, b = rng.sample(list(w.nodes), 2)
            action = rng.random()
            if action < 0.75:
                if w.can_connect(a, b) is None:
                    w.connect(a, b)
            elif action < 0.9:
                w.disconnect(a)
            else:
                w.nodes[a].y = rng.randrange(400)
            script = workflow_script(w)
            written = [i for i in w.nodes if i in script.line_of_node]
            empty = {i for i, n in w.nodes.items() if n.kind == "fork"} - set(written)
            assert sorted(script.order) == sorted(written)
            assert len(script.node_at_line) == len(written)
            # only a fork with nothing in its branches is left out
            assert all(all(x.kind == "fork" for x in w.chain_from(i)) for i in empty)
            assert len(written) + len(empty) == len(w.nodes)
            script_parser.parse(
                script.text.replace("print", "p").replace("| @p", "| @v")
            )


def test_tidy_within_a_width_goes_on_under_itself():
    """A long pipeline ran off the edge of the canvas."""
    steps = " | ".join(f"firstN[n={n}]" for n in range(1, 9))
    w = workflow_from_script(f'INPUT FROM echo[data="a"] | {steps} | print')
    before = workflow_script(w).text
    chain = w.chains()[0]
    w.tidy()
    assert len({n.y for n in chain}) == 1  # one row, as wide as it is long
    w.tidy(width=900)
    assert workflow_script(w).text == before
    assert all(n.x + NODE_WIDTH <= 900 for n in chain)
    rows = sorted({n.y for n in chain})
    assert len(rows) == 4  # three steps a row
    # read like text: row by row, each from where the pipeline began
    assert [(n.y, n.x) for n in chain] == sorted((n.y, n.x) for n in chain)
    assert {n.x for n in chain if n.y == rows[1]} == {n.x for n in chain[:3]}
    # however narrow, two steps go in a row
    w.tidy(width=10)
    assert len({n.x for n in chain}) == 2
    assert workflow_script(w).text == before
    # the next pipeline starts under every row of this one
    two = workflow_from_script(
        f'INPUT FROM echo[data="a"] | {steps} | print; INPUT FROM echo[data="b"] | print'
    )
    two.tidy(width=900)
    first, second = two.chains()
    assert second[0].y > max(n.y for n in first)
    assert workflow_script(two).text.count("INPUT FROM") == 2


def test_tidy_within_a_width_keeps_forks_and_loops_whole():
    w, n = forked()
    before = workflow_script(w).text
    w.tidy(width=700)
    assert workflow_script(w).text == before
    # the branches still stacked in one column, after their fork
    assert n["scale"].x == n["firstN"].x
    assert n["firstN"].y > n["scale"].y
    w, loop, n = looped()
    before = workflow_script(w).text
    w.tidy(width=700)
    assert workflow_script(w).text == before
    assert loop.contains(n["double"].x, n["double"].y + NODE_HEIGHT)
    assert n["last"].y > loop.y + loop.height
