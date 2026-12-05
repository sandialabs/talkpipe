# TalkPipe Tutorials

Three progressive tutorials for building data processing pipelines with minimal code: document search, semantic search with RAG, and AI-powered report generation.

## Learning Path

```mermaid
flowchart LR
    T1[Tutorial 1: Document Indexing ~30 min]
    T2[Tutorial 2: Search & RAG ~25 min]
    T3[Tutorial 3: Report Generation ~25 min]
    T1 --> T2 --> T3
```

Each tutorial builds on the previous. Tutorial 1's index feeds Tutorial 2; Tutorial 2's vector search powers Tutorial 3.

## Get Started in 5 Minutes

The 5-minute path skips Step 1 by using the pre-generated `stories.json` included with Tutorial 1; generating your own data in Step 1 adds ~5–10 minutes.

1. **Get the tutorial files**: The tutorials ship with the repository, not the pip package: `git clone https://github.com/sandialabs/talkpipe.git && cd talkpipe`
2. **Install**: See [Getting Started](../quickstart.md) for installation. For tutorials: `pip install "talkpipe[ollama]"` or `pip install "talkpipe[all]"`. The tutorial scripts use Ollama as written, but any supported provider works: each tutorial's "Using a Different LLM Provider" section shows the switch, and [LLM providers](../guides/model-and-source-configuration.md#llm-providers) lists what each provider needs
3. **Run Tutorial 1** (from `docs/tutorials/Tutorial_1-Document_Indexing`):
   - `./Step_1_CreateSyntheticData.sh` — creates `stories.json` (~5–10 min; optional, a pre-generated `stories.json` is included)
   - `./Step_2_IndexStories.sh` — builds search index (~5 sec)
   - `./Step_3_SearchStories.sh` — starts the search web UI and API
4. **See results**: Open the URL printed by Step 3; append `/stream` for the search form

## Tutorial Overview

| Tutorial | What You Build | Time |
|----------|----------------|------|
| [**1: Document Indexing**](Tutorial_1-Document_Indexing/) | Full-text search: synthetic data, SQLite full-text index, web UI + REST API | ~30 min |
| [**2: Search & RAG**](Tutorial_2-Search_by_Example_and_RAG/) | Vector embeddings, semantic search, RAG answers | ~25 min |
| [**3: Report Generation**](Tutorial_3_Report_Writing/) | Executive summaries, multi-section reports, format-specific outputs | ~25 min |

## Getting Started

1. **Choose a tutorial**: Start with [Tutorial 1](Tutorial_1-Document_Indexing/) if you're new
2. **Run the steps**: Each tutorial has step-by-step bash scripts
3. **Experiment**: Change prompts, models, parameters; test with your own data
4. **Build your own**: Use the patterns for custom pipelines

## Key Concepts

- **Composability**: Each tutorial reuses the previous one's output rather than rebuilding it.
- **Segment isolation**: Built-in segments (SQLite full-text search, LanceDB) can be replaced with custom segments or plugins (e.g. Elasticsearch, cloud vector DBs) when you scale—pipeline logic stays the same. Switching LLM providers needs no custom code at all: `source`/`model` are segment parameters (e.g. `source="openai"` instead of `source="ollama"`); see [LLM providers](../guides/model-and-source-configuration.md#llm-providers).
- **Streaming**: Process large files, see results as they generate, chain without intermediate storage.
- **Configuration over code**: YAML defines UIs; pipeline logic stays separate.

## Quick RAG Alternative

For document Q&A without writing scripts, use [makevectordatabase and serverag](../guides/makevectordatabase-and-serverag.md): two commands to index documents and run a RAG web server.

## Beyond the Web Interface

- **REST API**: Every `chatterlang_serve` exposes `POST /process` for JSON requests
- **Embed in code**: Use `compiler.compile(script).as_function()` to call pipelines from Python
- **Scale**: Write custom segments or use plugins for Elasticsearch, cloud vector DBs, etc., when you outgrow the built-in full-text search and LanceDB

## Advanced Tips

- Use `progressTicks` to identify bottlenecks
- Swap segments incrementally when scaling (local full-text search for metadata + cloud vectors is a common hybrid)
- See [Extending TalkPipe](../architecture/extending-talkpipe.md) for custom segments and plugins

---
Last Reviewed: 20261111
