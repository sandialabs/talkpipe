# Declared Input and Output Types

Every source and segment can say what kind of item it emits and what it needs
to receive. TalkPipe uses those declarations to

- warn when two components that cannot work together are piped, before
  anything runs;
- tell you what flows out of a pipeline, and which fields of an item are its
  content and which describe it;
- list the segments that can come next, with the parameters that make each
  one fit.

Declaring is optional. **A component that declares nothing is *unknown*: it
is never reported, and everything piped to or from it is accepted**, exactly
as before this existed. Nothing here changes how a pipeline runs.

## Asking a component

```python
from talkpipe.chatterlang import compile
from talkpipe.pipe.signature import describe

pipeline = compile('INPUT FROM echo[data="a,b"] | toDict[field_list="_:text"]')
signature = pipeline.describe_io()
print(describe(signature.emits))
```

`describe_io()` works on a single source or segment, on a pipeline built with
`|`, and on a compiled script. It returns an `IO`: `requires` (what the
component needs of its input) and `emits` (the type of the items it yields).

The answer depends on the parameters. `llmPrompt` emits a string;
`llmPrompt[set_as="answer"]` emits the incoming item with an `answer` field
added. That is why a signature is computed from the component's class *and
its parameters*, without constructing it, so it is safe to ask about a
component that would open a database or contact a model when built:

```python
from talkpipe import catalog
from talkpipe.pipe.signature import describe

stored = catalog.signature_of("llmPrompt", field="question", set_as="answer")
print(stored.requires_text())
print(stored.emits_text())
print(stored.shape_params)
print(describe(catalog.emitted_type('INPUT FROM echo[data="a.pdf"] | readFile')))
```

`shape_params` names the parameters that change what the component requires
or emits.

## Content, metadata and the primary field

A fielded item (a pydantic model, or a dictionary described by a
`TypedDict`) marks each field with a role:

| Role | Meaning | Marker |
|------|---------|--------|
| content | the material a pipeline works on: text, an image, an answer | `Content()` |
| metadata | describes the item: where it came from, its id, a score | `Meta()` |
| internal | a working field tools should not offer to users | `Internal()`, or any name starting with `_` |

One content field may be marked `Content(primary=True)`: the field a
following segment most likely wants. Markers go in the same `Annotated[...]`
that already carries the description:

```python
from typing import Annotated

from pydantic import BaseModel, ConfigDict

from talkpipe.pipe.signature import Content, Meta, describe, from_annotation


class Article(BaseModel):
    model_config = ConfigDict(extra="allow")

    body: Annotated[str, "The article text", Content(primary=True)]
    summary: Annotated[str, "A one-paragraph summary", Content()]
    url: Annotated[str, "Where it was fetched from", Meta()]


record = from_annotation(Article)
print(describe(record))
print({name: spec.role.value for name, spec in record.fields.items()})
```

A model with `extra="allow"` can take new fields (`set_as`) and may hold
fields it does not declare; a model without it is closed, so `set_as` onto it
and reading an undeclared field are both reported. A `TypedDict` describes a
dictionary: fields can be added, and the declared keys are the ones known.

Roles are annotations only. They add nothing to the item at run time and do
not change validation.

## Declaring a component

**Often there is nothing to do.** A decorated function's own annotations are
its declaration:

```python
from collections.abc import Iterable, Iterator
from typing import Annotated

from talkpipe.pipe.core import field_segment, segment
from talkpipe.pipe.signature import describe


@segment()
def lengths(items: Iterable[str]) -> Iterator[int]:
    for item in items:
        yield len(item)


@field_segment()
def shout(text: Annotated[str, "The text to upper-case"]) -> str:
    return text.upper()


print(describe(lengths().describe_io().emits))
print(describe(shout(field="title", set_as="loud").describe_io().emits))
```

`Any`, or no annotation, means unknown. A `@field_segment` gets the whole
`field` / `set_as` rule for free: it reads its value from `field` (or the
whole item) and either emits the result or stores it under `set_as`.

**Otherwise, stack `@declare_io` under the registration decorator.** Three
forms cover almost everything:

```python
from collections.abc import Iterable, Iterator
from typing import Any

from talkpipe.pipe.core import AbstractSegment, segment
from talkpipe.pipe.signature import IO, INPUT, STR, declare_io, field_io, need, same


@declare_io(same())  # emits the items it receives: filters, side effects
@segment()
def log_each(items: Iterable[Any]) -> Iterator[Any]:
    for item in items:
        yield item


@declare_io(accepts=str, emits=int)  # fixed types
class CountWords(AbstractSegment[str, int]):
    def transform(self, input_iter: Iterable[str]) -> Iterator[int]:
        for text in input_iter:
            yield len(text.split())


# Depends on the parameters: a function of them.
@declare_io(lambda p: field_io(p, STR, STR))
class Shorten(AbstractSegment[Any, Any]):
    def __init__(self, field: str | None = None, set_as: str | None = None):
        super().__init__()
        self.field, self.set_as = field, set_as

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        yield from input_iter


@declare_io(lambda p: IO((need(p, "key_field", STR),), INPUT))
@segment(key_field="id")
def keep_known(items: Iterable[Any], key_field: str) -> Iterator[Any]:
    yield from items


print(Shorten(field="body", set_as="short").describe_io())
print(keep_known().describe_io())
```

- `same()` — a pass-through. `same(str)` also requires strings.
- `accepts=` / `emits=` — Python annotations: `str`, `list[float]`, a
  pydantic model, a `TypedDict`, a union.
- a function of the parameters — `p["name"]` reads a parameter (its default
  if it was not given). `field_io(p, value, result)` is the `field` / `set_as`
  rule; `need(p, "param", type)` is "the path named by this parameter must
  hold this type"; `INPUT` is the incoming item, and `With(INPUT, "name", T)`
  is the incoming item with a field added.

A class can instead override the classmethod `io_signature(cls, params)`.

## What gets checked

The check runs when a pipeline is put together: by the ChatterLang compiler
over the whole script, before any component is constructed, and by `|` in
Python, one link at a time.

Only a **definite** mismatch between two declared components is reported:

- a segment needs one type and receives another (`echo | scale`: a number
  wanted, text supplied);
- a segment reads a field the incoming item cannot have;
- `set_as` on an item that cannot take a new field, such as a plain string.

Anything uncertain is left alone: an unknown component on either side, a
union where only some members fit, an open model that may or may not have the
field.

By default a mismatch is a `PipeTypeWarning` (also logged), and the pipeline
is still built:

```python
import warnings

from talkpipe.chatterlang import compile
from talkpipe.pipe.core import PipeTypeWarning

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    compile('INPUT FROM echo[data="a,b"] | hash[set_as="digest"]')

for warning in caught:
    if issubclass(warning.category, PipeTypeWarning):
        print(warning.message)
```

The `type_check` configuration value changes that:

| `type_check` | A definite mismatch |
|--------------|---------------------|
| `warn` (default) | `PipeTypeWarning`, and the pipeline is built |
| `error` | `CompileError` with `kind="type"`, `line` and `column` from ChatterLang; `PipeTypeError` (a `TypeError`) from `\|` |
| `off` | nothing |

Set it as `type_check = "error"` in `~/.talkpipe.toml` or as
`TALKPIPE_type_check=error` in the environment.

If a warning is wrong, the declaration is wrong: fix the component's
annotations or its `@declare_io`. A third-party component that declares
nothing can never cause one.

To inspect a script without compiling it, use the inference directly:

```python
from talkpipe.chatterlang.compiler import remove_comments
from talkpipe.chatterlang.inference import infer_script
from talkpipe.chatterlang.parsers import script_parser
from talkpipe.pipe.signature import describe

script = 'INPUT FROM echo[data="a,b"] | toDict[field_list="_:text"] | hash[set_as="digest"]'
types = infer_script(script_parser.parse(remove_comments(script)))
for stage in types.stages:
    print(stage.name, "->", describe(stage.emits))
print(types.mismatches)
```

## What can come next

`talkpipe.catalog` answers the question an editor or an agent asks while
building a pipeline:

```python
from talkpipe import catalog

candidates = catalog.can_follow(
    'INPUT FROM echo[data="report.pdf"] | readFile', include_unknown=False
)
by_name = {c.name: c for c in candidates}
print(by_name["llmPrompt"].chatterlang())
print(by_name["llmPrompt"].emits)
print("scale" in by_name)  # needs numbers: left out
```

The upstream may be a ChatterLang script, a constructed pipeline, a
signature, or a type. Each candidate has

- `params` and `chatterlang()` — the parameters that make it fit. A segment
  that reads a field is pointed at the upstream's primary content field
  first, then other content, then a field of the right type;
- `emits` — what the pipeline would emit with the segment added;
- `fit` — `"yes"`, `"possible"` (it depends on which kind of item turns up,
  or the only field that fits is metadata) or `"unknown"` (the segment
  declares nothing).

Segments that definitely cannot take the upstream's items are left out.

`catalog.signature_of(name, **params)`, `catalog.sources()` and
`catalog.segments()` describe single components; every result has a
`to_dict()` for JSON.

The same information is served by the workbench: each entry of
`/api/reference` carries `input`, `output` (with field roles), `shape_params`
and `declared`; `/api/lint` reports mismatches as `kind: "type"` diagnostics
at their line and column; and the next-component suggestions are limited to
segments that can take the items at the cursor.

## Keeping declarations honest

A declaration that says one thing while the code does another is worse than
none. Setting `TALKPIPE_CHECK_SIGNATURES=1` makes every component check each
item it emits against its declaration and raise `SignatureConformanceError`
on the first one that does not conform. It is meant for test runs (TalkPipe's
own CI runs its suite a second time with it on), not for production:

```bash
TALKPIPE_CHECK_SIGNATURES=1 pytest
```

TalkPipe's test suite also requires every built-in component to declare a
signature, or to be listed with the reason it cannot
(`tests/talkpipe/test_signatures_complete.py`).

## Limits

- Types are structural and gradual. There is no way to say "an embedding" as
  opposed to any list of floats, and no record of how many items a segment
  emits per input.
- `lambda`, `snippet` and anything else that evaluates code or loads a script
  at run time is unknown.
- A parameter set from a configuration value (`$key`) that is not known when
  the script is checked leaves its component unknown.
- In a loop, a variable whose type keeps changing from one pass to the next
  is treated as unknown.
