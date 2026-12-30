<center><img src="docs/TalkPipe.png" width=500></center>

[![PyPI version](https://img.shields.io/pypi/v/talkpipe.svg)](https://pypi.org/project/talkpipe/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![CI](https://github.com/sandialabs/talkpipe/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/sandialabs/talkpipe/actions/workflows/ci-cd.yml)
[![codecov](https://codecov.io/gh/sandialabs/talkpipe/graph/badge.svg)](https://codecov.io/gh/sandialabs/talkpipe)

**TalkPipe takes work with language models and AI agents from first experiment to software you and others can rely on.** You explore, experiment and develop new workflows in TalkPipe, drawing them in the Composer or writing them as short scripts. A workflow is a chain of small, reusable steps (read files, ask a model, score, filter, search), and you see what each one produces. You can start without writing code.

It exists because what works with a language model is found by trial and error, and then usually stays buried in a notebook or a one-off script that nobody else can check, rerun or hand over. In TalkPipe, a workflow is a short script naming its steps in order: a colleague can read it, and it reruns unchanged on new data.

**Adapt quickly to new needs by recombining what you already have.** You have the built-in steps plus any you have written or saved, so a new request is mostly a rearrangement: point the same analysis at a new data source, swap the model, or change how results are scored, and write a few lines only for the part that is new.

**Use AI agents in your workflows, or have an agent write the workflow,** with the [talkpipe-agents](#agents-and-applications-to-start-from) plugin: an agent can be a step that chooses its own tools, and in the Composer you can describe what you want and an agent builds it from the steps you have.

**It adds to what you already have; it does not replace it.**

- **Keep your platforms.** A finished workflow runs as a script, a Python function, a command, a container service or a web API. Your existing applications call it, with TalkPipe installed as one more library beside the ones they already use.
- **Keep your code.** A Python function you already wrote becomes a step by wrapping it, unchanged, and then also works from the command line, as a web page and in the Composer.
- **Build only what is new.** You write what is specific to your problem and rely on shared, tested steps for the rest. Mistakes in how steps are connected are caught before anything runs.
- **Safe to depend on.** Stable since 1.0 with semantic versioning, and [Apache 2.0](LICENSE) licensed.

## How you work with it

<center><img src="docs/talkpipe_process.svg" width=860 alt="Four boxes in a row: 1. Work it out: open your data in the Composer, add a step, run, look at what came out. 2. Make it yours: keep steps that work, write your own, share them or keep them private. 3. Put it to work: export the workflow as a script, a Python function, a command or a web page. It runs in the applications you already have, a notebook, a server or the command line."></center>

1. **Work it out in the Composer.** The Composer is a desktop workbench where you build a workflow by adding steps and looking at what each one produced: for workflows, what an IDE is for code. Open your data, add a step, press **Run**, and look at the items that came out of every step. You can start without writing code and drop to Python at any point, and what you draw is always shown as a short script. The Composer is where you work a workflow out; it is not where the workflow has to run.
2. **Make it yours.** TalkPipe comes with steps for files, models, search and data, and [agents and the applications built on it](#agents-and-applications-to-start-from) add more. When a few of them work well together, **Keep as a Step** turns them into one step with a name. A step of your own can also be a function you already have, or about ten lines of ordinary Python (the kind an AI assistant writes easily), and it then sits beside the built-in ones everywhere.

   **Yours to share or not.** Keep a step in a file and it is private to you; copy the file to a colleague to share it; publish it as a Python package and everyone who installs it has it.
3. **Put it to work.** A finished workflow is a short script. **Export** hands it over as that script, a Python function your code calls, a shell command, a container service, a web page and API, or a folder holding a small app of its own, which you can give to someone to run on their own files. The same workflow runs inside the applications you already have, in a notebook, on a server or from the command line. Every form runs on TalkPipe, so TalkPipe must be installed wherever it runs, like any other library.

<center><img src="docs/api-reference/images/chatterlang-composer.png" width=900 alt="ChatterLang Composer: a table is opened, filtered and averaged by three cards on a canvas, each saying how many items left it, with the items after the selected step underneath and an offer to keep the two steps as one"></center>

*The Composer with a table of materials test results: three steps open it, keep the strong specimens and average them. Each step says how many items left it, the items themselves are underneath, and the script for what is drawn is always on screen.*

## Start here

**To build workflows on screen:** two commands give you the Composer and every TalkPipe command, in a place of their own that does not touch your Python setup. Type them in a terminal:

```bash
uv tool install "talkpipe[all]"
chatterlang_composer
```

The Composer opens with examples to try and offers to open your own data.

**To use TalkPipe in your own Python code:** install it into your project's environment instead, so that `import talkpipe` works there:

```bash
pip install "talkpipe[all]"
```

- **You need** Python 3.11 or newer and, for the first route, [uv](https://docs.astral.sh/uv/getting-started/installation/), which is a one-line install. Type the quotation marks as shown.
- **For a language model,** install [Ollama](https://ollama.com/download) and run `ollama pull llama3.2`, or have an OpenAI or Anthropic key.
- **To have an AI build workflows for you,** add `--with talkpipe-agents` to the first install (or `talkpipe-agents` to the second). The Composer gains an **Agent** pane: describe the workflow in words and an agent builds it from the installed steps.

The Composer needs nothing more. If you prefer a terminal, with either install this runs with no model and no key:

```bash
printf 'Hello, my name is Alice.\nWhat is my name?\n' | chatterlang_script --stdin --script '| llmPrompt[model="Dr. Eliza", source="eliza", multi_turn=True] | print'
```

```
I am Dr. Eliza. Hi there. What question keeps returning for you?
Earlier you said your name is Alice. Is that still how you introduce yourself?
```

That is a two-turn chat as a one-line workflow. `source="eliza"` is not a language model: it is a small scripted stand-in, built in, for trying things before you have a model. Want only the core, agents, or a finished application? See [agents and applications to start from](#agents-and-applications-to-start-from) and [which install is yours](#install-which-one-is-yours) below.

## A workflow is a short script

"Read every paper in this folder, have a model say whether it reports a measured strength, and keep the ones that do." Drawn in the Composer or typed by hand, that is:

```
INPUT FROM readDocuments[path="papers"]
| llmScore[system_prompt="Does this text report a measured strength of a metal alloy? Answer 10 for yes and 0 for no.",
           field="content", set_as="relevance", model="llama3.2", source="ollama"]
| gt[field="relevance.score", n=5]
| formatItem[field_list="title,relevance.explanation:why"]
| print
```

Each line is one step, and `|` hands its results to the next, as in a Unix pipe: read the documents (text and Word; PDF with `talkpipe[all]`), score each one with a model, keep those scoring above 5, and print the title and the model's reason. End it with `| toDict[field_list="title,relevance.explanation:why"] | writeCsv[fname="relevant.csv"]` instead and the result is a spreadsheet. This text form is called **ChatterLang**: save it as `papers.script` and `chatterlang_script --script papers.script` runs it (with Ollama and `llama3.2`, as above). Before it runs, TalkPipe checks that each step can take what the one before it gives, and warns, naming the line, if one cannot.

## In your own code

*Not writing code? Skip to [Install](#install-which-one-is-yours): nothing here is needed to use the Composer.*

Have a function already? Wrap it and it is a step; the function itself does not change. A script becomes an ordinary Python function in turn:

<!-- doc-example: requires-ollama -->
```python
from talkpipe.chatterlang import compiler, registry
from talkpipe.pipe import core


def first_sentence(text: str) -> str:  # code you already have, unchanged
    return text.split(". ")[0].strip() + "."


# Make it a step without touching it. (TalkPipe calls a step a "segment".)
step = core.field_segment()(first_sentence)  # calls your function once for each item
registry.register_segment("firstSentence")(step)  # gives the step its name

# A script that starts with "|" takes its items from whoever calls it.
script = """
| downloadURL | htmlToText
| llmPrompt[system_prompt="Summarize this page in three sentences.", model="llama3.2", source="ollama"]
| firstSentence
"""
summarize = compiler.compile(script).as_function(single_in=True, single_out=True)
print(summarize("https://example.com/"))
```

To run it: `pip install "talkpipe[ollama]"`, with Ollama running and `ollama pull llama3.2` done. No model yet? Write `model="Dr. Eliza", source="eliza"` to see it run.

- **`summarize` is a function like any other**: call it from the application, batch job, evaluation code or notebook you already have.
- **`firstSentence` is a step like the built-in ones**, in scripts, in Python and in the Composer. A function's other arguments become the step's settings (`firstWords[n=2]`), and `field=` and `set_as=` point it at one field of a record and store the result in another, so functions over records fit too. In code of your own, the same two calls can be written as decorators above the function. Save the file and `chatterlang_script --load-module yourfile.py` or `chatterlang_serve --load-module yourfile.py` runs workflows that use it from the command line or as a web page and API; put it in your steps folder and the Composer lists it.
- **Steps are joined by the short script above, or by `|` in Python.** Underneath they are plain Python generators chained together, so you can always drop to ordinary Python, and a million documents stream through without being loaded into memory. A step can be written as a generator too: see [a step of your own](docs/examples.md#a-step-of-your-own).

**[Why TalkPipe](docs/why-talkpipe.md)** makes the case for working this way, and says when not to.

## Agents and applications to start from

TalkPipe is the core of a small family of packages. Each is something you can use as it is, and each also brings steps that you can put in workflows of your own:

| Package | Use it as it is | Steps it adds to your workflows |
|---|---|---|
| **[talkpipe-agents](https://github.com/sandialabs/talkpipe-agents)**: agents | The **Agent** pane in the Composer: describe a workflow in words and an agent builds it from the installed steps, checking each one fits | `llmAgent`, a step that plans and calls tools, and `scriptTool`, which makes any workflow a tool an agent can call |
| **[TalkPipe Vault](https://github.com/sandialabs/talkpipe-vault)**: your documents | `vault-server` and `vault-tui`: point it at a folder, then search it and ask questions of it, in a browser or a terminal | `indexFolder` to index a folder and keep it up to date, `vaultSearch` to search it, `vaultChat` to answer from it, and `vaultAgentSearch`, where an agent runs several searches and keeps what is relevant |
| **[TalkPipe Writing Assistant](https://github.com/sandialabs/talkpipe-writing-assistant)**: writing | `writing-assistant`: an editor that suggests ideas, rewrites, improvements and proofreading for each paragraph, drawing on your own notes | `suggestParagraph` for those suggestions and `findReferences` to find what a folder of notes says about a paragraph |

The applications are themselves built from these steps, so they are also worked examples of what a TalkPipe application looks like. To use them as applications, install each on its own (see [the install table](#install-which-one-is-yours) below). To use their steps in your own workflows, install them into the same environment as TalkPipe, and they appear in your scripts, in Python and in the Composer beside the built-in ones:

```bash
uv tool install "talkpipe[all]" --with talkpipe-agents --with talkpipe-vault --with talkpipe-writing-assistant   # the Composer with all of them
pip install "talkpipe[all]" talkpipe-agents talkpipe-vault talkpipe-writing-assistant                            # the same, in your project
```

## Install: which one is yours?

Most people start with the first row. You need Python 3.11 or newer; the `uv tool` rows need [uv](https://docs.astral.sh/uv/getting-started/installation/), a one-line install. Type the quotation marks as shown.

| You want to | Install | Then |
|---|---|---|
| **Try the Composer and the commands** without touching your Python setup | `uv tool install "talkpipe[all]"` | `chatterlang_composer` |
| …and **describe a workflow in words and have an AI agent build it** from the installed steps | `uv tool install "talkpipe[all]" --with talkpipe-agents` | `chatterlang_composer`, then the **Agent** pane |
| **Use TalkPipe in your own Python code**: the core only | `pip install talkpipe` | `import talkpipe` (to call a model, add a provider: next row, or `"talkpipe[ollama]"`) |
| …with every model provider, PDF and Excel support and the Composer | `pip install "talkpipe[all]"` | |
| …with agent steps (`llmAgent`, tools) and the Composer's Agent pane | `pip install "talkpipe[all]" talkpipe-agents` | |
| **Chat with and search your own documents**, no workflow to build | `uv tool install talkpipe-vault` | `vault-server` |
| **A writing assistant** that can draw on your own notes | `uv tool install talkpipe-writing-assistant` | `writing-assistant` |

- **`uv tool install` or `pip install`?** uv puts the commands in an environment of their own, so nothing touches your Python and one command removes it again: use it to try things and to run the applications. `pip install` into your project's environment is for code that does `import talkpipe`.
- **The other packages are built on TalkPipe.** Installed on their own with `uv tool install`, TalkPipe Vault and TalkPipe Writing Assistant are applications to run. Installed in the same environment as TalkPipe, they and talkpipe-agents add their steps to your scripts and to the Composer: see [Agents and applications to start from](#agents-and-applications-to-start-from).
- **A model.** The examples use a model on your own computer: install [Ollama](https://ollama.com/download), run `ollama pull llama3.2`, and make sure your install includes the provider (`talkpipe[all]`, or `talkpipe[ollama]` on its own; the core alone has none). For OpenAI or Anthropic, set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` and write `source="openai"` or `source="anthropic"` with a model of theirs. Local models through Ollama are free and nothing leaves the machine; any other model endpoint can be [added by a plugin](docs/guides/model-and-source-configuration.md#adding-a-provider).

**[Installation](docs/installation.md)** has the details: the individual extras, servers and containers, Windows on ARM, upgrading and pre-releases.

## Where next

- **[Getting started](docs/quickstart.md)**: the step-by-step version, from install to a first workflow with a model.
- **[From a table to something you use](docs/guides/composer-from-data-to-code.md)**: the Composer, in pictures, from opening a file to calling the result from code.
- **[Examples](docs/examples.md)**: complete workflows, including a multi-agent debate, scoring a stream of documents, and question answering over your documents (RAG).
- **[Why TalkPipe](docs/why-talkpipe.md)**: the case for working this way, and when not to.

## What you can build

- **Chat with models**: multi-turn conversations with Ollama, OpenAI or Anthropic models in a few lines
- **Process documents**: extract text from PDFs and Word files, analyse research papers, score content for relevance
- **Answer questions from your documents (RAG)**: index a folder and ask questions against it, in two commands or one script
- **Search your data**: full-text search on SQLite (built in) and vector search on LanceDB
- **Analyse web content**: download pages (respecting robots.txt), extract the readable text and summarise it
- **Process data**: chain transformations, filters and analysis with Unix-like simplicity
- **Ask and show**: a workflow can ask for a file, a web address, some text or a choice, and show a gauge, a progress bar, a table or an image as it runs: dialogs in the Composer, typed lines in a terminal ([What a run asks and shows](docs/api-reference/chatterlang-composer.md#what-a-run-asks-and-shows))
- **Agents**: with [talkpipe-agents](https://github.com/sandialabs/talkpipe-agents), a step that plans and calls tools, including other workflows
- **Deploy anywhere**: Jupyter notebooks, containers, web APIs, or standalone Python applications

## The words TalkPipe uses

- A **pipeline** is a workflow: a chain of steps.
- A **source** is a step that starts one (`readDocuments`, `echo`); a **segment** is a step that works on the items passing through (`llmScore`, `gt`, `print`). "Step" in this README means either.
- **ChatterLang** is the text form of a pipeline, the scripts above. The **Pipe API** is the same thing written as Python objects chained with `|`, and the **Composer** draws it. All three are one pipeline: the Composer shows the ChatterLang for what you draw, and a script compiles to Pipe API objects.

```python
from talkpipe.pipe import io

pipeline = io.echo(data="hello,world") | io.Print()   # the Pipe API
pipeline.as_function()()
```

The language reference, starting with a one-page [language at a glance](docs/architecture/chatterlang.md#the-language-at-a-glance) (variables, constants, loops, forks), is in [ChatterLang](docs/architecture/chatterlang.md). To write, package and publish steps of your own, see [Extending TalkPipe](docs/architecture/extending-talkpipe.md).

## Steps that know what fits

Every built-in step declares what kind of item it takes and what it gives, down to the fields of a record. A step you write declares itself from its type annotations, as `firstSentence` does above. TalkPipe uses this to:

- **catch mistakes before anything runs**, with the line and column, instead of minutes into a run;
- **show what can come next**: the Composer marks every step green, amber or red for the place you are adding to, and fills in the settings that make it fit;
- **let an AI agent build a workflow one valid step at a time**: `talkpipe.catalog` answers "what can follow this?" in code, the way the Composer does on screen.

See **[Declared input and output types](docs/architecture/types.md)**.

## How TalkPipe is organized

<center><img src="docs/talkpipe_architecture.svg" width=820 alt="TalkPipe's three layers (ready-made pipelines, AI and data building blocks, and the foundation of the Pipe API, ChatterLang, declared item types, and forks, loops and variables) with applications beside them, drawing on any of the three: the Composer, chatterlang_script, chatterlang_serve, makevectordatabase, serverag, and your own Python or Jupyter code"></center>

- **Ready-made pipelines**: complete workflows in one step, such as RAG answers (`ragToText`, `ragToBinaryAnswer`, `ragToScore`) and building a vector database (`makeVectorDatabase`).
- **AI and data building blocks**: the sources and segments for model prompts, embeddings, vector and full-text search, and file, web and data handling.
- **Foundation**: the Pipe API and ChatterLang, with the declared item types and the forks, loops and variables both share.

**Applications** draw on any of the three. For the full story, see **[Architecture](docs/architecture/)**.

| Command | What it is for |
|---|---|
| [`chatterlang_composer`](docs/api-reference/chatterlang-composer.md) | The desktop workbench: build by drag and drop, see the items at every step, keep steps, export |
| [`chatterlang_script`](docs/api-reference/chatterlang-script.md) | Run a script from a file or the command line, for batch work and automation |
| [`chatterlang_serve`](docs/api-reference/chatterlang-server.md) | Put a script behind a web form and a REST API |
| [`makevectordatabase`, `serverag`](docs/guides/makevectordatabase-and-serverag.md) | Index a folder of documents and serve question answering over it, in two commands |
| [`chatterlang_reference_browser`, `chatterlang_reference_generator`](docs/api-reference/talkpipe-ref.md) | Browse every installed source and segment, with what each takes and gives |
| [`talkpipe_plugins`](docs/api-reference/talkpipe-plugin-manager.md) | List and check installed plugins |

`chatterlang_workbench`, the earlier browser-based editor, is [deprecated](docs/api-reference/chatterlang-workbench.md) in favour of the Composer. Release [container images](docs/guides/container-images.md) are on GitHub Container Registry.

# Documentation

| Goal | Start here |
|------|------------|
| Install and first pipeline | [Getting started](docs/quickstart.md) |
| Which install is yours, extras, upgrading, the other packages | [Installation](docs/installation.md) |
| Complete example workflows | [Examples](docs/examples.md) |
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
| Design principles, project layout, configuration, development environment | [Architecture and development](docs/contributing/development.md) |
| Contributor glossary and conventions | [Developer handbook](docs/contributing/developer-handbook.md) |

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
