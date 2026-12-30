# Architecture and development

*Design principles, project layout, configuration, and how to set up a development environment. For the contributor glossary and conventions, see the [developer handbook](developer-handbook.md).*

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

TalkPipe uses a flexible configuration system via `~/.talkpipe.toml` or environment variables. For LLM and embedding `model` / `source` defaults, see [Model and source configuration](../guides/model-and-source-configuration.md). The example below makes Ollama the default chat provider; `default_model_source = "openai"` or `"anthropic"` (with a matching `default_model_name`) works the same way.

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

Scripts can read any configured value with `$name`, just as a Python program can read `os.environ` — a ChatterLang script is a program and runs with your privileges, like a Jupyter notebook. See [Security and trust model](../architecture/security.md) before running scripts from others or exposing a TalkPipe server.

### Performance Optimization

`import talkpipe` is fast because the component registry imports a segment or source only when a script or the Pipe API first names it; only catalogue-wide operations (`.all`, the reference browser, `talkpipe_plugins --list`) load everything. Keep your own components cheap the same way — import heavy optional dependencies inside the function that needs them. See [lazy loading](../api-reference/lazy-loading.md) for details (the historical `TALKPIPE_LAZY_IMPORT` switch no longer changes behaviour).

## Development Guidelines

Contributor-focused glossary, naming conventions, parameter semantics, standard config keys, and segment/source reference notes live in the **[developer handbook](developer-handbook.md)**.

### Naming Conventions
- **Classes**: `CamelCase` (e.g., `LLMPrompt`)
- **Decorated functions**: `camelCase` (e.g., `@segment def extractText`)
- **ChatterLang names**: `camelCase` (e.g., `llmPrompt`, `toDataFrame`)

### Creating Components

**Sources** generate data (see [Creating Custom Components](../examples.md#a-step-of-your-own) above for **segments**, which transform data):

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

We welcome contributions! Whether it's new components, bug fixes, documentation, or examples, start with the development environment below and the [developer handbook](developer-handbook.md).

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
tag conventions and the publish steps are in [RELEASING.md](../../RELEASING.md).

---
*Back to the [README](../../README.md).*
