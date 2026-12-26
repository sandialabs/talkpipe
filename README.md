<center><img src="docs/TalkPipe.png" width=500></center>

[![PyPI version](https://img.shields.io/pypi/v/talkpipe.svg)](https://pypi.org/project/talkpipe/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![CI](https://github.com/sandialabs/talkpipe/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/sandialabs/talkpipe/actions/workflows/ci-cd.yml)
[![codecov](https://codecov.io/gh/sandialabs/talkpipe/graph/badge.svg)](https://codecov.io/gh/sandialabs/talkpipe)

**Build AI workflows you can see, check and ship.**

"Read these reports, have a model score every passage, keep the risky ones, and index everything for search." In TalkPipe that is a **pipeline**: a chain of small steps, each taking items from the one before and handing its results to the next. Build it whichever way suits you:

- **Draw it** in the **ChatterLang Composer**, a desktop app: open your data, add steps and see the items at each one, keep the steps that work as steps of your own, and take the result away as a Python function (or a script, or a command) for your application.
- **Write it** as a short **ChatterLang** script, the text form the Composer shows as you draw.
- **Code it** in **Python**, chaining the same steps with `|`.

All three are the same pipeline. A script runs from the command line, from Python or Jupyter, or behind a web API, and because pipelines stream, a million documents flow through without being loaded into memory.

**Every step says what it takes and what it gives.** `readFile` takes file paths and emits records with `content`, `source` and `title`; `llmScore` emits a score and an explanation, or adds them to the record it was given. TalkPipe uses these declared types to show **what can come next** while you build, and to point out a step that cannot work **before anything runs**, with the line and column of the mistake. That works the same whether you are dragging steps onto a canvas or an AI agent is assembling the pipeline for you.

<center><img src="docs/api-reference/images/chatterlang-composer.png" width=900 alt="ChatterLang Composer: a table is opened, filtered and averaged by three cards on a canvas, each saying how many items left it, with the items after the selected step underneath and an offer to keep the two steps as one"></center>

*The Composer: a table of test results is opened, filtered and averaged. Each card says how many items left it and the items themselves are underneath. Steps that work are kept as one step of your own, and the whole leaves the Composer as a Python function.*

**Who it's for:** engineers, researchers and analysts who want AI pipelines (RAG, batch scoring, document and web ingestion, agents, automation) that they can read, rerun and hand to someone else, without giving up ordinary Python when they need it. **[Why TalkPipe](docs/why-talkpipe.md)** makes the case, and says when not to use it. TalkPipe stays close to code and scripts; the Composer is a way into them, not a replacement.

This README is an overview. The **[documentation map](#documentation)** below and the [documentation hub](docs/README.md) go deeper.

## Try It in a Minute

No LLM, API key, or server needed (Python 3.11+; while the type check shown below is in pre-release, use `pip install --pre talkpipe`):

```bash
pip install talkpipe
chatterlang_script --script 'INPUT FROM echo[data="3,1,2"] | cast[cast_type="int"] | scale[multiplier=10] | print'
```

```
30
10
20
```

That one line is a complete **pipeline** written in ChatterLang: a **source** (`echo`, which starts the stream, here with three items) followed by **segments** (`cast`, `scale`, `print`), each of which transforms the items flowing past and hands them to the next through `|`. Every TalkPipe feature (LLM calls, document loading, vector search) is another source or segment you drop into the same chain.

Now leave out the `cast`:

```bash
chatterlang_script --script 'INPUT FROM echo[data="3,1,2"] | scale[multiplier=10] | print'
```

Before anything runs, TalkPipe warns: `line 1, column 33: scale needs int | float in the incoming item, but receives str. Convert it first, e.g. cast[cast_type="int"].` By default it then runs anyway, and you get `3333333333`: Python "multiplied" the text by repeating it ten times. Add `TALKPIPE_type_check=error` in front of the command and it stops at the warning instead. That is the type check at work.

To design pipelines by drag and drop instead, install the Composer, open your data or one of its examples, and export the workflow as code when it does what you want:

```bash
pip install "talkpipe[composer]"   # while the Composer is in pre-release: pip install --pre "talkpipe[composer]"
chatterlang_composer
```

The **[Quick Start](#quick-start)** below runs pipelines from Python and adds an LLM; **[Getting started](docs/quickstart.md)** is the step-by-step version.

## Pipelines That Know Their Types

Every built-in source and segment declares the kind of item it accepts and the kind it emits, down to the fields of a record and which of them is the main content. A segment you write declares itself from its type annotations. From those declarations TalkPipe can:

- **Catch mistakes before anything runs.** Piping text into `scale`, reading a field the items cannot have, or adding a field to a plain string is reported when the pipeline is put together, at its line and column, instead of minutes into a run. By default it is a warning; set `type_check = "error"` to make it stop the build.
- **Show what fits next.** The Composer marks every component green (fits), amber (may fit) or red (does not fit) for the step you select, and fills in the parameters that make it fit, such as which field to read.
- **Take the guesswork out of the next step, for agents and people alike.** Nobody has to learn every component to know what could come next: `talkpipe.catalog` answers that in code, the same way the Composer does on screen. It says what a component takes and emits (`signature_of`), what a pipeline so far produces (`emitted_type`), and which segments can follow it, with the parameters to use (`can_follow`). An agent can grow a pipeline one valid step at a time, then compile it with the type check set to error to confirm it before running anything.

```python
from talkpipe import catalog

upstream = 'INPUT FROM echo[data="report.pdf"] | readFile'
candidates = catalog.can_follow(upstream, include_unknown=False)
chosen = [c for c in candidates if c.name in ("llmPrompt", "llmScore", "splitText")]
print(catalog.describe_candidates(chosen))
```

```
llmPrompt[field="content"] -> str
llmScore[field="content"] -> Score {explanation: str, score: int}  [also needs system_prompt]
splitText[field="content"] -> str  [also needs criteria]
```

Each candidate comes with the parameters that make it fit (`field="content"`, the record's main text), any it still needs from you, and what the pipeline would emit with it added; segments that cannot take a `readFile` record, such as `scale`, are not offered.

Declaring types is optional: a component that declares nothing is simply not checked, and nothing about how pipelines run changes. See **[Declared input and output types](docs/architecture/types.md)**.

## What Can You Do With TalkPipe?

- **Chat with LLMs** - Create multi-turn conversations with OpenAI, Ollama, or Anthropic models in just a few lines of code
- **Process Documents** - Extract text from PDFs and Word files, analyze research papers, score content relevance
- **Build RAG Pipelines** - Create end-to-end Retrieval-Augmented Generation workflows with vector databases
- **Search Your Data** - Full-text search on SQLite (built in) and vector search on LanceDB
- **Analyze Web Content** - Download web pages (respecting robots.txt), extract readable text, and summarize
- **Build Data Pipelines** - Chain together data transformations, filtering, and analysis with Unix-like simplicity
- **Ask and Show** - Have a pipeline ask for a file, a web address, some text or a choice (`askFile`, `askUrl`, `askText`, `askChoice`) and show a gauge, a progress bar, a table or an image as items pass (`showGauge`, `showProgress`, `showTable`, `showImage`): dialogs and a Dashboard in the Composer, typed lines and text in a terminal — see [What a run asks and shows](docs/api-reference/chatterlang-composer.md#what-a-run-asks-and-shows)
- **Deploy Anywhere** - Run in Jupyter notebooks, as Docker containers, as web APIs, or as standalone Python applications

## How TalkPipe Is Organized

<center><img src="docs/talkpipe_architecture.svg" width=820 alt="TalkPipe's three layers (ready-made pipelines, AI and data building blocks, and the foundation of the Pipe API, ChatterLang, declared item types, and forks, loops and variables) with applications beside them, drawing on any of the three: the Composer, chatterlang_script, chatterlang_serve, makevectordatabase, serverag, and your own Python or Jupyter code"></center>

TalkPipe has three layers, from complete workflows down to the core. An application, whether you build it in the Composer, run it with `chatterlang_script`, or write it in your own Python, can draw on any of them, and one pipeline often uses all three:

- **Ready-made pipelines** — complete workflows in one step: RAG answers (`ragToText`, `ragToBinaryAnswer`, `ragToScore`) and building a vector database (`makeVectorDatabase`).
- **AI and data building blocks** — the sources and segments: LLM prompts, embeddings, vector and full-text search, and file, web and data handling, all in one style of component.
- **Foundation** — one model of a pipeline in two languages: the Pipe API (Python, chaining with `|`) and ChatterLang (text), with the declared item types and the forks, loops and variables both share. **Sources** produce items, **segments** transform them, and sinks are segments such as `print` that write items somewhere. One word does double duty: a pipeline *source* starts a pipeline, while the `source="ollama"` *parameter* on LLM segments names the model provider.

**Applications** sit beside the layers rather than on top of them: the Composer for building by drag and drop, `chatterlang_script` and `chatterlang_serve` for running a script from the command line or behind a web API, `makevectordatabase` and `serverag` for a searchable index and a question-answering server in two commands, and your own Python or Jupyter code.

For the full story, see **[Architecture](docs/architecture/)**.

### Key Applications

Entry points for different usage scenarios, from interactive development to production deployment:

- **[chatterlang_composer](docs/api-reference/chatterlang-composer.md)**
  A desktop application for building pipelines by drag and drop: the component list marks what fits after the selected step (from each component's declared input and output types), a form edits parameters, forks, loops and variables are drawn on the canvas, and examples and recipes give a starting point. Run shows the items at every step; Export then hands it to your application as a ChatterLang script, Python code, a shell command or a compose service. The ChatterLang script is always shown, so it doubles as a way to learn the language. Install it with `pip install "talkpipe[composer]"`, or with every provider as `"talkpipe[all]"`.

- **[chatterlang_script](docs/api-reference/chatterlang-script.md)**
  Runs ChatterLang scripts from files or directly from the command line, for batch processing and automation.

- **[chatterlang_serve](docs/api-reference/chatterlang-server.md)**
  Exposes ChatterLang pipelines as REST APIs or web forms, so workflows can be deployed as web services or user-facing endpoints.

- **[makevectordatabase & serverag](docs/guides/makevectordatabase-and-serverag.md)**
  Create vector databases from documents and run RAG web servers in two commands—no scripts required.

- **[chatterlang_reference_browser & chatterlang_reference_generator](docs/api-reference/talkpipe-ref.md)**
  Browse installed ChatterLang sources and segments interactively, or generate reference documentation for all of them in HTML and text formats. Both say what each one requires and emits.

- **[talkpipe_plugins](docs/api-reference/talkpipe-plugin-manager.md)**
  View and manage plugins. TalkPipe's plugin system lets developers register their own sources and segments, so the ecosystem can grow through community contributions and domain-specific extensions.

- **[chatterlang_workbench](docs/api-reference/chatterlang-workbench.md)** *(deprecated; use chatterlang_composer)*
  The browser-based script editor, deprecated in favour of the Composer and to be removed in a future release.

- **[Container images](docs/guides/container-images.md)**
  Pull release images from GitHub Container Registry (multi-platform on each GitHub release).

- **Applications built on TalkPipe**
  Install them as standalone commands with [uv](https://docs.astral.sh/uv/getting-started/installation/), each into its own environment:

  | Application | Install | Run |
  |---|---|---|
  | [TalkPipe Vault](https://github.com/sandialabs/talkpipe-vault) — chat with your own documents | `uv tool install talkpipe-vault` | `vault-server` |
  | [TalkPipe Writing Assistant](https://github.com/sandialabs/talkpipe-writing-assistant) — multi-user writing assistant | `uv tool install talkpipe-writing-assistant` | `writing-assistant` |
  | ChatterLang Composer and the other TalkPipe commands | `uv tool install "talkpipe[all]"` | `chatterlang_composer` |

  `uv tool upgrade <package>` upgrades one, `uv tool uninstall <package>` removes it, and `uv tool update-shell` puts the commands on your `PATH` if they are not found. For a pre-release, add `--prerelease allow` to the install; to go back to the latest release afterwards, reinstall with `--reinstall` (`uv tool install --upgrade` never moves a package backwards).

## Quick Start

**Requirements:** Python 3.11 or newer (3.11 to 3.15 are the versions tested in CI). Check yours with `python3 --version` before installing.

> **Windows on ARM** (a Snapdragon PC, for example): use the Intel (x64) build of
> Python, which Windows runs in emulation. LanceDB, which TalkPipe needs, has no
> build for Windows on ARM, so an ARM Python cannot install it. With uv:
> `uv python install cpython-3.13-windows-x86_64`, then add
> `--python cpython-3.13-windows-x86_64` to `uv tool install`, `uv venv` or
> `uv sync`.

### Install

```bash
pip install talkpipe
```

That one package is the whole core: the ChatterLang language and the Pipe API, the built-in sources and segments, and the command-line applications — `chatterlang_script` to run a script, `chatterlang_serve` to put one behind a web form and API, `makevectordatabase` and `serverag` for document search and question answering (these two need an LLM provider), the `chatterlang_reference_browser` and `chatterlang_reference_generator` component references, and `talkpipe_plugins`. Everything in the hello world below works with it.

LLM providers, in-process embeddings, PDF, image and Excel support, and the Composer are optional extras. To get all of them at once:

```bash
pip install "talkpipe[all]"
```

The Composer's desktop toolkit (Qt) is a few hundred megabytes. For a server, a container or an application built on TalkPipe, `talkpipe[libraries]` installs everything but the Composer.

Quote the brackets: in zsh an unquoted `[...]` is a glob. Each extra can also be installed on its own (`talkpipe[ollama]`, `talkpipe[composer]`, …).

> **The Composer, the type check and `talkpipe.catalog` are in pre-release.** Until their first final release, a plain `pip install` gets the previous release, which has none of them (and no `composer` or `libraries` extra). Add `--pre` to every `pip install` in this README (`pip install --pre "talkpipe[all]"`) and `--prerelease allow` to `uv tool install`.

### Just trying it out? Install the commands with uv

If you want to play with TalkPipe from the command line without creating or activating a virtual environment, install it as a [uv](https://docs.astral.sh/uv/getting-started/installation/) tool. uv puts TalkPipe in an environment of its own and its commands on your `PATH`, so nothing touches your system Python or your projects, and one command removes it all again:

```bash
uv tool install "talkpipe[all]"   # talkpipe[libraries] for the commands without the Composer
```

Then every command in this README works from any directory: `chatterlang_script`, `chatterlang_serve`, `chatterlang_composer` and the rest. `uv tool upgrade talkpipe` updates it and `uv tool uninstall talkpipe` removes it; if the commands are not found, `uv tool update-shell` adds uv's tool directory to your `PATH`. For a pre-release (the Composer is in pre-release until its first final release), add `--prerelease allow` to the install.

A tool install is for the commands. To `import talkpipe` in your own Python code or notebook, `pip install` it into that project's environment instead.

### Hello world: one line each, nothing to configure

These need only the base install: no LLM, API key, server, or configuration file.

A ChatterLang pipeline from the shell, which prints `hello` and `world`:

```bash
chatterlang_script --script 'INPUT FROM echo[data="hello,world"] | print'
```

The same pipeline in Python, with the Pipe API:

```bash
python -c "from talkpipe.pipe import io; list((io.echo(data='hello,world') | io.Print())())"
```

A two-turn chat, fed from standard input one line per message:

```bash
printf 'Hello, my name is Alice.\nWhat is my name?\n' | chatterlang_script --stdin --script '| llmPrompt[model="Dr. Eliza", source="eliza", multi_turn=True] | print'
```

```
I am Dr. Eliza. Hi there. What question keeps returning for you?
Earlier you said your name is Alice. Is that still how you introduce yourself?
```

`source="eliza"` is **not** an LLM: it is a small scripted stand-in, built in, for trying out chat pipelines (and multi-turn memory) before you have a model. A script that starts with `|` has no source of its own, so `--stdin` feeds it standard input; a script that starts with `INPUT FROM <source>` supplies its own items.

### Add an LLM

TalkPipe is provider-neutral: it works with Ollama (local or remote), OpenAI, and Anthropic for chat, and with Ollama, OpenAI, and model2vec (in-process, no server) for embeddings. `talkpipe[all]` (and the uv tool install above) includes all of them; otherwise install just the provider(s) you need:

```bash
pip install "talkpipe[openai]"    # OpenAI
pip install "talkpipe[ollama]"    # Ollama
pip install "talkpipe[anthropic]" # Anthropic Claude
pip install "talkpipe[model2vec]" # In-process static embeddings
```

What each provider needs before its examples run:

- **OpenAI / Anthropic:** an API key in the environment (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`). The providers' own SDKs read it; it does not go in `~/.talkpipe.toml`.
- **Ollama on this machine:** Ollama running (a separate application: https://ollama.com/download), with the model pulled (`ollama pull llama3.2`).
- **Ollama on another machine:** also set `TALKPIPE_OLLAMA_SERVER_URL`, e.g. `export TALKPIPE_OLLAMA_SERVER_URL="http://<ollama host ip>:11434"` (a bare host/IP with no scheme or port, like `"myollamahost"`, also works). The model must be pulled **on that server** — run `ollama pull llama3.2` there, or `OLLAMA_HOST=http://<ollama host ip>:11434 ollama pull llama3.2` from your machine.

Then it is still one line:

```bash
chatterlang_script --script 'INPUT FROM echo[data="Write a haiku about pipes"] | llmPrompt[model="llama3.2", source="ollama"] | print'
```

With OpenAI, use `model="gpt-4o-mini", source="openai"`; with Anthropic, `model="claude-haiku-4-5", source="anthropic"`.

> **Any provider works in any example.** The examples in this README mostly show `source="ollama"`, but that is just a per-segment parameter: swap in `source="openai"` or `source="anthropic"` (with a matching `model`) on any LLM segment — the RAG helpers take the same choice as `embedding_source`/`completion_source`. Different segments in one pipeline can even use different providers. To stop repeating `model` and `source`, set defaults in `~/.talkpipe.toml`; see **[LLM providers](docs/guides/model-and-source-configuration.md#llm-providers)** and **[Configuration](docs/architecture/configuration.md)** (which also covers `$key` substitution in scripts).

### From Python

A compiled script becomes an ordinary Python function:

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

script = '| print | llmPrompt[model="llama3.2", source="ollama", multi_turn=True] | print'
chat = compiler.compile(script).as_function(single_in=True, single_out=True)

response = chat("Hello! My name is Alice.")
response = chat("What's my name?")  # Will remember context
```

- **`.as_function()`** turns a compiled pipeline into a function. Pipelines work on *streams*, so by default that function takes an iterable of items and returns a list of results.
- **`single_in=True`** means "the argument is one item" (without it, a string argument would be treated as a stream of characters); **`single_out=True`** means "return the one result itself rather than a one-element list" (it raises if the pipeline produced any other number of results). Leave both off when you pass a list and want a list back.
- `from talkpipe.chatterlang import compile` is equivalent to the `compiler.compile(...)` style above; both work throughout the docs. To try this without a model, use `model="Dr. Eliza", source="eliza"`.

### RAG at a glance

Index a list of strings, then ask questions against that vector store (expand with options in [Example 5](#example-5-rag-pipeline-with-vector-database)). `tmp://my_kb` is an in-process store that lives only as long as the interpreter — both halves below must run in the same process; use a directory path (as [Example 5](#example-5-rag-pipeline-with-vector-database) does) to keep the index. `toDict[field_list="_:text"]` wraps each incoming string as `{"text": <the string>}`, the dictionary shape the RAG segments expect — in a `field_list`, `_` means "the whole item" and `a:b` means "read `a`, store it as `b`":

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

docs = [
    "TalkPipe is a Python toolkit for building AI pipelines.",
    "TalkPipe pipelines are written in Python or in ChatterLang.",
]
indexer = compiler.compile(
    '| toDict[field_list="_:text"] | makeVectorDatabase[path="tmp://my_kb", embedding_model="nomic-embed-text", embedding_source="ollama", embedding_field="text", overwrite=True]'
).as_function(single_in=False)
indexer(docs)

rag = compiler.compile(
    '| toDict[field_list="_:text"] | ragToText[path="tmp://my_kb", embedding_model="nomic-embed-text", embedding_source="ollama", completion_model="llama3.2", completion_source="ollama", content_field="text", limit=3] | print'
).as_function(single_in=True)
rag("What is TalkPipe?")
```

It prints the model's answer, along the lines of `TalkPipe is a Python toolkit for building AI pipelines.` (wording varies by model). If you see `No relevant information found.` instead, the pipeline ran but the model judged that the retrieved text does not answer the question — that reply is what `ragToText`'s default prompt asks for in that case.

> **No Ollama server?** Swap `embedding_source="model2vec"` and `embedding_model="minishlab/potion-base-8M"` for offline embeddings (included in `talkpipe[all]`). The first run downloads that model from Hugging Face (a few files, tens of MB); after that it's cached and needs no network — see [Precache for offline use](docs/guides/model2vec-embeddings.md#precache-for-offline-use) to pre-download for air-gapped environments. The `ragToText` completion step still needs a chat provider: set `completion_source="openai"` or `completion_source="anthropic"` with a matching `completion_model`. (OpenAI embeddings work too: `embedding_source="openai"`, `embedding_model="text-embedding-3-small"`.) See the [model2vec guide](docs/guides/model2vec-embeddings.md).

> **Indexing a large collection inside a container?** Give the container VM enough memory first — see [Memory for large indexing jobs](docs/guides/container-images.md#memory-for-large-indexing-jobs).

# Core Components

At the center is one language, ChatterLang. You can write it as text, write it as Python (the Pipe API), or draw it (the Composer), and move between the three as you go: the Composer shows the ChatterLang for what you draw, a ChatterLang script compiles to Pipe API objects, and a segment written in Python is available in all three.

## 1. ChatterLang: the core of TalkPipe

**ChatterLang is what everything else in TalkPipe is built around.** Every TalkPipe pipeline can be written as a ChatterLang script: the Composer draws one and exports one, `chatterlang_script` runs one, `chatterlang_serve` serves one, and the Pipe API is the same language written as Python objects. The declared types are checked against a script, and `talkpipe.catalog` answers questions about one. Learn the language and every other part of TalkPipe is a different way of working with it.

ChatterLang is an *external DSL*: a small language of its own, kept in a string or a file, with a Unix-like syntax (a source, then segments joined with `|`). A script is short enough to read at a glance, to keep in a configuration file or a database, and to hand to someone else (or have an agent write). Run a script from the command line with `chatterlang_script --script '<script>'`, or compile it in Python with `compiler.compile('<script>')` as shown in the examples below:

```bash
chatterlang_script --script 'INPUT FROM echo[data="1,2,hello,3"] | cast[cast_type="int"] | print'
```

This prints `1`, `2`, and `3` on separate lines: `echo` splits its `data` on commas, and `cast` skips `hello`, which cannot be converted to an integer.

### Key ChatterLang Features

- **Variables**: Store intermediate results with `@variable_name`
- **Constants**: Define reusable values with `CONST name = "value"`
- **Loops**: Repeat operations with `LOOP n TIMES { ... }`
- **Forks**: Send each item down several branches at once with `fork(a, b)`
- **Multiple Pipelines**: Separate pipelines (and `CONST` definitions and `LOOP` blocks) with `;` — a newline alone does not end a statement, which is what lets one pipeline span several lines
- **Configuration values**: Read a setting or command-line value with `$name`
- **Type checking**: the compiler checks the whole script against the components' declared types before constructing anything, and reports a mismatch at its line and column

The language reference, starting with a one-page [language at a glance](docs/architecture/chatterlang.md#the-language-at-a-glance), is in [ChatterLang](docs/architecture/chatterlang.md).

## 2. The Pipe API (Internal DSL)

The Pipe API is the same language inside Python: the same sources and segments, chained with the `|` operator. It is an *internal DSL*, made of ordinary Python objects, and it is what a ChatterLang script compiles to, so the two mix freely:

<!-- doc-example: requires-ollama -->
```python
from talkpipe.pipe import io
from talkpipe.llm import chat

# Create a pipeline that prompts for input, gets an LLM response, and prints it
pipeline = io.Prompt() | chat.LLMPrompt(model="llama3.2", source="ollama") | io.Print()
pipeline = pipeline.as_function()
pipeline()  # Run the interactive pipeline (Ctrl+D to exit)
```

### Creating Custom Components

Add new functionality with simple decorators. Register the segment and it can be used from ChatterLang and the Composer as well:

```python
from collections.abc import Iterable, Iterator

from talkpipe.chatterlang import compiler, registry
from talkpipe.pipe import core, io


@registry.register_segment("uppercase")
@core.segment()
def uppercase(items: Iterable[str]) -> Iterator[str]:
    """Convert each item to uppercase"""
    for item in items:
        yield item.upper()


# In Python
pipeline = io.echo(data="hello,world") | uppercase() | io.Print()
result = pipeline.as_function(single_out=False)()

# In ChatterLang
script = 'INPUT FROM echo[data="hello,world"] | uppercase | print'
result = compiler.compile(script).as_function(single_out=False)()

# Output (twice):
# HELLO
# WORLD
# Returns: ['HELLO', 'WORLD']
```

The `@registry.register_segment()` decorator makes your component discoverable by ChatterLang's compiler, so scripts can use it alongside built-in segments, and the Composer lists it with the built-in ones. The annotations `Iterable[str]` and `Iterator[str]` are its declared types: TalkPipe now knows `uppercase` takes and emits text, so it offers it after steps that emit text and warns if numbers are piped into it. A segment without annotations works the same, it just is not checked. For a plugin of your own, see [Extending TalkPipe](docs/architecture/extending-talkpipe.md).

## 3. The ChatterLang Composer (drag and drop)

```bash
pip install "talkpipe[composer]"
chatterlang_composer
```

The Composer is where you work a pipeline out; your application is where it runs. Open your data, add steps from a list grouped by what they do, press **Run**, and look at the items before and after each one. When a few steps work together, **Keep as a Step…** makes them one step of your own: a small Python file that the next workflow, your own code or an AI agent can use as it is. When the whole does what you want, **Export…** gives you the workflow as code for that application: the ChatterLang script, a Python function, pipe-API Python, a shell command or a compose service, each with the lines that use it. If it is the entire answer, export it as a folder with a small window for other files, or let talkpipe serve it as a web page. **Paste Script** turns an existing one into a drawing.

[From a table to something you use](docs/guides/composer-from-data-to-code.md) explains the workflow and shows an example in pictures. See [ChatterLang Composer](docs/api-reference/chatterlang-composer.md) for a first pipeline, plugins and settings.

# Detailed Examples

## Example 1: Multi-Agent Debate

> **Reminder:** Examples 1–5 show `source="ollama"`, but any installed provider works in every one of them — swap the `source`/`model` parameters as described in the [Quick Start](#quick-start).

**Problem:** Run two LLM personas on one seed topic for several rounds. **Result:** Printed turns accumulated in `@conversation`.

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

script = """
CONST economist_prompt = "You are an economist. Reply in one sentence.";
CONST psychologist_prompt = "You are a child psychologist. Reply in one sentence.";

INPUT FROM echo[data="The US should give free puppies to all children."] 
    | @topic 
    | accum[variable=@conversation] 
    | print;

LOOP 3 TIMES {
    INPUT FROM @topic 
        | llmPrompt[system_prompt=economist_prompt, model="llama3.2", source="ollama"] 
        | @topic 
        | accum[variable=@conversation] 
        | print;
    
    INPUT FROM @topic 
        | llmPrompt[system_prompt=psychologist_prompt, model="llama3.2", source="ollama"] 
        | @topic 
        | accum[variable=@conversation] 
        | print;
};

INPUT FROM @conversation
"""

pipeline = compiler.compile(script).as_function()
debate = pipeline()  # Watch the debate unfold!
```

## Example 2: Document Stream Evaluation

**Problem:** Score a stream of JSONL rows with an LLM against a fixed rubric. **Result:** A pandas `DataFrame` with extracted scores per row.

<!-- doc-example: requires-ollama -->
```python
import pandas as pd
from talkpipe.chatterlang import compiler

# Sample document data
documents = [
    '{"title": "Dog", "description": "Dogs are loyal companions..."}',
    '{"title": "Cat", "description": "Cats are independent pets..."}',
    '{"title": "Wolf", "description": "Wolves are wild canines..."}'
]

script = """
CONST scorePrompt = "Rate 1-10 how related to dogs this is:";

| loadsJsonl 
| llmScore[system_prompt=scorePrompt, model="llama3.2", source="ollama", set_as="dog_relevance"] 
| setAs[field_list="dog_relevance.score:relevance_score"] 
| toDataFrame
"""

pipeline = compiler.compile(script).as_function(single_in=False, single_out=True)
df = pipeline(documents)
print(df)
# df now contains relevance scores for each document
```

## Example 3: Web Page Analysis

**Problem:** Fetch a page, strip boilerplate, summarize with an LLM. **Result:** Model output to stdout (here, three bullet points).

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

script = """
| downloadURL
| htmlToText
| llmPrompt[
    system_prompt="Summarize this article in 3 bullet points",
    model="llama3.2",
    source="ollama"
  ]
| print
"""

analyzer = compiler.compile(script).as_function(single_in=True)
analyzer("http://example.com/")
```

## Example 4: Content Evaluation Pipeline

**Problem:** Score each article on two axes, keep only strong matches. **Result:** Printed dicts for items whose best score exceeds a threshold.

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

# Sample article data
articles = [
    '{"title": "New LLM Model Released", "summary": "AI Company announces new LLM with improved reasoning"}',
    '{"title": "Smart Home IoT Devices", "summary": "Review of latest Arduino-based home automation"}',
    '{"title": "Cat Videos Go Viral", "summary": "Funny cats take over social media again"}',
    '{"title": "RAG Systems in Production", "summary": "How companies deploy retrieval-augmented generation"}',
]

script = """
# Define evaluation prompts
CONST ai_prompt = "Rate 0-10 how relevant this is to AI practitioners. Consider mentions of AI, ML, algorithms, or applications.";
CONST iot_prompt = "Rate 0-10 how relevant this is to IoT researchers. Consider hardware, sensors, or embedded systems.";

# Process articles
| loadsJsonl
| concat[fields="title,summary", set_as="full_text"]

# Score for AI relevance
| llmScore[system_prompt=ai_prompt, field="full_text", set_as="ai_eval", model="llama3.2", source="ollama"]
| setAs[field_list="ai_eval.score:ai_score,ai_eval.explanation:ai_reason"]

# Score for IoT relevance
| llmScore[system_prompt=iot_prompt, field="full_text", set_as="iot_eval", model="llama3.2", source="ollama"]
| setAs[field_list="iot_eval.score:iot_score,iot_eval.explanation:iot_reason"]

# Find highest score
| lambda[expression="max(item['ai_score'],item['iot_score'])", set_as="max_score"]

# Filter articles with score > 6
| gt[field="max_score", n=6]

# Format output
| toDict[field_list="title,ai_score,iot_score,max_score"]
| print
"""

evaluator = compiler.compile(script).as_function(single_in=False, single_out=False)
results = evaluator(articles)

# Output shows only relevant articles with their scores. Scores are assigned by the
# LLM, so they (and which rows survive the >6 filter) vary by model and run; with
# some models only one or two of the four articles may pass. Illustrative example:
# {'title': 'New LLM Model Released', 'ai_score': 9, 'iot_score': 2, 'max_score': 9}
# {'title': 'Smart Home IoT Devices', 'ai_score': 3, 'iot_score': 9, 'max_score': 9}
# {'title': 'RAG Systems in Production', 'ai_score': 8, 'iot_score': 2, 'max_score': 8}
```

## Example 5: RAG Pipeline with Vector Database

**Problem:** Embed texts into a local vector store, then answer questions with retrieval + completion. **Result:** String answers from `ragToText`, plus patterns for yes/no (`ragToBinaryAnswer`) and numeric scores (`ragToScore`).

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler

# Sample knowledge base documents
documents = [
    "TalkPipe is a Python toolkit for building AI workflows. It provides a Unix-like pipeline syntax for chaining data transformations and LLM operations.",
    "TalkPipe supports multiple LLM providers including OpenAI, Ollama, and Anthropic. You can switch between providers easily using configuration.",
    "With TalkPipe, you can build RAG systems, multi-agent debates, and document processing pipelines. It uses Python generators for memory-efficient streaming.",
    "TalkPipe offers two APIs: the Pipe API (internal DSL) for Python code and ChatterLang (external DSL) for concise script-based workflows.",
    "Deployment is flexible with TalkPipe - run in Jupyter notebooks, Docker containers, or as standalone applications. The chatterlang_serve tool creates web APIs from scripts."
]

# First, index your documents into a vector database
indexing_script = """
| toDict[field_list="_:text"]
| makeVectorDatabase[
    path="./my_knowledge_base",
    embedding_model="nomic-embed-text",
    embedding_source="ollama",
    embedding_field="text",
    overwrite=True
  ]
"""
indexer = compiler.compile(indexing_script).as_function(single_in=False)
indexer(documents)

# Now query the knowledge base with RAG
query_script = """
| toDict[field_list="_:text"]
| ragToText[
    path="./my_knowledge_base",
    embedding_model="nomic-embed-text",
    embedding_source="ollama",
    completion_model="llama3.2",
    completion_source="ollama",
    content_field="text",
    prompt_directive="Answer the question based on the background information provided.",
    limit=3
  ]
| print
"""

rag_pipeline = compiler.compile(query_script).as_function(single_in=True)
answer = rag_pipeline("What are the key benefits of using TalkPipe?")
# Returns an LLM-generated answer based on relevant document chunks

# For yes/no questions, use ragToBinaryAnswer:
binary_rag_script = """
| toDict[field_list="_:text"]
| ragToBinaryAnswer[
    path="./my_knowledge_base",
    embedding_model="nomic-embed-text",
    embedding_source="ollama",
    completion_model="llama3.2",
    completion_source="ollama",
    content_field="text"
]
| print
"""
binary_rag = compiler.compile(binary_rag_script).as_function(single_in=True)
result = binary_rag("Does TalkPipe support Docker?")
result = binary_rag("Does TalkPipe have a podcast about pipes?")

# For scored evaluations, use ragToScore:
score_rag_script = """
| toDict[field_list="_:text"]
| ragToScore[
    path="./my_knowledge_base",
    embedding_model="nomic-embed-text",
    embedding_source="ollama",
    completion_model="llama3.2",
    completion_source="ollama",
    prompt_directive="Answer the provided question on a scale of 1 to 5.",
    content_field="text"
  ]
| print
"""
score_rag = compiler.compile(score_rag_script).as_function(single_in=True)
score = score_rag("How flexible is talkpipe?")
score_rag("How well does this text describe pipe smoking?")
```

# Documentation

For comprehensive documentation and examples, see the **[docs/](docs/)** directory.

| Goal | Start here |
|------|------------|
| Install and first pipeline | [Getting started](docs/quickstart.md) |
| The case for working this way, and when not to | [Why TalkPipe](docs/why-talkpipe.md) |
| Build pipelines by drag and drop | [ChatterLang Composer](docs/api-reference/chatterlang-composer.md) |
| What components take and emit, the type check, and `talkpipe.catalog` for tools and agents | [Declared input and output types](docs/architecture/types.md) |
| Command-line tools | [API reference](docs/api-reference/) |
| List every source and segment, with parameters | Run `chatterlang_reference_browser` (interactive: `list`, `search <term>`, `show <name>`), or `chatterlang_reference_generator` for an HTML/text catalogue — see [reference tools](docs/api-reference/talkpipe-ref.md) |
| ChatterLang syntax (variables, loops, constants) | [ChatterLang](docs/architecture/chatterlang.md) |
| Read a folder of files, chunk it, and search it (SQLite full-text, LanceDB, RAG) | [Reading, chunking and searching documents](docs/guides/ingestion-and-search.md) |
| Choose or switch LLM providers and set defaults | [Model and source configuration](docs/guides/model-and-source-configuration.md) |
| Write your own source or segment | [Extending TalkPipe](docs/architecture/extending-talkpipe.md) |
| Walkthroughs | [Tutorials](docs/tutorials/) |
| Design and extending TalkPipe | [Architecture](docs/architecture/) |
| Official container images (GHCR, multi-arch releases) | [Container images](docs/guides/container-images.md) |
| Contributor glossary and conventions | [Developer handbook](docs/contributing/developer-handbook.md) |

# Architecture & Development

## Design Principles

- **One language at the core** — ChatterLang, as concise, portable scripts; the same language in pure Python (the Pipe API) for maximum flexibility and IDE support; and the Composer for drawing it by drag and drop.
- **Declared types** — components say what they take and emit, so mistakes surface when a pipeline is put together, and people and agents can ask what fits next.
- **Streaming architecture** — Python generators throughout: memory-efficient processing of large datasets, real-time results as data flows, natural integration with streaming sources.
- **Extensibility first** — Simple decorators (`@source`, `@segment`, `@field_segment`) for adding functionality; components are just Python functions, easy to test and debug; mix TalkPipe with any Python code or library.

## Project Structure

```
talkpipe/
├── app/          # Runnable applications (servers, CLIs)
├── chatterlang/  # ChatterLang parser, compiler, and components
├── data/         # Data manipulation and I/O components
├── llm/          # LLM and embedding integrations (Ollama, OpenAI, Anthropic, model2vec)
├── operations/   # Algorithms and data processing
├── pipe/         # Core pipeline infrastructure
├── pipelines/    # High-level pipeline components (RAG, vector DB)
├── search/       # Search engine integrations (SQLite full-text, Whoosh, LanceDB)
└── util/         # Utility functions and configuration
```

## Configuration

TalkPipe uses a flexible configuration system via `~/.talkpipe.toml` or environment variables. For LLM and embedding `model` / `source` defaults, see [Model and source configuration](docs/guides/model-and-source-configuration.md). The example below makes Ollama the default chat provider; `default_model_source = "openai"` or `"anthropic"` (with a matching `default_model_name`) works the same way.

```toml
# ~/.talkpipe.toml
default_model_name = "llama3.2"
default_model_source = "ollama"
smtp_server = "smtp.gmail.com"
smtp_port = 587
```

Environment variables use the `TALKPIPE_` prefix:
```bash
export TALKPIPE_email_password="your-password"
export OPENAI_API_KEY="sk-..."
```

Scripts can read any configured value with `$name`, just as a Python program can read `os.environ` — a ChatterLang script is a program and runs with your privileges, like a Jupyter notebook. See [Security and trust model](docs/architecture/security.md) before running scripts from others or exposing a TalkPipe server.

### Performance Optimization

`import talkpipe` is fast because the component registry imports a segment or source only when a script or the Pipe API first names it; only catalogue-wide operations (`.all`, the reference browser, `talkpipe_plugins --list`) load everything. Keep your own components cheap the same way — import heavy optional dependencies inside the function that needs them. See [lazy loading](docs/api-reference/lazy-loading.md) for details (the historical `TALKPIPE_LAZY_IMPORT` switch no longer changes behaviour).

## Development Guidelines

Contributor-focused glossary, naming conventions, parameter semantics, standard config keys, and segment/source reference notes live in the **[developer handbook](docs/contributing/developer-handbook.md)**.

### Naming Conventions
- **Classes**: `CamelCase` (e.g., `LLMPrompt`)
- **Decorated functions**: `camelCase` (e.g., `@segment def extractText`)
- **ChatterLang names**: `camelCase` (e.g., `llmPrompt`, `toDataFrame`)

### Creating Components

**Sources** generate data (see [Creating Custom Components](#creating-custom-components) above for **segments**, which transform data):

```python
from talkpipe.pipe import core, io

@core.source()
def fibonacci(n=10):
    a, b = 0, 1
    for _ in range(n):
        yield a
        a, b = b, a + b

# Use it in a pipeline
pipeline = fibonacci(n=5) | io.Print()
result = pipeline.as_function(single_out=False)()

# Output:
# 0
# 1
# 1
# 2
# 3
# Returns: [0, 1, 1, 2, 3]
```

**Field Segments** provide a convenient way to create 1:1 segments:
```python
from datetime import datetime
from talkpipe.pipe import core, io
from talkpipe.chatterlang import registry

@registry.register_segment("addTimestamp")
@core.field_segment()
def addTimestamp(item):
    # Handle a single item, not an iterable
    # The decorator handles set_as and field parameters automatically
    return datetime.now()

# Use it with dictionaries
data = [{'name': 'Alice'}, {'name': 'Bob'}]
pipeline = addTimestamp(set_as="timestamp") | io.Print()
    
result = pipeline.as_function(single_in=False, single_out=False)(data)

# Output (timestamps will vary):
# {'name': 'Alice', 'timestamp': datetime.datetime(2024, 1, 15, 10, 30, 45, 123456)}
# {'name': 'Bob', 'timestamp': datetime.datetime(2024, 1, 15, 10, 30, 45, 234567)}

# Now it's also available in ChatterLang:
# script = '| addTimestamp[set_as="timestamp"] | print'
```

### Best Practices

1. **Units with side effects should pass data through** - e.g., `writeFile` should yield items after writing
2. **Use descriptive parameter names** with underscores (e.g., `fail_on_error`, `set_as`)
3. **Handle errors gracefully** - use `fail_on_error` parameter pattern
4. **Document with docstrings** - they appear in generated documentation
5. **Test with both APIs** - ensure components work in both Python and ChatterLang

## Roadmap & Contributing

TalkPipe is under active development. Current priorities:

- **Enhanced LLM Support**: Additional providers, expanded guided generation
- **Data Connectors**: More database integrations, API clients, file formats
- **Workflow Features**: Conditional branching, enhanced error handling, retry logic
- **Performance**: Parallel processing optimization, enhanced lazy loading, better caching
- **Developer Tools**: Better debugging, testing utilities, IDE plugins
- **RAG & Search**: Advanced retrieval strategies, hybrid search, multi-modal embeddings

We welcome contributions! Whether it's new components, bug fixes, documentation, or examples, start with the development environment below and the [developer handbook](docs/contributing/developer-handbook.md).

### Development environment

The default branch, `stable`, is release-only: it points at the latest
release, so what you see on the repository's front page describes that
release. Development happens on `main`, which is where merge requests go and
where unreleased changes and their documentation accumulate — check it out
first:

```bash
git clone https://github.com/sandialabs/talkpipe.git
cd talkpipe && git checkout main
```

Local development uses [uv](https://docs.astral.sh/uv/) against the committed
`uv.lock`, so contributors share one reproducible set of versions (and Python
3.13, which `.python-version` names; `uv sync --python 3.14` uses another):

```bash
uv sync --all-extras
uv run pytest                      # tests that need a model or a server are skipped
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

**CI does not use the lockfile.** It installs with pip (`pip install -e
".[dev,all]"`) and resolves dependencies fresh, on purpose: that is what
someone running `pip install talkpipe` gets, so the build breaks when *they*
would break — a dependency problem the lockfile would hide is exactly what we
want CI to see.

Two consequences worth remembering:

- `uv.lock` is a development convenience. It pins nothing for users, and it is
  not a security control — the version floors in `pyproject.toml` are what
  actually protect an install. Fix a vulnerable dependency by raising its
  floor, not by refreshing the lock.
- The lock must still stay honest. CI runs `uv lock --check`, which installs
  nothing and fails only when `uv.lock` and `pyproject.toml` have drifted
  apart. If you change dependencies in `pyproject.toml`, run `uv lock` and
  commit the result.

**Code quality.** CI fails on any finding from `ruff check .`,
`ruff format --check .`, or `mypy` (the rule set and type-checking config
live in `pyproject.toml`), so run them before pushing —
`ruff check --fix . && ruff format .` fixes most findings. To run the same
checks on every commit, opt in once per clone with `uv run pre-commit
install`; `pre-commit run --all-files` reproduces the CI gate locally.

**Releasing.** The version comes from the git tag (`setuptools_scm`); the
tag conventions and the publish steps are in [RELEASING.md](RELEASING.md).

## Status

TalkPipe 1.0 is a stable release. From 1.0.0 onward we follow
[semantic versioning](https://semver.org/):

- **Public API.** Everything a program can reach without a leading
  underscore in the modules listed under *Public surface* in the
  [developer handbook](docs/contributing/developer-handbook.md#stability-and-deprecation-policy),
  every registered ChatterLang segment and source name and its parameters,
  the `talkpipe.plugins` / `talkpipe.sources` / `talkpipe.segments`
  entry-point groups, and the console scripts. Internals of `talkpipe.app`
  and anything underscored may change in any release.
- **Compatibility.** Minor releases (1.x) add features and keep the public
  API working. Anything scheduled for removal first emits a
  `DeprecationWarning` for at least one minor release and is removed no
  earlier than the next major release.
- **Supported Python:** 3.11 to 3.15, tested in CI on each.

TalkPipe is a programming language, and its security model is analogous to
Jupyter's: a script runs with the privileges of the user who runs it, so run
scripts you trust and protect the servers the way you would a notebook
server. Details in [Security and trust model](docs/architecture/security.md).

## License

TalkPipe is licensed under the Apache License 2.0. See LICENSE file for details.

---
Last reviewed: 2026-11-11
