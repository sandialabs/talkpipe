# TalkPipe Documentation

TalkPipe builds AI workflows as pipelines: chains of small steps that stream items from one to the next. You can draw a pipeline in the **ChatterLang Composer**, write it as a **ChatterLang** script, or code it in **Python** with the Pipe API; all three build the same thing. Every step declares what it takes and what it emits, so TalkPipe can show what fits next and catch a mismatch before anything runs, for a person at the Composer or an agent assembling a pipeline in code.

## Quick Navigation

### 🚀 [Getting Started](quickstart.md)
New to TalkPipe? Start here for installation, basic concepts, and your first pipeline.

### 🧭 [Why TalkPipe](why-talkpipe.md)
Why an AI analysis deserves a place of its own to be worked out, from parts you can use again, and how TalkPipe provides it; also when not to use it.

### 🎨 [ChatterLang Composer](api-reference/chatterlang-composer.md)
Prefer to see what you are doing? The Composer is a desktop app for working a pipeline out: open your data, add steps, see the items at each one, keep what works as steps of your own, and take the result away as a Python function, a script or a command (`pip install "talkpipe[composer]"`). Start with [The Composer, step by step](guides/composer-step-by-step.md), which goes from a hello-world to a workflow that asks a language model, click by click; [From a table to something you use](guides/composer-from-data-to-code.md) explains the way from data to code. Steps can ask you for a file or a choice while a workflow runs and show a gauge, progress or a table on its Dashboard: see [What a run asks and shows](api-reference/chatterlang-composer.md#what-a-run-asks-and-shows).

### 🔎 [Declared input and output types](architecture/types.md)
What each component takes and emits, the check that runs when a pipeline is put together, and `talkpipe.catalog`, which tells an editor or an AI agent which segments can come next and with which parameters.

### 📖 [RAG Commands](guides/makevectordatabase-and-serverag.md)
Create vector databases and run RAG servers in two commands: `makevectordatabase` and `serverag`.

### 📂 [Reading, chunking and searching documents](guides/ingestion-and-search.md)
List and read a folder of mixed files (text, Markdown, PDF, Word, CSV, JSON), cut them into passages and choose the sizes, then search them with SQLite full-text search, a LanceDB vector database, or a RAG answer.

### ⚙️ [Model and source configuration](guides/model-and-source-configuration.md)
The supported LLM providers — Ollama, OpenAI, and Anthropic for chat; Ollama, OpenAI, and in-process model2vec for embeddings — what each needs, and how to select one per segment, in `~/.talkpipe.toml`, or with environment variables.

### 🧮 [Model2vec embeddings](guides/model2vec-embeddings.md)
In-process static embeddings: no server, no API key, and no network once the model is cached — including how to precache for air-gapped environments.

### 🐳 [Container images](guides/container-images.md)
Pull multi-platform release images from GitHub Container Registry (`ghcr.io`), tags, and Docker/Podman usage.

### 💡 [Tutorials](tutorials/)
Real-world usage examples and tutorials:
- [Tutorial Overview](tutorials/) 
- [Tutorial 1: Document Indexing](tutorials/Tutorial_1-Document_Indexing/) - Basic TalkPipe concepts
- [Tutorial 2: Search & RAG](tutorials/Tutorial_2-Search_by_Example_and_RAG/) - Advanced search techniques
- [Tutorial 3: Report Writing](tutorials/Tutorial_3_Report_Writing/) - Automated report generation

### 📚 [API Reference](api-reference/)
Complete documentation for all TalkPipe commands and components:
- [ChatterLang Composer](api-reference/chatterlang-composer.md) - Desktop application for building, running and serving pipelines by drag and drop (`talkpipe[composer]`)
- [The design of the Composer](architecture/composer-design.md) - Whom it is for and why it works the way it does
- [chatterlang_serve](api-reference/chatterlang-server.md) - Run a script as an API endpoint with a customizable web interface
- [ChatterLang Workbench](api-reference/chatterlang-workbench.md) - Deprecated browser-based editor; use the Composer
- [ChatterLang Script Runner](api-reference/chatterlang-script.md) - Run a script from the command line
- [Documentation Generator](api-reference/talkpipe-ref.md) - Browse or generate reference documentation for every segment and source, including what each one requires and emits
- [Plugin Manager](api-reference/talkpipe-plugin-manager.md) - Manage and inspect TalkPipe plugins
- [Lazy loading](api-reference/lazy-loading.md) - How the registry imports a component's module only when it is named

### 🏗️ [Architecture](architecture/)
Deep technical documentation:
- [Pipe API](architecture/pipe-api.md) - Internal DSL and pipeline construction
- [ChatterLang](architecture/chatterlang.md) - External DSL language reference
- [Extending TalkPipe](architecture/extending-talkpipe.md) - Creating custom components and plugins
- [Declared input and output types](architecture/types.md) - What each component requires and emits, the type check when a pipeline is put together, and finding what can come next
- [Configuration](architecture/configuration.md) - Configuring variables for scripts
- [Security and trust model](architecture/security.md) - TalkPipe is a programming language with a security model analogous to Jupyter's: what that means, what is and is not a boundary, and running the servers safely

### 🧩 [Contributing / developer handbook](contributing/developer-handbook.md)
Glossary, repository conventions, shared parameter semantics (`set_as`, `field`, `field_list`, …), and standard `~/.talkpipe.toml` keys—reference material for contributors and advanced users.


## Contributing to Documentation

Found a gap or error? Documentation improvements are welcome! Please:
1. Check existing issues for the topic
2. Submit a pull request with your improvements
3. Follow the existing documentation style and structure
4. See [Documentation Formatting](architecture/documentation-formatting.md) for code block and example guidelines

---

*For the main project overview and installation instructions, see the [main README](../README.md).*