# Extending TalkPipe

This guide explains how to add custom **sources** (pipeline starters) and **segments** (stream processors), register them for the ChatterLang DSL, and ship them in packages. The first example below needs no background; once your components pass dictionaries around or join the higher-level pipelines, read the [Data Protocol](protocol.md) so stream conventions stay consistent.

## A minimal registered segment

You usually implement a segment as a small function and attach two decorators: `@segment()` turns the function into a segment class factory, and `@register_segment("nameInChatterLang")` adds that class to the global registry under one or more ChatterLang names.

> **Import note:** `talkpipe` re-exports `segment`, `register_segment`, `compile`, and friends at the top level as convenience shortcuts. `from talkpipe import segment, register_segment` and `from talkpipe.chatterlang import registry, compiler` (used in the README) are equivalent — pick one style and use it consistently. This guide uses the top-level shortcuts.

```python
from typing import Iterator, Any

from talkpipe import segment, register_segment
from talkpipe.chatterlang import compile
from talkpipe.pipe import io


@register_segment("doubleEach")
@segment()
def double_each(items: Iterator[Any], factor: int = 2) -> Iterator[Any]:
    """Multiply each numeric item by factor (strings are parsed as integers)."""
    for item in items:
        yield int(item) * factor


# Pipe API: build and run in the same Python process where the decorators ran.
pipeline = io.echo(data="1,2,3") | double_each(factor=10)
print(list(pipeline()))

# ChatterLang: the name matches @register_segment; parameters map to the segment.
# Add "| print" when you want each item on stdout while developing.
fn = compile('INPUT FROM echo[data="1,2,3"] | doubleEach[factor=10]')
print(list(fn()))
```

Both `print` calls show `[10, 20, 30]`.

The item annotations are more than documentation. TalkPipe reads them as the segment's **declared input and output types**: annotated `Iterator[Any]`, `doubleEach` accepts anything and promises nothing, so it is never flagged and fits anywhere. Annotate it `items: Iterable[int] -> Iterator[int]` and the compiler warns when text is piped into it, the [ChatterLang Composer](../api-reference/chatterlang-composer.md) marks it green only after steps that emit numbers, and `talkpipe.catalog.can_follow` offers it to an agent in the same places. When the output depends on a parameter such as `set_as`, use `@declare_io` instead; [Declared input and output types](types.md#declaring-a-component) shows both.

To use a one-file segment like this from the command-line tools without packaging it, save the definition (the imports and the decorated function) as, say, `my_segments.py` and pass `--load-module my_segments.py` to `chatterlang_script` or `chatterlang_serve` (in [ChatterLang Composer](../api-reference/chatterlang-composer.md#components-of-your-own), attach it in the Modules panel); the file is imported first, so `doubleEach` is registered before the script compiles.

Calling a pipeline (`pipeline()`) or a compiled script (`fn()`) directly returns a lazy generator, which is why both calls above are wrapped in `list(...)`. The README examples use `.as_function()` instead, which wraps the same call in a plain function that returns a list (or a single value with `single_out=True`).

**Why this pattern fits many workflows**

- **Notebooks and ad hoc scripts**: Define the function in a cell or file and run it. Decorators run at import time, so the segment is registered in that interpreter session. Use the pipe API (`source | segment() | …`) immediately, or call `compile(...)` on ChatterLang text in the same process.
- **Application code**: Keep segments in a project module and import that module early (for example from your `main`). Registration is a side effect of import, so ChatterLang and any tooling that resolves names through the registry see your segment without extra wiring.
- **Installable libraries**: Publish a package whose modules use `@register_segment` / `@register_source`, and declare **`talkpipe.segments`** / **`talkpipe.sources`** entry points in `pyproject.toml` so the hybrid registry can import the defining module on demand (see [Registry, ChatterLang names, and entry points](#registry-chatterlang-names-and-entry-points)). Optional **`talkpipe.plugins`** entry points load whole plugin modules when `talkpipe` is imported—useful for one-time setup or side-effect imports across many components.

The same streaming model applies everywhere: sources `yield` items, segments consume an iterable and `yield` outputs, so pipelines stay lazy and memory-friendly from a notebook through to production services.

---

## Core building blocks

TalkPipe pipelines are built from:

- **`AbstractSource`** — starts a pipeline; implements `generate()` and yields items.
- **`AbstractSegment`** — transforms a stream; implements `transform(input_iter)` and yields items.

Both are iterator-based so work is done on demand, which matters for large data or slow IO.

### Custom sources

**Class-based** sources subclass `AbstractSource` and implement `generate()`. Use this when you hold connection state, configuration, or other resources tied to the source instance.

**Function-based** sources use `@source` or `@source(...)`. The decorator wraps a generator function in a small `AbstractSource` subclass, which keeps simple cases short and readable.

The examples below use stubs where a real integration would open databases or files.

#### Class-based source (sketch)

```python
from contextlib import contextmanager
from typing import Iterator

from talkpipe.pipe import io
from talkpipe.pipe.core import AbstractSource


@contextmanager
def get_connection(connection_string: str):
    """Replace with a real connection (e.g. DB driver)."""
    class Conn:
        def execute(self, query):
            return []  # Stub: yield no rows

    yield Conn()


class DatabaseSource(AbstractSource[dict]):
    """Example source that reads rows from a database."""

    def __init__(self, connection_string: str, query: str):
        super().__init__()
        self.connection_string = connection_string
        self.query = query

    def generate(self) -> Iterator[dict]:
        with get_connection(self.connection_string) as conn:
            for row in conn.execute(self.query):
                yield dict(row)


db_source = DatabaseSource("sqlite:///data.db", "SELECT * FROM users")
pipeline = db_source | io.Print()
list(pipeline())
```

#### Function-based source with `@source`

```python
from talkpipe.pipe.core import source


@source
def count_source():
    """Emit counting numbers."""
    for i in range(100):
        yield i


@source()
def file_lines_source(filename: str):
    """Emit one dict per line from a file."""
    with open(filename, encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            yield {"line_number": line_num, "content": line.strip()}


numbers = count_source()
file_data = file_lines_source(filename="data.txt")
```

### Custom segments

**Class-based** segments subclass `AbstractSegment` and implement `transform(self, input_iter)`.

**Function-based** segments use `@segment` or `@segment(...)`. The function receives the upstream iterable as the first argument; additional arguments become constructor parameters on the generated class (for example `filter_by_field(field="status", value="active")`).

**Field helpers**: `@field_segment()` builds a segment that reads one field per item, applies your function, and can write results to another field—useful for record-shaped dicts (see the protocol doc for metadata and field conventions).

#### Class-based segment

```python
from typing import Iterable, Iterator

from talkpipe.pipe import io
from talkpipe.pipe.core import AbstractSegment


class JsonParseSegment(AbstractSegment[str, dict]):
    """Parse JSON strings into dicts."""

    def __init__(self, fail_on_invalid: bool = True):
        super().__init__()
        self.fail_on_invalid = fail_on_invalid

    def transform(self, input_iter: Iterable[str]) -> Iterator[dict]:
        import json

        for json_str in input_iter:
            try:
                yield json.loads(json_str)
            except json.JSONDecodeError as e:
                if self.fail_on_invalid:
                    raise ValueError(f"Invalid JSON: {json_str}") from e


json_parser = JsonParseSegment(fail_on_invalid=False)
json_source = io.echo(data='{"a":1}|{"b":2}', delimiter="|")
pipeline = json_source | json_parser | io.Print()
list(pipeline())
```

#### Function-based segments

```python
from talkpipe.pipe.core import segment, field_segment


@segment
def uppercase_segment(items):
    for item in items:
        yield str(item).upper()


@segment()
def filter_by_field(items, field: str, value: str):
    for item in items:
        if isinstance(item, dict) and item.get(field) == value:
            yield item


@field_segment()
def extract_domain(email: str):
    return email.split("@", 1)[1] if "@" in email else None


uppercase = uppercase_segment()
active_users = filter_by_field(field="status", value="active")
get_domain = extract_domain(field="email", set_as="domain")
```

#### Patterns: errors and state

**Resilient per-item processing** — catch only what you intend to handle; either yield a fallback or skip and log.

```python
from logging import getLogger

from talkpipe.pipe.core import segment

logger = getLogger(__name__)


@segment()
def safe_process(items, default=None):
    for item in items:
        try:
            yield expensive_step(item)
        except Exception as e:
            if default is not None:
                yield default
            else:
                logger.warning("skip item after error: %s", e)
```

**Stateful logic** — when you need instance state across items (windows, running totals), a small `AbstractSegment` subclass is often clearer than closing over mutable globals.

```python
from typing import Any, Iterable, Iterator, List

from talkpipe.pipe.core import AbstractSegment


class WindowSegment(AbstractSegment[Any, List[Any]]):
    """Emit sliding windows of `window_size` items."""

    def __init__(self, window_size: int, step_size: int = 1):
        super().__init__()
        self.window_size = window_size
        self.step_size = step_size

    def transform(self, input_iter: Iterable[Any]) -> Iterator[List[Any]]:
        window: list[Any] = []
        for item in input_iter:
            window.append(item)
            if len(window) == self.window_size:
                yield list(window)
                window = window[self.step_size :]
        if window:
            yield list(window)
```

---

## Registry, ChatterLang names, and entry points

### Why a registry exists

ChatterLang resolves segment and source names at compile time. The **hybrid registry** (`talkpipe.chatterlang.registry`) stores classes registered by decorators and, if a name is missing, loads **`talkpipe.segments`** / **`talkpipe.sources`** entry points so the defining module is imported (which runs the decorators). That gives you:

- **Fast startup** when you only use the pipe API and never touch unknown ChatterLang names.
- **Discoverability** for tools and IDEs that list `segment_registry.all` / `input_registry.all`.
- **Packaging** — third-party packages can expose components without forking TalkPipe.

### Registering with decorators

```python
import talkpipe.chatterlang.registry as registry
from talkpipe.pipe.core import AbstractSegment, AbstractSource


@registry.register_segment("customParser")
class CustomParserSegment(AbstractSegment):
    ...


@registry.register_source("apiData")
class APIDataSource(AbstractSource):
    ...
```

`register_segment` and `register_source` are also re-exported from the top-level `talkpipe` package; use whichever import style matches your project.

ChatterLang uses the names you pass to the decorators (multiple names are allowed in one decorator). Example script shape:

```chatterlang
INPUT FROM apiData[url="https://api.example.com/data"]
| customParser[format="json"]
| print
```

### Entry points for distributable components

Segments and sources are discovered through the **`talkpipe.segments`** and **`talkpipe.sources`** entry point groups. How you keep those aligned with your decorators depends on whether you are writing a third-party package or contributing to the TalkPipe repository itself.

#### For third-party plugin authors

In your **own** package, declare the same groups in your `pyproject.toml`, pointing each name at `module:name` — the **class or decorated function** your `@register_segment` / `@register_source` is attached to. For example, if you used the function-based decorator pattern the guide leads with, the target is the decorated function name:

```toml
[project.entry-points."talkpipe.segments"]
shout = "mytp.components:shout"          # decorated function

[project.entry-points."talkpipe.sources"]
greetings = "mytp.components:greetings"  # decorated function (source)
```

If you used the class-based pattern, point at the class name instead. This is all a distributable plugin needs — you do **not** need any TalkPipe repo tooling.

**Complete example.** A minimal installable plugin package, `mytp`, providing one segment and one source:

```
mytp/
├── pyproject.toml
└── src/
    └── mytp/
        ├── __init__.py
        └── components.py
```

`src/mytp/components.py`:

```python
from typing import Iterator, Any

from talkpipe import register_segment, register_source, segment, source


@register_segment("shout")
@segment()
def shout(items: Iterator[Any]) -> Iterator[str]:
    """Uppercase each item and append '!'."""
    for item in items:
        yield f"{str(item).upper()}!"


@register_source("greetings")
@source()
def greetings(count: int = 3) -> Iterator[str]:
    """Yield `count` greeting strings."""
    for i in range(count):
        yield f"HELLO {i}"
```

`pyproject.toml`:

```toml
[project]
name = "mytp"
version = "0.1.0"
dependencies = ["talkpipe>=1.5.0b1"]  # declare_category and declare_io need 1.5

[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project.entry-points."talkpipe.segments"]
shout = "mytp.components:shout"

[project.entry-points."talkpipe.sources"]
greetings = "mytp.components:greetings"
```

After `pip install -e .` from the `mytp` directory, both names resolve in a **fresh** process (no explicit import needed — the hybrid registry loads the entry point on first use):

```bash
chatterlang_script --script 'INPUT FROM greetings[count=2] | shout | print'
# HELLO 0!
# HELLO 1!
```

#### For TalkPipe repo contributors (this repository only)

When working inside the TalkPipe source checkout, after adding or renaming `@register_segment` / `@register_source` classes, regenerate `pyproject.toml` entry points with the repo-internal script (not shipped with the installed package):

`python .cursor/skills/update-entry-points/scripts/update_entry_points.py`

and then `uv sync --all-extras`, so that the installed package knows the new names
(from the project root; see [protocol.md](protocol.md)). That keeps **`talkpipe.segments`** and **`talkpipe.sources`** aligned with decorators so installs and lazy loading resolve the right modules.

### `talkpipe.plugins` (optional)

The `talkpipe.plugins` entry point group is separate from per-segment registration. Importing `talkpipe` runs `load_plugins()`, which loads each plugin entry point. Prefer pointing the entry point at a **module** so importing it runs your `@register_*` decorators; optionally define a module-level `initialize_plugin()` for extra setup. See [TalkPipe Plugin Manager](../api-reference/talkpipe-plugin-manager.md) for CLI (`talkpipe_plugins`) and configuration details.

**Example `pyproject.toml` snippet:**

```toml
[project.entry-points."talkpipe.plugins"]
network_plugin = "my_plugin.plugin"
```

**Example plugin module** (`my_plugin/plugin.py`):

```python
# plugin.py (module referenced by the `talkpipe.plugins` entry point)
try:
    # Normal plugin behavior: importing this module triggers decorator side effects
    # in sibling modules that register segments/sources.
    from my_plugin import components as _components  # noqa: F401
except ImportError:
    # Allows this file to run standalone (for docs/tests) without package layout.
    _components = None


def initialize_plugin() -> None:
    """Optional setup hook called by the plugin loader."""
    print("my_plugin initialized")


if __name__ == "__main__":
    initialize_plugin()
```

```python
# skip-extract
# setup.py alternative (legacy packaging)
from setuptools import setup

setup(
    name="my-talkpipe-plugin",
    entry_points={
        "talkpipe.plugins": [
            "network_plugin = my_plugin.plugin",
        ],
    },
)
```

### Manual registration

Rarely, you may register a class without decorators:

```python
from talkpipe.chatterlang import registry
from talkpipe.pipe.core import AbstractSegment, AbstractSource


class MySegment(AbstractSegment):
    def transform(self, input_iter):
        yield from input_iter


class MySource(AbstractSource):
    def generate(self):
        yield "example"


registry.segment_registry.register(MySegment, name="mySegment")
registry.input_registry.register(MySource, name="mySource")

names = sorted(registry.segment_registry.all.keys())
```

`HybridRegistry.all` returns a mapping of registered names to classes and may trigger loading of entry-point modules the first time you access it.

---

## What runs on import

`talkpipe/__init__.py` loads optional **`talkpipe.plugins`** entry points and re-exports `segment`, `source`, `register_segment`, and `register_source`. It does **not** import every built-in segment module up front.

Many built-in components live in subpackages (`talkpipe.pipe.basic`, `talkpipe.llm.chat`, …). Those modules register names when imported. ChatterLang compilation uses `HybridRegistry.get(name)`, which imports the module listed in **`talkpipe.segments`** / **`talkpipe.sources`** if the name is not yet registered. So a “minimal” `import talkpipe` stays light; pulling in a specific name pulls in its module.

---

## Implementation guidelines

### `AbstractSource`

- Implement `generate(self) -> Iterator[OutputType]` and **yield** items (do not return a big list unless you truly need batching).
- Manage resources with context managers or careful cleanup in `generate`.

### `AbstractSegment`

- Implement `transform(self, input_iter: Iterable[T]) -> Iterator[U]` and **yield** results.
- You may filter (fewer outputs), expand (more outputs), or change types between segments.

### Streaming and memory

Prefer streaming one item at a time:

```python
def transform(self, input_iter):
    for item in input_iter:
        yield self.process(item)
```

Avoid `all_items = list(input_iter)` unless the algorithm genuinely needs the full sequence.

### Errors

Let exceptions propagate when they represent programmer or data errors; catch and log only when you have a defined recovery path (skip item, substitute value, etc.).

### Types and compatibility

Annotate the item types of a decorated function (`Iterable[str]` in, `Iterator[int]` out): TalkPipe reads them as the component's declared input and output, which is what the type check, the reference and "what can come next" work from. For a class, or when the output depends on parameters such as `set_as`, add `@declare_io`; mark the content and metadata fields of any model you emit. See [Declared input and output types](types.md). A component that declares nothing still works and is simply unknown. Use generics (`AbstractSegment[Input, Output]`) when it helps readers and type checkers. Preserve backwards compatibility for public call signatures when possible; use `warnings.warn` for deprecations.

### What a component is for

A component says what kind of thing it does with `@declare_category`, so that tools can list it with others of its kind: the catalog, the generated reference and the ChatterLang Composer.

```python
from talkpipe import catalog, register_segment, segment
from talkpipe.pipe.category import declare_category


@register_segment("shout")
@declare_category("text", title="Make it loud", words="uppercase capitals")
@segment()
def shout(items):
    """Turn each text into capitals."""
    for item in items:
        yield item.upper()


print(catalog.signature_of("shout").category)  # text
print([s.name for s in catalog.segments() if s.category == "text"])
```

| Category | Listed under |
|---|---|
| `input` | Start with |
| `items` | Choose items and fields |
| `calculate` | Calculate |
| `model` | Ask a language model |
| `text` | Work on text |
| `convert` | Change the form of the data |
| `files` | Fetch files and pages |
| `output` | Show and save |
| `search` | Search documents |
| `flow` | Control the run |

- **One category each.** `title` is what a list for people calls the component, and `words` are more words to find it by, which is where its other uses go. Both are optional.
- **A category of your own** ("lab instruments") is accepted and gets its own heading after these. One that looks like a misspelling of these is logged as a warning.
- **Without the decorator**: `shout.__category__ = "text"`, or a dictionary with `category`, `title` and `words`, means the same. Use it in a plugin that must also run on TalkPipe 1.4 or earlier, which ignores it; the decorator is not there to import.
- **Declaring nothing** is fine: the Composer lists the component under *From your modules* or *Everything else*. The components that come with TalkPipe all declare one, which a test checks.
- **A subclass** is in the category of its base class, but does not inherit the title or the words.

### Segments that only set something up

Some segments do their work when the script is built and nothing with the items of a run: they define something another step uses, such as a tool for an agent, and pass their items on unchanged. Such a segment usually stands as a statement of its own ahead of the pipeline that uses it:

```
| defineTool[name="lookup", script="..."];
INPUT FROM echo[data="a question"] | useTheTool
```

A script that starts with a segment is normally fed its input, so a tool that runs scripts would ask for some: the Composer shows its input box, and its exports read standard input. `@declare_setup()` says that this statement asks for none:

```python
from talkpipe.chatterlang import register_segment
from talkpipe.pipe import segment
from talkpipe.pipe.category import declare_setup


@register_segment("defineTool")
@declare_setup()
@segment()
def defineTool(items, name: str, script: str):
    """Define a tool by name. Items pass through."""
    yield from items
```

It applies to a pipeline made only of such segments. Followed by other steps (`| defineTool[...] | lower`), the pipeline is one like any other. `catalog.is_setup("defineTool")` reports it. In a plugin that must also run on a talkpipe without the decorator, set `defineTool.__setup__ = True`, which means the same.

### Checks for outside services

A component that talks to an outside service (a model server, a database, an API) can be set up without a mistake in its parameters and still not work: the server is somewhere else, the key is missing. Declare a **check** and a tool can find out before a pipeline runs. The [ChatterLang Composer](../api-reference/chatterlang-composer.md#running-and-serving) puts a yellow caution mark on such a step, runs the check when the mark is clicked, and shows a green tick or the reason it failed.

```python
import socket

from talkpipe import catalog, register_segment, segment
from talkpipe.pipe.check import CheckFailed, declare_check


def _check_server(params):
    try:
        socket.create_connection((params["host"], params["port"]), timeout=5).close()
    except OSError as e:
        raise CheckFailed(f"nothing answers at {params['host']}:{params['port']} ({e})")
    return f"{params['host']}:{params['port']} answered"


@register_segment("askServer")
@declare_check(_check_server, depends_on=("host", "port"))
@segment()
def askServer(items, host: str = "localhost", port: int = 9, greeting: str = "hi"):
    """Send each item to the server."""
    yield from items


print(catalog.check_params("askServer"))  # ('host', 'port')
result = catalog.check_step('askServer[host="localhost", port=9]')
print(result.ok, result.message)
```

- The check function receives the parameters the component would run with (the given ones over its defaults) and nothing is constructed. It returns when the service works, optionally with a sentence saying what answered, and raises when it does not: `CheckFailed` with a reason a user can act on, or whatever the failed call raised. For a parameter left unset that the component reads from the configuration, the check reads the configuration too.
- `depends_on` names the parameters the result depends on. A tool keeps a passed check while those keep their values, so changing `greeting` above does not make the step untested again. Leave it out when every parameter matters.
- `@declare_check` goes above `@segment` / `@source` or on a class, like `@declare_io`, and a subclass inherits it.
- Keep the check small and cheap: it may be run against a paid service. TalkPipe never runs one by itself. `catalog.check_component(name, **params)` runs it from Python, `catalog.check_step(text)` for a step written in ChatterLang (a `$key` is read from the configuration), and `catalog.check_params(name)` is `None` for a component that declares none.
- A component whose target arrives in the items (a URL in each item) has nothing to check ahead of time: declare nothing.

Unit-test a check offline, with the client it calls replaced by a fake.

### Asking the user and showing them things

A source or segment that wants a file chosen, an address typed or a gauge drawn does not open a dialog or print a bar itself. It calls `ask` or `show` (`talkpipe.pipe.interact`), and the *host* of the process decides how that looks: a typed answer and a line of text in a terminal, a dialog and a display on the Dashboard in the [ChatterLang Composer](../api-reference/chatterlang-composer.md#what-a-run-asks-and-shows). The component is the same everywhere.

```python
from talkpipe import register_segment, segment
from talkpipe.pipe import interact
from talkpipe.pipe.interact import declare_interaction, show


@register_segment("thermometer")
@declare_interaction("shows")
@segment()
def thermometer(items, title: str = "Temperature"):
    """Show each number on a gauge and pass it on."""
    for item in items:
        show(title, "gauge", value=item, low=-20, high=50)
        yield item


class Recorder(interact.InteractionHost):
    """A host for this example: it keeps what it is shown."""

    def __init__(self):
        self.shown = []

    def show(self, update):
        self.shown.append((update.key, update.widget, update.props["value"]))


recorder = Recorder()
interact.set_host(recorder)
print(list(thermometer()([18, 21])))  # [18, 21]
print(recorder.shown)  # [('Temperature', 'gauge', 18), ('Temperature', 'gauge', 21)]
interact.set_host(None)
```

- **`show(key, widget, **props)`** creates the display `key`, or updates it. It never waits and never fails the pipeline. The widgets that come with TalkPipe are `gauge` (`value`, `low`, `high`), `progress` (`done`, `total`), `value`, `text`, `table` (`columns` once, then `add`: a list of rows to append) and `image` (`path`, or base64 `data`).
- **`ask(widget, key=None, default=None, **props)`** returns the answer. The widgets are `open_file`, `save_file`, `directory`, `text` (`format="url"` for a web address), `choice` (`options`: a list, or a comma-separated string as `askChoice` takes) and `confirm`; all take a `label`. A user who declines (Cancel, Ctrl+D) raises `InteractionCancelled`: catch it and end the stream.
- **Who answers.** In order: the configuration key named by `key` when it is set (`TALKPIPE_<key>` or `~/.talkpipe.toml`), which is how a run nobody attends is given its answers; the user; `default` when nobody is there to ask (no terminal). With none of the three, `ask` raises `NoOneToAsk`, naming the key. Give an asking component `key` and `default` parameters and pass them through, as `askFile` does.
- **From a command line** everything goes to standard error, so standard output stays the pipeline's. Questions are typed lines (a path completes with Tab, a choice is a numbered list). A gauge or a progress count is redrawn on one line of a terminal and left out when the output is redirected; tables, text and values are printed.
- **`@declare_interaction("asks" | "shows")`** goes above `@segment` / `@source` or on a class, like `@declare_io`. The catalog reports it (`catalog.signature_of(name).interacts`), so a tool knows before a run that the workflow will ask for something. A component that both asks and shows declares `"asks"`, since that is what a tool must know before a run; any other word is a `ValueError`.
- **The components that come with TalkPipe**: the sources `askFile`, `askUrl`, `askText` and `askChoice`, and the segments `showGauge`, `showProgress`, `showTable`, `showImage` and `saveAs`, in `talkpipe.pipe.interactive` for the Pipe API (`from talkpipe.pipe.interactive import askFile, showGauge`; `talkpipe.pipe.interact`, without the "ive", holds `ask`, `show` and the hosts). `prompt` asks its lines the same way when something other than a terminal hosts the run.

A new kind of widget is declared once, with the text form every host can fall back on, in the module of the component that uses it:

```python
from datetime import date

from talkpipe.pipe import interact

interact.register_widget(
    "date",
    kind="ask",
    to_text=lambda props: f"{props['label']} (YYYY-MM-DD): ",
    parse=date.fromisoformat,
)
print(interact.widget_of("date").to_text({"label": "Due"}))  # Due (YYYY-MM-DD):
```

`parse` raises `ValueError` for an answer that will not do, and the question is put again. In a terminal that is all there is to it. A display is declared the same way with `kind="show"`: `to_text` is given the properties passed to `show` with `title` added, and `live=True` redraws it in place on one line of a terminal, as a gauge is. The Composer shows a widget it does not know in this text form; a Composer plugin can draw it better with [`composer.add_widget`](../api-reference/chatterlang-composer.md#what-a-plugin-can-do).

A new *host* (a notebook, a web page) is a subclass of `InteractionHost` with `ask(request)`, which waits and returns the answer or raises `InteractionCancelled`, and `show(update)`, which must not wait. A host with nobody to answer sets `can_ask = False` instead of writing `ask`: each question is then answered by its key or its default. A request has the `widget` asked for and its `props` (`label`, `default` when there is one, `options` for a choice, …); an update has the display's `key`, its `widget` and its `props`. The program that runs the pipeline installs it with `interact.set_host(host)`. Without one, a process started by the Composer finds the Composer through `TALKPIPE_INTERACT` in its environment, and any other uses the terminal.

Unit-test an interactive component offline with a host like the `Recorder` above, given an `ask` that answers from a list:

```python
from talkpipe.pipe import interact
from talkpipe.pipe.interactive import askChoice


class Answers(interact.InteractionHost):
    """Answers each question with the next of a list."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def ask(self, request):
        self.asked.append(request.props["label"])
        return self.answers.pop(0)

    def show(self, update):
        pass


interact.set_host(Answers("loud"))
print(list(askChoice(options="plain,loud", label="Style")()))  # ['loud']
interact.set_host(None)
```

### Testing

Unit-test `transform`/`generate` with small iterables. For integration tests, build a short pipeline with `compile(...)` or the pipe API and assert on `list(pipeline())`.

```python
import unittest

from talkpipe.pipe.core import AbstractSegment


class DoubleSegment(AbstractSegment):
    def __init__(self, fail_on_error=False):
        super().__init__()
        self.fail_on_error = fail_on_error

    def transform(self, input_iter):
        for item in input_iter:
            if self.fail_on_error and item == "invalid_input":
                raise ValueError("invalid")
            yield item * 2


class TestDoubleSegment(unittest.TestCase):
    def test_basic(self):
        seg = DoubleSegment()
        self.assertEqual(list(seg.transform([1, 2, 3])), [2, 4, 6])

    def test_empty(self):
        seg = DoubleSegment()
        self.assertEqual(list(seg.transform([])), [])

    def test_error(self):
        seg = DoubleSegment(fail_on_error=True)
        with self.assertRaises(ValueError):
            list(seg.transform(["invalid_input"]))
```

---

Last reviewed: 2026-11-11
