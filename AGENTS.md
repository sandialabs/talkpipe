## Dev environment tips
- When running code or pytest, use the .venv environment in the root of the project. Activate it with `source .venv/bin/activate` (or `source .venv/Scripts/activate` on Windows).
- If the .venv environment doesn't exist and you need to run code or tests, abort and ask the user to create the environment.
- Local development resolves against the committed `uv.lock` (`uv sync --all-extras`); CI installs with pip and ignores the lock on purpose, so it resolves the way `pip install talkpipe` does. See "Development environment" in [docs/contributing/development.md](docs/contributing/development.md#development-environment). The lock is a dev convenience, not a security control — fix a vulnerable dependency by raising its floor in [pyproject.toml](pyproject.toml), and re-run `uv lock` after any dependency change so `uv lock --check` stays green in CI.

## Important Commands
- `python -m build` — create a new release
- `pytest --cov=src` — run unit tests with coverage
- `ruff check .`, `ruff format --check .`, `mypy` — the code-quality gate. **CI fails on any finding from these three**; run them before pushing. `ruff check --fix . && ruff format .` fixes most lint/format findings; the rule set and mypy config live in `pyproject.toml`. `pre-commit install` (opt-in, per clone) runs the same checks on every commit.
- `python .cursor/skills/update-entry-points/scripts/update_entry_points.py` — generate entry points from decorators and update pyproject.toml (preferred over chatterlang_generate_entry_points when updating pyproject.toml)
- `pytest tests/test_doc_examples.py -v` — run all doc examples as tests (requires full_network for LLM examples; skip with `-m "not requires_ollama"` when Ollama unavailable)
- `python -m talkpipe.app.doc_examples` — extract and run all doc examples (alternative to pytest; requires full_network for LLM examples)

## Project Overview
TalkPipe is a Python toolkit for creating, testing, and deploying workflows that integrate Generative AI with your existing tools and data sources. It treats LLMs as one tool among many, so solutions combine AI with data processing, file handling, and more.

- **Chat with LLMs** - Create multi-turn conversations with OpenAI, Ollama, or Anthropic models in just 2 lines of code
- **Process Documents** - Extract text from PDFs, analyze research papers, score content relevance
- **Analyze Web Content** - Download web pages (respecting robots.txt), extract readable text, and summarize
- **Build Data Pipelines** - Chain together data transformations, filtering, and analysis with Unix-like simplicity
- **Create AI Agents** - Build agents that can debate topics, evaluate streams of documents, or monitor RSS feeds
- **Deploy Anywhere** - Run in Jupyter notebooks, as Docker containers, or as standalone Python applications

## Project Structure
- talkpipe/app - contains runnable applications
- talkpipe/chatterlang - contains definitions for the chatterlang external DSL built on top of talkpipe/pipe
- talkpipe/data - contains basic data manipulation utilities
- talkpipe/llm - contains chat and embedding utilities
- talkpipe/operations - contains basic operations for chatterlang
- talkpipe/pipe - contains a mix of basic definitions creating the internal DSL
- talkpipe/search - contains data storage and retrieval definitions, including vector databases and full text search
- talkpipe/util - contains utility functions such as configuration and operations system related operations

## Development Guidelines 
- Do not automatically agree.  Question assumptions and point out weaknesses in logic or inconsistences with the rest of the codebase.
- pytest unit tests are under tests/
- the code for the library is under src/
- The core pipe API classes and code is under talkpipe/pipe
- ChatterLang is an external DSL and is defined under talkpipe/chatterlang
- Other packages in the project other than util include implementations of pipe sources and segments
- Util contains various generally usable utility functions, especially for basic data manipulation and configuration.
- [README.md](README.md) contains a longer overview
- After implementing a new feature, update [CHANGELOG.md](CHANGELOG.md). Check if an existing entry should be updated rather than creating a new entry. 
- After making a minor change to an existing feature,  check if the unreleased section of the changelog already mentions the feature. If so, update that changelog entry.  If not, write a new entry in the changelog.
- When making a change, write a unit test that fails without the change or update an existing test, verify that the unit test fails, make the change and then verify that the unit test now passes.  Notify the user if it is not reasonable to write the unit test. 
- When writing unit tests, update and augment existing unit tests when possible and appropriate rather than writing new unit tests.
- Unit tests should be as short as possible while still testing the functionality as completely as possible.
- User interfaces should be visually appealing and maintain consistency with each other.
- When writing or updating pipeline examples in documentation, write examples with stand-alone code and 
    test the examples by running them. Prefer unindented \`\`\`python fences for easier extraction; see 
    [docs/architecture/documentation-formatting.md](docs/architecture/documentation-formatting.md).
- When creating a new source or segment, add it to the talkpipe.sources or talkpipe.segments entry points in [pyproject.toml](pyproject.toml). Use the update-entry-points skill to generate and apply entry points automatically: `.venv/bin/python .cursor/skills/update-entry-points/scripts/update_entry_points.py`, then `uv sync --all-extras`: a new name is not found until the package is installed again. See [docs/architecture/protocol.md](docs/architecture/protocol.md) for protocol conventions.
- When writing documentation for segments or sources, do not document the parameters.
- When writing new sources or segments, use Annotated in the parameter lists to explain the type and purpose of each parameter.
- Every source and segment declares what it is for: `@declare_category("text", title="...", words="...")` under its `@register_...` line, with one of the categories in `talkpipe.pipe.category`. A test fails for a built-in without one.
- Every source and segment declares its input and output types: annotate a decorated function's items (`Iterable[str]` -> `Iterator[int]`), or add `@declare_io` when the output depends on parameters such as `set_as`. Mark the fields of emitted models and TypedDicts `Content()` (one `primary=True`) or `Meta()`. Annotate a string that is a file path or a web address `PathStr` or `UrlStr` rather than `str`, and a parameter that falls back to a configuration key with `ConfiguredBy("key")`. A segment whose parameters name fields it reads besides its main input declares them with `also_reads(declaration, "param", ...)` (`lenient=True` when it carries on without the field). Then run `TALKPIPE_CHECK_SIGNATURES=1 pytest`, which fails when a component emits something other than it declares. See [docs/architecture/types.md](docs/architecture/types.md).
- A source or segment that needs something from the user, or shows them something as it runs, calls `ask` / `show` from `talkpipe.pipe.interact` and is marked `@declare_interaction("asks" | "shows")`; it never opens a dialog, reads the keyboard or prints a progress bar itself, so it works in a terminal, in the composer and unattended (a `key` and a `default` parameter answer when nobody is there). See "Asking the user and showing them things" in [docs/architecture/extending-talkpipe.md](docs/architecture/extending-talkpipe.md).

## The composer (`talkpipe.app.composer`)

The desktop workflow builder behind `chatterlang_composer`. It needs PySide6,
which the `composer` extra installs, and `all` with it. Applications and the
container image use the `libraries` extra, which has everything else, and stay
without Qt. Nothing outside `talkpipe.app.composer` may import it or PySide6,
and its entry point must keep working (with an install hint) when PySide6 is
absent. Its tests (`tests/talkpipe/app/composer`) are not collected without
PySide6, so develop with `uv sync --all-extras` or
`pip install -e ".[dev,all]"`. `chatterlang_workbench` is deprecated
in its favour: fix bugs there, add features to the composer.
Plugins reach the composer only through `talkpipe.app.composer.api.Composer`
(entry-point group `talkpipe.composer.plugins`); treat its methods and
signals as public API when changing the window, and keep anything
plugin-specific (an agent, a provider) out of talkpipe itself.
The plugins it ships with (`talkpipe.app.composer.builtin`: recipes,
export) follow the same rule for the window and may import the
composer's Qt-free modules (`model`, `script`, `importer`); they are declared
in `pyproject.toml`, so reinstall the checkout (`uv sync`) after adding one.
