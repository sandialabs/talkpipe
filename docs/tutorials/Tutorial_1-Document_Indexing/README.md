# Tutorial 1: Document Indexing and Search

**Build a full document search system in under 30 minutes—from zero to a working web interface and API.**

TalkPipe lets you prototype searchable document systems without external databases or custom code. This tutorial shows how: you’ll generate test content, index it with full-text search, and expose it via a web UI and REST API—all using TalkPipe’s built-in components.

---

## Why This Tutorial?

- **Start fast**: No database setup—full-text search uses SQLite, which comes with Python.
- **Real results**: You get a working search UI and API, not just a demo.
- **Learn the basics**: Foundation for Tutorials 2 (semantic search) and 3 (report generation).
- **Reuse it**: The same patterns work for docs, wikis, tickets, and other text collections.

---

## What You'll Build

| Step | Goal | Outcome |
|------|------|---------|
| **1** | Create content | 50 AI-generated stories in `stories.json` |
| **2** | Build the index | Full-text search index in `full_text_index.db` |
| **3** | Add search | Web form + REST API for searching |

---

## Prerequisites

- **Tutorial files**: The tutorials ship with the repository, not the pip package. Clone it first: `git clone https://github.com/sandialabs/talkpipe.git && cd talkpipe`
- **TalkPipe** installed: See [Getting Started](../../quickstart.md) for installation. For this tutorial: `pip install "talkpipe[ollama]"`, or `pip install "talkpipe[all]"` to include every LLM provider integration (see [Using a Different LLM Provider](#using-a-different-llm-provider) below)
- **Step 1 only**: an LLM provider. As written, the script uses [Ollama](https://ollama.com/download) with the `llama3.2` model, either installed locally or on a remote server you point TalkPipe at with `export TALKPIPE_OLLAMA_SERVER_URL=http://your-ollama-host:11434` — substitute your server's address, e.g. `http://192.168.1.42:11434` (the model must be pulled on that server). OpenAI or Anthropic work instead; see [Using a Different LLM Provider](#using-a-different-llm-provider)

> **Tip:** If you skip Step 1, you can use the included `stories.json` and go straight to Step 2. Running Step 1 overwrites the included `stories.json` with your generated stories.

---

## Using a Different LLM Provider

Step 1's script specifies `source="ollama"`, but nothing in the pipeline is tied to Ollama: switching is a parameter change on the LLM segments, not a rewrite. Each segment takes its own `source`/`model`, so different segments can even use different providers. `pip install "talkpipe[all]"` brings in every provider integration (Ollama, OpenAI, Anthropic) up front, so you can switch or mix providers without installing anything else; otherwise install the provider's own extra. To use OpenAI, for example: `pip install "talkpipe[openai]"`, set `OPENAI_API_KEY` in your environment, then edit `Step_1_CreateSyntheticData.script` and change both `llmPrompt` segments to `source="openai", model="gpt-4o"`. Steps 2 and 3 are keyword indexing and search, with no LLM calls, so they need no provider at all. See [LLM providers](../../guides/model-and-source-configuration.md#llm-providers) for every supported provider, what each needs, and how to set defaults so scripts can omit `model`/`source` entirely.

---

## Quick Start

All commands must be run from the tutorial directory:

```bash
cd docs/tutorials/Tutorial_1-Document_Indexing
```

| Step | Command | Time |
|------|---------|------|
| 1 | `./Step_1_CreateSyntheticData.sh` or `chatterlang_script --script Step_1_CreateSyntheticData.script` | ~5–10 min |
| 2 | `./Step_2_IndexStories.sh` or `chatterlang_script --script Step_2_IndexStories.script` | ~5 sec |
| 3 | `./Step_3_SearchStories.sh` or `chatterlang_serve --form-config story_search_ui.yml --title "Story Search" --display-property query --script Step_3_SearchStories.script` | Starts server |

Step 3 starts a web server. Use the URL printed in the terminal—append `/stream` for the search form, or POST to `{base_url}/process` for the REST API.

---

## Step 1: Creating Synthetic Data

*Generating realistic test content for indexing*

### The Problem

You need documents to search. In real projects you might use papers, wikis, or tickets. For prototyping, synthetic data is safer and easier to control.

### The Solution

A ChatterLang pipeline in `Step_1_CreateSyntheticData.script` generates 50 short stories using an LLM:

```chatterlang
INPUT FROM "Generating 50 synthetic stories into stories.json" | print;
INPUT FROM echo[data="Write a fictitious five sentence story about technology development in an imaginary country.", n=50]
| llmPrompt[source="ollama", model="llama3.2", multi_turn=False]
| toDict[field_list="_:content"]
| llmPrompt[source="ollama", model="llama3.2", system_prompt="Write exactly one title for this story in plain text with no markdown", field="content", set_as="title", multi_turn=False]
| progressTicks[tick_count=1, eol_count=10, print_count=true]
| dumpsJsonl 
| writeString[fname="stories.json"];
```

**Expected result:** `stories.json` is created with 50 JSONL entries (one story per line). Progress ticks appear in the terminal.

**Run it:**

```bash
chatterlang_script --script Step_1_CreateSyntheticData.script
```

### Pipeline Breakdown

| Segment | Purpose |
|---------|---------|
| `echo[data="...", n=50]` | Sends 50 copies of the prompt to the pipeline |
| `llmPrompt[source="ollama", model="llama3.2", multi_turn=False]` | Generates 50 different stories (no context between calls) |
| `toDict[field_list="_:content"]` | Puts each story into a dict with a `content` field |
| `llmPrompt[..., field="content", set_as="title", ...]` | Adds a title for each story |
| `dumpsJsonl` \| `writeString[fname="stories.json"]` | Writes JSONL to `stories.json` |

---

## Step 2: Indexing the Stories

*Making documents searchable with full-text indexing*

### The Problem

Raw text files don’t support queries like “find stories about quantum computing.” You need an index: terms → documents, with relevance scoring.

### The Solution

`indexFTS` creates a full-text index from `stories.json`:

```chatterlang
INPUT FROM "stories.json"
| readJsonl
| progressTicks[tick_count=1, print_count=True]
| indexFTS[index_path="./full_text_index.db", field_list="content,title", overwrite=True]
```

**Expected result:** The index file `full_text_index.db` is created. Progress output shows 50 items indexed.

**Run it:**

```bash
chatterlang_script --script Step_2_IndexStories.script
```

### What the Full-Text Index Provides

- Full-text search, phrase search, prefix wildcards (`*`)
- Boolean queries (AND, OR, NOT)
- Relevance scoring (BM25)

The index is an SQLite database using its FTS5 full-text engine, which comes with Python, so there’s no extra install. For larger deployments, you can swap in Elasticsearch or Solr and keep the rest of the pipeline.

### Data Flow

- **Input**: Filename `"stories.json"`
- **After `readJsonl`**: One JSON object per story
- **After `indexFTS`**: Same objects, plus searchable index in `full_text_index.db`

---

## Step 3: Implementing Search

*Web interface and REST API*

### The Problem

You need both a UI for humans and an API for other systems. TalkPipe provides both from one configuration.

### The Solution

`chatterlang_serve` starts a server with a search form and JSON API. Pipeline segment from `Step_3_SearchStories.script` (receives query from form/API):

```chatterlang
| searchFTS[index_path="full_text_index.db", field="query"]
| formatItem[field_list="document.title:Title,document.content:Content,score:Score"]
```

**Run it:**

```bash
chatterlang_serve --form-config story_search_ui.yml --title "Story Search" --display-property query --script Step_3_SearchStories.script
```

### What You Get

| Interface | Path | Use |
|-----------|------|-----|
| **Web form** | `{base_url}/stream` | Search in a browser |
| **REST API** | `{base_url}/process` (POST) | Use from other apps |

The server prints the base URL when it starts (default: `http://localhost:2025`).

**Example API call:**

```bash
curl -X POST http://localhost:2025/process \
  -H "Content-Type: application/json" \
  -d '{"query": "quantum energy"}'
```

### Form Configuration

`story_search_ui.yml` defines the web form (fields, layout, theme). You can change the UI without touching the search logic.

**Expected result:** Server starts and prints a URL (e.g. `http://localhost:2025`). Open `{url}/stream` for the search form. Searching returns matching stories with title, content, and score.

---

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| Connection refused / Ollama error | Ollama not running | Start Ollama: `ollama serve` (or launch the Ollama app) |
| Connection refused with a remote Ollama server | TalkPipe defaults to `localhost:11434` | `export TALKPIPE_OLLAMA_SERVER_URL=http://your-ollama-host:11434` (substitute your server's address) before running Step 1 |
| `Error: Ollama is not installed` | Base package installed without the Ollama extra | `pip install "talkpipe[ollama]"` |
| Model not found | `llama3.2` not installed | Run `ollama pull llama3.2` (on the remote server, if using one) |
| File not found / path errors | Wrong working directory | Run all commands from `docs/tutorials/Tutorial_1-Document_Indexing` |
| Port already in use | Another process on 2025 | Use `--port 2026` (or another port) with `chatterlang_serve` |

---

## Next Steps

- Add semantic search and RAG: [Tutorial 2: Search by Example and RAG](../Tutorial_2-Search_by_Example_and_RAG/)
- Build report generation: [Tutorial 3](../Tutorial_3_Report_Writing/)
- **Customize**: Swap prompts, models, or indexes; the pipeline structure stays the same.

**Next:** [Tutorial 2: Search by Example and RAG](../Tutorial_2-Search_by_Example_and_RAG/)

---

*Last reviewed: 20261111*
