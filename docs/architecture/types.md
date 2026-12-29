# Declared Input and Output Types

Every source and segment can say what kind of item it emits and what it needs
to receive. TalkPipe uses those declarations to

- warn when two components that cannot work together are piped, before
  anything runs;
- tell you what flows out of a pipeline, and which fields of an item are its
  content and which describe it;
- list the segments that can come next, with the parameters that make each
  one fit.

The same answers serve two kinds of builder. A **person** sees them in the
[ChatterLang Composer](../api-reference/chatterlang-composer.md), whose
component list marks each segment green (fits), amber (may fit) or red (does
not fit) for the selected step, and on the command line, where a mismatch is
reported at its line and column before anything runs. An **AI agent** gets
them from `talkpipe.catalog` as plain data: instead of guessing at a
component's parameters from its docstring, it can ask which segments can
follow what it has so far, take the suggested parameters, and compile the
result with `type_check = "error"` to confirm the whole pipeline before
running it (see [What can come next](#what-can-come-next) and
[Building a pipeline step by step](#building-a-pipeline-step-by-step)).

Declaring is optional. **A component that declares nothing is *unknown*: it
is never reported, and everything piped to or from it is accepted**, exactly
as before this existed. Nothing here changes how a pipeline runs.

## Asking a component

```python
from talkpipe.chatterlang import compile
from talkpipe.pipe.signature import describe

pipeline = compile('INPUT FROM echo[data="a,b"] | toDict[field_list="_:text"]')
signature = pipeline.describe_io()
print(describe(signature.emits))  # an item {text: str}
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

## Paths and web addresses

Some strings are not prose: `listFiles` emits file paths, an RSS entry's
`link` is a web address. Two annotations say so, wherever `str` would be
written (a parameter, a return type, a model or `TypedDict` field):

| Annotation | Meaning | Shown as |
|------------|---------|----------|
| `PathStr` | the path of a file or directory | `path` |
| `UrlStr` | a web address | `url` |

```python
from typing import Annotated

from pydantic import BaseModel

from talkpipe.pipe.signature import Meta, PathStr, describe, from_annotation


class Saved(BaseModel):
    text: str
    file: Annotated[PathStr, "Where it was written", Meta()]


print(describe(from_annotation(Saved)))  # Saved {text: str, file: path}
print(type(Saved(text="t", file="out/a.txt").file))  # <class 'str'>
```

Both are `Annotated[str, ...]`: the values are ordinary strings, pydantic
validates them as `str`, and nothing changes at run time. The format never
makes a pipeline fail a check, because any string may be a path. A path
fits where `str` is wanted. A plain `str` where a path or a web address is
wanted, like a path where a web address is wanted, is *possible*: tools show
it as doubtful (amber in the composer, explained as "may or may not be
that", with the `cast` that settles it), and compiling a script reports
nothing, since only mismatches are reported.

To say that a string is a path or a web address, cast it: `cast` takes
`"path"`, `"url"` and `"link"` beside Python's type names. The value becomes
a `str` and the pipeline knows which kind:

```chatterlang
INPUT FROM echo[data="notes/a.txt"] | cast[cast_type="path"] | readFile | print
```

What it changes is which field a tool reaches for. After `readFile`, whose
items have `content: str` and `source: path`, `llmPrompt` is pointed at
`content` and `readcsv` at `source`; after `rss`, `downloadURL` is pointed
at `link`. When a segment wants a path and no field is declared to be one,
no field is suggested.

## Parameters the configuration fills in

A parameter that falls back to a configuration key when it is left unset
says so with `ConfiguredBy`, after its description:

```python
from typing import Annotated

from talkpipe.pipe.signature import ConfiguredBy
from talkpipe.util.doc_extraction import extract_function_info


def ask(
    items,
    model: Annotated[
        str | None, "The model's name", ConfiguredBy("default_model_name")
    ] = None,
):
    """Send each item to a model."""


print(extract_function_info(ask)["parameters"][0].configured_by)
```

The marker is documentation for tools and people; reading the key remains
the component's job. It appears as `configured_by` on a parameter in
`/api/reference`, as "(configuration: key)" in the generated reference, and
in the composer, which shows the configured value in the empty field and
says the parameter need not be entered. Mark only a parameter that may be
left out. When the component has a value of its own for when the key is not
set either, give it as the second argument
(`ConfiguredBy("llm_timeout", 120.0)`); it is reported as
`configured_default`. Every built-in parameter that reads the configuration
is marked: model and embedding names and sources, timeouts, the e-mail
servers, addresses and password, the MongoDB connection string, the RSS
feed address and the download user agent.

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
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    declare_io,
    describe,
    field_io,
    need,
    same,
)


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


print(describe(Shorten(field="body", set_as="short").describe_io().emits))
print(keep_known().describe_io().requires)
```

- `same()` — a pass-through. `same(str)` also requires strings.
- `accepts=` / `emits=` — Python annotations: `str`, `list[float]`, a
  pydantic model, a `TypedDict`, a union.
- a function of the parameters — `p["name"]` reads a parameter (its default
  if it was not given). `field_io(p, value, result)` is the `field` / `set_as`
  rule; `need(p, "param", type)` is "the path named by this parameter must
  hold this type"; `INPUT` is the incoming item, and `With(INPUT, "name", T)`
  is the incoming item with a field added. Wherever a type goes (`need`,
  `field_io`, `same`, `With`, the `emits` of an `IO`) write a Python
  annotation (`int`, `list[str]`, a model, a `TypedDict`) or one of the
  ready-made types `STR`, `INT`, `FLOAT`, `BOOL`, `PATH` and `URL`.
- `converts=True` on `need` and `field_io` — for a component that turns
  whatever it reads into the type itself (`llmPrompt` calls `str` on its
  item): the type is what it is made for, and no other type is a mismatch.
- `also_reads(declaration, "param", ...)` — the declaration, plus the fields
  those parameters name (one path or a `path:label` list). For fields read
  beside the main input: `also_reads(same(), "subject_field", "body_fields")`.
  With `lenient=True` (or a function of the parameters) a field that is not
  there is only *possible*, for a segment that carries on without it.

A class can instead override the classmethod `io_signature(cls, params)`.

## What gets checked

The check runs when a pipeline is put together: by the ChatterLang compiler
over the whole script, before any component is constructed, and by `|` in
Python, one link at a time.

Only a **definite** mismatch between two declared components is reported:

- a segment needs one type and receives another (`echo | scale`: a number
  wanted, text supplied);
- a segment reads a field the incoming item cannot have;
- `set_as` on an item that cannot take a new field, such as a plain string;
- in ChatterLang, a quoted value that cannot be the number or boolean its
  parameter is declared as (`firstN[n="two"]`, `llmPrompt[temperature="hot"]`).
  Only parameters annotated `int`, `float`, `bool` or `str` (alone or with
  `| None`), or as a number, `int | float`, are looked at
  (`scale[multiplier="ten"]`), and only literals written in the script: text that
  reads as a number, a constant, a `@variable` and a `$key` are left alone.

Anything uncertain is left alone: an unknown component on either side, a
union where only some members fit, an open model that may or may not have the
field.

By default a mismatch is a `PipeTypeWarning` (also logged), and the pipeline
is still built. The command-line applications (`chatterlang_script`,
`chatterlang_serve`, `chatterlang_workbench`) show it once, as the log line;
an application of your own gets the same with
`talkpipe.chatterlang.compiler.log_type_warnings_only()`.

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

The value is read when the configuration is first loaded, so set the
environment variable before the process starts. From Python, set it on the
loaded configuration instead; `warnings` filters work on `PipeTypeWarning`
like on any other warning:

```python
import warnings
from collections.abc import Iterable, Iterator

from talkpipe.pipe.core import PipeTypeError, PipeTypeWarning, segment
from talkpipe.pipe.math import arange
from talkpipe.pipe.signature import declare_io
from talkpipe.util.config import get_config


@segment()
def label(items: Iterable[str]) -> Iterator[str]:  # really takes anything
    for item in items:
        yield f"item {item}"


config = get_config()
previous = config.get("type_check")
config["type_check"] = "error"  # the same as TALKPIPE_type_check=error
try:
    arange(lower=0, upper=2) | label()
except PipeTypeError as error:
    print(error)
if previous is None:
    del config["type_check"]
else:
    config["type_check"] = previous

with warnings.catch_warnings():
    warnings.simplefilter("ignore", PipeTypeWarning)  # silence one place
    arange(lower=0, upper=2) | label()

declare_io()(label)  # replace a declaration that is wrong: now unknown
pipeline = arange(lower=0, upper=2) | label()
print(list(pipeline()))
```

### When a warning appears

The message names the segment, what it needs and what it receives:

```text
ChatterLang, line 1, column 31: scale needs int | float in the incoming item, but receives str. Convert it first, e.g. cast[cast_type="int"]. (Type check: if the component's declared types are wrong, fix its item annotations or its @declare_io; to turn the check off set TALKPIPE_type_check=off.)
```

- **The pipeline is wrong** (the usual case): change it so the segment gets
  what it needs. Here, `cast[cast_type="int"]` before `scale`; for a `set_as`
  on a plain string, `toDict[field_list="_:text"]` first; for a field that
  does not exist, the name in `field=`.
- **The declaration is wrong**: the pipeline works and the segment's declared
  types are narrower than its code. If the component is yours, fix its
  annotations or its `@declare_io`. If it is not, `declare_io()(TheirSegment)`
  (as in the example above) makes it unknown until its author fixes it, or
  give it the right declaration the same way.
- **Neither can be changed now**: filter `PipeTypeWarning`, or set
  `type_check` to `off`.

The item annotations of an `@segment`, `@source` or `@field_segment`
function are its declaration even if they were written before this check
existed. A function annotated `Iterable[str]` that in fact accepts anything
is reported when it is piped after a source of numbers; widen the annotation
(`Iterable[Any]`) to say what the code does. A component that declares
nothing can never cause a warning.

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

`script_parser.parse` looks up every `$key` in the configuration and raises
when one is not set, as compiling does. To examine a script on a machine
that lacks its configuration, parse it with
`talkpipe.chatterlang.parsers.parse_for_analysis(...)` instead: an unknown
`$key` is kept as a `ConfigRef` placeholder, which inference treats as a
value it does not know. `talkpipe.catalog` and the workbench lint do this
(the lint still reports the missing key).

## The content marker

A segment with no `field` receives the whole item. After a step that emits
records, that is usually not what is wanted: `readFile | llmPrompt` sends the
model the whole `ExtractionResult`, and the fix is `field="content"`. The
marker lets a pipeline say that without knowing the name:

- ChatterLang: `llmPrompt[field="<content>"]`
- Pipe API: `llmPrompt(field=CONTENT)`, with
  `from talkpipe.pipe.signature import CONTENT` (the same string)

It means "the primary content of what the previous step emits", and it is
replaced by a real path **when the pipeline is put together**: by the
ChatterLang compiler before the segment is constructed, and by `|` in the
pipe API. Nothing is looked up per item, and the segment runs exactly as if
the path had been written.

| The previous step is declared to emit | `"<content>"` becomes |
|---|---|
| a record (pydantic model, `TypedDict`) with a primary content field | that field's name, e.g. `content` after `readFile` |
| a union whose members all agree | what they agree on |
| a scalar or a list, e.g. `str` after `echo` or `llmPrompt` | `_`, the whole item |
| a record with no primary content field (or more than one) | an error |
| a dictionary whose fields are not declared (`dict[str, ...]`) | an error |
| a union whose members disagree (`Doc \| str`, or two different fields) | an error |
| unknown: nothing before it, a `lambda`, an undeclared component | an error |

```python
from collections.abc import Iterator
from typing import Annotated

from pydantic import BaseModel

from talkpipe.chatterlang import compiler, register_source
from talkpipe.pipe.core import field_segment, source
from talkpipe.pipe.signature import CONTENT, Content, Meta


class Note(BaseModel):
    text: Annotated[str, "The note", Content(primary=True)]
    author: Annotated[str, "Who wrote it", Meta()]


@register_source("notes")
@source()
def notes() -> Iterator[Note]:
    yield Note(text="buy milk", author="sam")


@field_segment()
def shout(text: str) -> str:
    return text.upper()


segment = shout(field=CONTENT)
pipeline = notes() | segment  # resolved here, to field="text"
print(segment.field, list(pipeline()))

script = compiler.compile('INPUT FROM notes | slice[field="<content>", range="0:3"]')
print(list(script()))
```

**It is an instruction, not a check.** A marker that cannot be resolved stops
the pipeline from being built, whatever `type_check` is set to (including
`off`): a `CompileError` of kind `"type"` with a line and column in
ChatterLang, a `PipeTypeError` from `|`. The message names the segment and
the parameter, says what the previous step emits (or that it declares
nothing), and asks for the field by name:

```text
ChatterLang, line 1, column 59: slice: field="<content>" could not be resolved: the previous step emits an item {text: str}, which has no primary content field. Name the field explicitly instead (field="...").
```

**Which parameters take it.** Any parameter that the segment's signature
records as a path into the incoming item, which is what `need(p, "field", ...)`
and `field_io(p, ...)` do: `field` on every field segment, and parameters
such as `image_field`, `content_field` or `query_field` where a component
declares them that way.

**Everywhere else it is plain text.** For any other parameter of a segment
(a template, a pattern, a separator), for every parameter of a segment that
declares no signature, and inside a list, the text `<content>` is the value
it has always been: it is passed to the segment unchanged, nothing is
raised, and a segment holding it runs. Because that may be a mistake (the
marker written where it means nothing), the type check mentions it, as a
`PipeTypeWarning` and a lint warning, never as an error, even with
`type_check = error`; `off` is silent:

```text
ChatterLang, line 1, column 29: fillTemplate: template="<content>" is passed as plain text, not as the previous step's content: template is not declared as a parameter that names a field of the incoming item.
```

In `infer_script` these are `"possible"` issues, also listed in
`ScriptTypes.plain_content`. A source has no previous step, so the text in a
source's parameter is ordinary data and is not mentioned at all.

**ChatterLang** resolves it for the whole script with the same inference the
type check uses, so forks, loops and `@variable` sources are typed as
described above. A segment in a loop is built once: if the marker would
stand for different paths on different passes, that is an error too. The
marker may come from a `CONST`. `infer_script` types the stage as if the
resolved path had been written, and each stage carries what was found in
`StageType.resolved` (`{"field": "content"}`); unresolvable markers are in
`ScriptTypes.unresolved` as well as in `issues`. A `ParsedPipeline` or
`ForkNode` compiled on its own has no script to be resolved in, and is
rejected if a path parameter in it holds the marker.

**The pipe API** resolves it at `upstream | segment` (and, for
`upstream | (first | rest)`, in `first`). The segment already exists and its
constructor is not run again, so the segment has to be able to take the path
afterwards:

- every `AbstractFieldSegment` and `@field_segment` (`field`);
- every `@segment` function, for a parameter passed by keyword;
- a class that lists the parameter in `_path_params`, which promises that the
  constructor only stores it in the attribute of the same name:
  `llmPrompt` and the segments derived from it, `llmVisionPrompt`
  (`image_field`), `constructRagPrompt`, `mongoSearch` and the comparison
  filters (`gt`, `lt`, ...).

For anything else (`shingleText`, `makeVectorDatabase`, `ragToText`, a
positional argument of an `@segment` function) `|` raises a `PipeTypeError`
that gives the path to write instead. These all work in ChatterLang, where
the constructor receives the resolved path. A segment that still holds the
marker when it is run (called on items directly, turned into a function with
`as_function`, or placed in a `Pipeline(...)` built without `|`) raises a
`PipeTypeError` at once instead of looking for a field called `<content>`. A
segment is resolved once, by the first `|` that puts something before it.

**It is opt-in, and not the default.** Leaving `field` out still means the
whole item, everywhere. Existing pipelines rely on that: a segment after
`readFile` that formats, filters or stores the whole record, a prompt built
from a whole dictionary, every component that declares nothing. Making the
primary content the default would change what those receive, silently.
`talkpipe.catalog` keeps suggesting the concrete name (`field="content"`).

**Can an existing script contain it?** Not as a field path that meant
something. `extract_property` reads each step of a path as an attribute, a
dictionary key or a list index. `<content>` cannot be an attribute, a
pydantic field or a key of a class-style `TypedDict`, and it is not an index.
The one thing it could have named is a dictionary key spelled exactly
`<content>`; such a key can still be read as `field="_.<content>"`. A
parameter that is not a path keeps the text, as described above, so a
template or a pattern that is exactly `<content>` behaves as it did.

## What can come next

`talkpipe.catalog` answers the question an editor or an agent asks while
building a pipeline:

```python
from talkpipe import catalog
from talkpipe.pipe.signature import describe

candidates = catalog.can_follow(
    'INPUT FROM echo[data="report.pdf"] | readFile', include_unknown=False
)
by_name = {c.name: c for c in candidates}
print(by_name["llmPrompt"].chatterlang())  # llmPrompt[field="content"]
print(describe(by_name["llmPrompt"].emits))  # str
print("scale" in by_name)  # False: it needs numbers
```

The upstream may be a ChatterLang script, a constructed pipeline, a
signature, or a type. Candidates come from the registry, so a segment of
your own is offered once it is registered (`@register_segment("name")`, or a
plugin entry point). Each candidate has

- `params` and `chatterlang()` — the parameters that make it fit. A segment
  that reads a field is pointed at the upstream's primary content field
  first, then other content, then a field of the right type; one that wants
  a path or a web address, only at a field declared to be one. A segment
  that works on text is never pointed at a metadata field (an id, a status,
  a name): it is then left out, or offered as it stands if it takes
  anything. A path, a web address or a number is taken from metadata;
- `emits` — what the pipeline would emit with the segment added;
- `fit` — `"yes"`, `"possible"` (it depends on which kind of item turns up,
  or the only number that fits is metadata) or `"unknown"` (the segment
  declares nothing);
- `specific` — true for a segment that asks for the kind of item the
  upstream emits (text after text, a path after `listFiles`), false for one
  that fits because it takes anything (`print`, `firstN`). It is what the
  composer shows as bold green, and filtering on it is the quickest way to
  shorten the list handed to a model;
- `note` — a short explanation when the fit needs one (what it emits
  depends on a parameter not set yet, the segment declares no types, the
  number it reads is metadata), or empty;
- `aliases` and `kind` — the segment's other registered names, and
  `"segment"` (or `"source"` from `can_precede`).
- `required` — the parameters it cannot be built without that `params`
  does not set (`system_prompt` for `llmScore`), so the script must give
  them;
- `description` — what it does: the first sentence of its docstring.

Segments that definitely cannot take the upstream's items are left out.
Candidates that fit come first, the `specific` ones before the rest, then
the possible ones, then the unknown ones.

`catalog.can_precede(name, **params)` asks the other way round: which
sources and segments could feed a step that is already chosen
(`can_precede("readFile")` offers `listFiles`), as the composer's *What can
come before* does. For these candidates `emits` is what the chosen step
emits when the candidate feeds it, so every line of `describe_candidates`
for `can_precede("listFiles")` ends in `-> path`.

`catalog.signature_of(name, **params)`, `catalog.sources()` and
`catalog.segments()` describe single components, each with a one-line
`description` (the first sentence of its docstring) and `interacts`:
`"asks"` for a component that asks the user something as it runs (`askFile`,
`saveAs`, `prompt`), `"shows"` for one that shows them something (`showGauge`,
`showTable`), empty for the rest. `category`, `title` and `words` say
[what it is for](extending-talkpipe.md#what-a-component-is-for). A candidate from `can_follow` does not
carry it, so a tool building a pipeline that will run unattended looks it up
with `catalog.signature_of(candidate.name).interacts`. Every result has a
`to_dict()` for JSON. A script passed as an upstream that does not parse, or
that names a component nobody registered, raises `CompileError` at its line
and column, as compiling it would. `catalog.parameters_of(name)` lists the parameters a
component takes, one dictionary each with its `name`, `annotation` (type),
`default`, `description` and `required`: what `chatterlang_reference_browser`
shows. `format` is `"path"` or `"url"` for a parameter annotated `PathStr`
or `UrlStr` (empty otherwise), and `configured_by` / `configured_default`
name the configuration key a parameter left unset is read from. `catalog.emitted_type(upstream)` is the type an upstream emits, and
`catalog.describe_candidates(candidates)` renders a list of candidates as
text, one per line, for a prompt or a terminal:

```python
from talkpipe import catalog
from talkpipe.pipe.signature import describe

upstream = 'INPUT FROM echo[data="3,1,2"] | cast[cast_type="int"]'
print(describe(catalog.emitted_type(upstream)))
candidates = catalog.can_follow(upstream, include_unknown=False)
print(catalog.describe_candidates(candidates[:5]))
```

The [ChatterLang Composer](../api-reference/chatterlang-composer.md) is
built on these calls: the marks under **What can follow** come from
`can_follow`, and the parameters it suggests for a segment come from that
candidate's `params`.

### Building a pipeline step by step

An agent (or a script that generates pipelines) can grow one valid step at a
time: ask what fits, choose by name, append the suggested ChatterLang, and
repeat. The final compile with the type check set to error confirms the whole
script before anything is constructed:

```python
from talkpipe import catalog
from talkpipe.chatterlang import CompileError, compile
from talkpipe.util.config import get_config

script = 'INPUT FROM echo[data="3,1,2"] | cast[cast_type="int"]'
for wanted in ("scale", "toDict"):
    candidates = catalog.can_follow(script, include_unknown=False)
    step = next(c for c in candidates if c.name == wanted)
    script += " | " + step.chatterlang()
print(script)

config = get_config()
previous = config.get("type_check")
config["type_check"] = "error"
try:
    pipeline = compile(script)
except CompileError as error:  # a definite mismatch, or a missing parameter
    print(error)  # hand it back to the model and let it try again
finally:
    config["type_check"] = previous
```

`can_follow` and `emitted_type` raise the same `CompileError` for a script
that names a component which is not registered, with the closest names, so
a misspelt step is not mistaken for one that anything may follow.

In a real agent the choice between candidates is the model's: give it
`catalog.describe_candidates(candidates, descriptions=True)`, one line per
candidate with its parameters, what it would emit and what it does (the first
sentence of its docstring, also `candidate.description`), and parse the name it
picks.

`chatterlang()` holds only the parameters that make a candidate *fit*. A
segment that also needs a parameter of its own (`llmExtractTerms` needs a
`system_prompt`, `splitText` its `criteria`) lists it in
`candidate.required`, and `describe_candidates` adds `[also needs
system_prompt]` to its line: the script does not compile until it is given.
Have the model fill such parameters in, giving it
`catalog.parameters_of(candidate.name)` (every parameter with its type,
default and description; a model that is to say what an `llmPrompt` does
with each item needs to know about `system_prompt`), or retry with the
`CompileError`, which names the missing one.

Some things the type check does not do for an agent:

- **It confirms that a pipeline can run, not that it does what was asked.**
  Several candidates are valid at most steps (any text segment after a file
  path, a reader after a record that has a path in it), so a model can build
  a script that compiles and is useless. Check the output, or have the model
  plan the steps before picking them. Small local models (a 3B model such as
  `llama3.2`) pick poorly from a long list; filter the list (`specific`, a
  list of names you allow) and constrain the reply to the names offered, for
  instance with `llmPrompt`'s `output_format` (guided generation) and a
  pydantic model whose field is a `Literal` of those names.
- **It says nothing about side effects.** Candidates include segments that
  delete files (`deleteFile`), write them (`writeString`, `writeCsv`,
  `writePickle`), send mail (`sendEmail`) or write to a database (`mongoInsert`,
  `addToLanceDB`, `makeVectorDatabase`, `indexFTS`), and sources that run
  commands (`exec`). Decide which of them a model may choose, by an allow
  list rather than a deny list where you can; see
  [Security and trust model](security.md).

The deprecated workbench serves the same information over HTTP: each entry of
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
