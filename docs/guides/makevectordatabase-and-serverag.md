# makevectordatabase and serverag

**Create a vector database from your documents and run a RAG web server in two commands.**

The `makevectordatabase` and `serverag` commands provide a streamlined workflow for document RAG (Retrieval-Augmented Generation): index your files into a LanceDB vector database, then query them through a web UI or interactive CLI. No ChatterLang scripts required.

---

## Overview

| Command | Purpose |
|---------|---------|
| **makevectordatabase** | Create a LanceDB vector database from documents (files or glob patterns) |
| **serverag** | Run a RAG server on an existing database—web UI or interactive CLI |

---

## Prerequisites

- **TalkPipe** with the extras for the providers you use: for example `pip install "talkpipe[ollama]"`, `pip install "talkpipe[openai]"`, `pip install "talkpipe[model2vec,anthropic]"`, or `pip install "talkpipe[all]"` for all of them
- **Embedding model** from any embedding provider: Ollama (e.g. `ollama pull mxbai-embed-large`), OpenAI (e.g. `text-embedding-3-small`, with `OPENAI_API_KEY` set), or in-process model2vec with no server or key (see [Model2vec embeddings](model2vec-embeddings.md); `embedding_source=model2vec`, included in `talkpipe[all]`)
- **Completion model** (for serverag) from any chat provider: Ollama (e.g. `ollama pull llama3.2`), OpenAI (with `OPENAI_API_KEY` set), or Anthropic (with `ANTHROPIC_API_KEY` set)
- **Configuration**: Set `default_embedding_model_name`, `default_embedding_model_source`, `default_model_name`, and `default_model_source` in `~/.talkpipe.toml` or pass them on the command line

The embedding and completion providers are chosen independently. See [LLM providers](model-and-source-configuration.md#llm-providers) for what each provider needs.

See [Model and source configuration](model-and-source-configuration.md) for how embedding and completion defaults work. For general config (logging, `$key` syntax), see [Configuration](../architecture/configuration.md).

---

## Step 1: Create a Vector Database

Use `makevectordatabase` to process documents and build a LanceDB index.

### Basic Usage

```bash
makevectordatabase "docs/*.md" --path ./mydb
```

This short form relies on the embedding defaults from [Configuration](#configuration) below. With nothing configured, name the provider and model on the command line instead — `makevectordatabase "docs/*.md" --path ./mydb --embedding_source ollama --embedding_model nomic-embed-text` — and give `serverag` the same two flags plus `--completion_source` / `--completion_model`.

- **Paths**: One or more file paths, folders, or glob patterns (e.g. `"docs/*.md"`, `"data/*.pdf"`, `"/path/to/file.txt"`). A folder reads the files in it but not in its subfolders; `"docs/**/*"` reaches into subfolders. Several are all indexed into the same table (`makevectordatabase "docs/*.md" notes.txt --path ./mydb`), so a pattern the shell expands works as well as a quoted one; quote a `**` pattern, which most shells do not expand into subfolders. A path or pattern that matches no files stops the run before anything is indexed. Files are added to what the table holds: run the command again on the same files with `--overwrite`, or every passage is stored twice.
- **`--path`**: Directory where the LanceDB database will be created (required)

It prints each file as it is read, a row of progress ticks, and a summary line:

```
/path/to/docs/pipes.md
/path/to/docs/providers.md
..
Indexed 2 chunk(s) from 2 file(s) into './mydb' (table 'docs') using ollama/nomic-embed-text.
```

### Common Options

| Option | Description | Default |
|--------|-------------|---------|
| `--path` | Path for the LanceDB database | Required |
| `--embedding_model` | Embedding model name | Config default |
| `--embedding_source` | Embedding provider, e.g. `ollama`, `openai`, or `model2vec` | Config default |
| `--table_name` | Table name in the database | `docs` |
| `--chunk_size` | Characters per chunk, cut at whitespace | 300 |
| `--shingle_size` | Chunks joined into each stored passage | 3 |
| `--overlap` | Chunks shared by consecutive passages | 1 |
| `--overwrite` | Overwrite existing table | False |
| `--doc_id_field` | Field for document ID; `None` = unique IDs per chunk | None |

### Example with Options

```bash
makevectordatabase "content/**/*.md" --path ./vault \
  --embedding_model mxbai-embed-large \
  --embedding_source ollama \
  --table_name docs \
  --chunk_size 400 \
  --overwrite
```

**Model2vec embeddings** (no Ollama server; included in `talkpipe[all]`):

```bash
makevectordatabase "content/**/*.md" --path ./vault \
  --embedding_model minishlab/potion-base-8M \
  --embedding_source model2vec \
  --overwrite
```

**What is stored.** Each file is cut into chunks of `--chunk_size`
characters, and `--shingle_size` consecutive chunks make one stored passage,
the next starting `--shingle_size` minus `--overlap` chunks later. With the
defaults a passage is up to about 900 characters, three times `--chunk_size`,
and that is what is embedded, searched and shown to the model; the summary
line counts these passages as chunks. [Choosing the sizes](ingestion-and-search.md#choosing-the-sizes)
explains how to pick them.

Supported file types: text (`txt`, `md`, `rst`), `html`, `docx`, `pdf` (with
`pip install "talkpipe[pypdf]"`), `json`, and `csv`, `tsv` and `jsonl` (one
record per row or line; consecutive rows can share a passage). Other files
are skipped, and a file that cannot be read is skipped with a warning that
says why. [Reading, chunking and searching documents](ingestion-and-search.md)
covers each format and building the same database from a ChatterLang script.

---

## Step 2: Run the RAG Server

Use `serverag` to query the database via web UI or CLI.

### Web UI Mode

```bash
serverag --path ./mydb
```

- Opens a web server (default: `http://localhost:2026`)
- Navigate to `/stream` for the chat-style interface
- Enter questions in the prompt field; press Enter to submit
- Responses are rendered as markdown with source citations
- The API takes the question in a `prompt` field:
  `curl -X POST http://localhost:2026/process -H "Content-Type: application/json" -d '{"prompt": "What is in my notes?"}'`
  returns the answer under `data.output` (see [chatterlang_serve](../api-reference/chatterlang-server.md#api-usage))

### Interactive CLI Mode

```bash
serverag --path ./mydb --interactive
```

- Runs a REPL in the terminal
- Type questions and press Enter; answers print below
- Press Ctrl+D to exit

### Common Options

| Option | Description | Default |
|--------|-------------|---------|
| `--path` | Path to the LanceDB database | Required |
| `-p, --port` | Port for web server | 2026 |
| `-o, --host` | Host to bind to | localhost |
| `--limit` | Number of search results to retrieve | 5 |
| `--table_name` | Table name (must match makevectordatabase) | `docs` |
| `--completion_model` | LLM for answers | Config default |
| `--completion_source` | Chat provider, e.g. `ollama`, `openai`, or `anthropic` | Config default |
| `--embedding_model` | Embedding model (must match makevectordatabase) | The one recorded in the database, else config default |
| `--embedding_source` | Embedding provider (must match makevectordatabase) | The one recorded in the database, else config default |
| `--interactive` | Use CLI REPL instead of web server | False |
| `--api_key` | API key for authentication | None |
| `--require_auth` | Require API key | False |

`makevectordatabase` records the embedding provider and model in the table it
builds, and `serverag` uses them when `--embedding_source` /
`--embedding_model` are omitted, so the database is always queried with the
model that built it. At startup `serverag` also checks the configured embedder
against the database and exits with an error instead of serving if it differs
from the recorded one, or if its vectors have a different dimension from the
stored ones (one test embedding, skipped for an empty table). Databases built
before the model was recorded work as before, with the dimension check only.

The record also protects the database when you add to it: running
`makevectordatabase` again without `--overwrite` on a database that already
holds documents fails if the embedding provider or model differs from the
recorded one, because one table cannot usefully hold vectors from two models.
Add with the recorded model, or pass `--overwrite` to rebuild with the new one.

### Example with Options

```bash
serverag --path ./vault \
  --port 8080 \
  --limit 8 \
  --title "My Document Q&A"
```

---

## End-to-End Example

```bash
# 1. Create the vector database from Markdown files
makevectordatabase "docs/*.md" --path ~/Desktop/myvault

# 2. Start the RAG web server
serverag --path ~/Desktop/myvault
```

Then open `http://localhost:2026/stream` in your browser and ask questions about your documents.

---

## Running in Containers (Docker and Podman)

Run `makevectordatabase` and `serverag` in containers with the [TalkPipe image](https://github.com/sandialabs/talkpipe/pkgs/container/talkpipe). For **where to pull images**, **release tags** (for example pinning a version), and **multi-platform** (amd64/arm64) behavior, see **[Container images](container-images.md)**. The commands work the same under **Docker** and **Podman**—replace `docker` with `podman` if you use Podman. For a custom setup (e.g., extra Python packages or a fixed default command), create a separate Dockerfile based on that image.

### Minimal Dockerfile for serverag

Create `Dockerfile.serverag`:

```dockerfile
FROM ghcr.io/sandialabs/talkpipe:latest

# Optional: install additional Python packages
# RUN pip install --no-cache-dir some-extra-package

CMD ["serverag", "--path", "/app/data", "--host", "0.0.0.0"]
```

Build and run:

```bash
# Build the image
docker build -f Dockerfile.serverag -t my-serverag .

# Run with your database mounted at /app/data
docker run -p 2026:2026 -v ./mydb:/app/data my-serverag
```

Use `--host 0.0.0.0` so the server accepts connections from outside the container. Omit it only if you run in interactive mode (`--interactive`).

### Running makevectordatabase in a container

`makevectordatabase` is a one-shot command. Run it with the base image and override the command:

```bash
# Mount documents and output directory; override CMD with makevectordatabase
docker run -v ./docs:/app/docs -v ./mydb:/app/data \
  ghcr.io/sandialabs/talkpipe \
  makevectordatabase "/app/docs/*.md" --path /app/data
```

Or create `Dockerfile.makevectordatabase` for a fixed document set:

```dockerfile
FROM ghcr.io/sandialabs/talkpipe:latest

COPY --chown=app:app ./docs /app/docs

CMD ["makevectordatabase", "/app/docs/*.md", "--path", "/app/data"]
```

Build and run with a volume for the output database:

```bash
docker build -f Dockerfile.makevectordatabase -t my-makevectordb .
docker run -v ./mydb:/app/data my-makevectordb
```

### End-to-end with containers

```bash
# 1. Build the database (one-shot)
docker run -v $(pwd)/docs:/app/docs -v $(pwd)/mydb:/app/data \
  ghcr.io/sandialabs/talkpipe \
  makevectordatabase "/app/docs/*.md" --path /app/data

# 2. Start the RAG server
docker run -p 2026:2026 -v $(pwd)/mydb:/app/data \
  ghcr.io/sandialabs/talkpipe \
  serverag --path /app/data --host 0.0.0.0
```

Then open `http://localhost:2026/stream` in your browser.

---

## Configuration

Both commands use TalkPipe's configuration system. Set defaults in `~/.talkpipe.toml`:

```toml
# Embedding (used by both makevectordatabase and serverag)
default_embedding_model_name = "mxbai-embed-large"
default_embedding_model_source = "ollama"

# Completion (serverag only)
default_model_name = "llama3.2"
default_model_source = "ollama"
```

Or as environment variables (either casing works, see [Configuration](../architecture/configuration.md)):

```bash
export TALKPIPE_default_embedding_model_name="mxbai-embed-large"
export TALKPIPE_default_embedding_model_source="ollama"
export TALKPIPE_default_model_name="llama3.2"
export TALKPIPE_default_model_source="ollama"
```

Or pass values on the command line to override.

These examples use Ollama for both steps; any other provider works the same way, for example `default_embedding_model_source = "model2vec"` with `default_model_source = "anthropic"`. See [LLM providers](model-and-source-configuration.md#llm-providers).

---

## Relationship to Other Documentation

- **[Reading, chunking and searching documents](ingestion-and-search.md)** — The pieces these commands are made of (`listFiles`, `readFile`, `processDocuments`, `makeVectorDatabase`, `searchVectorDatabase`, `ragToText`), keyword search with SQLite full-text search, and choosing chunk sizes and models. The `searchVectorDatabase` and `ragToText` segments do not read the embedding model `makevectordatabase` records, so name it on them.
- **Tutorial 2: Search & RAG** — Uses ChatterLang scripts for more control over indexing and RAG behavior. The `makevectordatabase` and `serverag` commands wrap similar pipelines with sensible defaults.
- **[chatterlang_serve](../api-reference/chatterlang-server.md)** — serverag uses ChatterlangServer under the hood; see that reference for API endpoints and form configuration.
- **[Configuration](../architecture/configuration.md)** — How to set embedding and LLM defaults.

---

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| `Error: Failed to initialize RAG pipeline: Model name and source must be provided ...` or `... No embedding source given` / `... No embedding model given` (serverag, exit 1) | No embedding/completion model or source configured (a database without a recorded embedding model, or a table that does not exist, supplies none) | Pass `--embedding_model` / `--embedding_source` / `--completion_model` / `--completion_source`, or set the `default_*` keys |
| `error: No embedding configuration found` (makevectordatabase, exit 2) | No config or CLI value | Pass `--embedding_source` and `--embedding_model`, or set `default_embedding_model_source` / `default_embedding_model_name` in `~/.talkpipe.toml` |
| Ollama connection error | Ollama not running | Start Ollama: `ollama serve` |
| Model not found | Model not installed | Run `ollama pull mxbai-embed-large` and `ollama pull llama3.2` |
| OpenAI / Anthropic authentication error | API key not set | Export `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the environment the command runs in |
| Port already in use | Another process on port | Use `--port 8080` (or another port) |
| No relevant information found | Query not in documents, or a small model given more background than it can use | Try rephrasing; with a small local model (such as `llama3.2`) try a smaller `--limit` (3), with a large one a larger `--limit` |
| `Warning: no table '…' found in the database at '…'` at startup, then No relevant information found for *every* question (serverag) | `--path` or `--table_name` does not point at a database `makevectordatabase` built (a mistyped path is created as an empty directory) | Correct `--path` / `--table_name`, or build the database first |
| `Error: the database was built with embedding model '…', but '…' is configured for queries` (serverag, exit 1) | `--embedding_model` / `--embedding_source` name a different model from the one recorded in the database | Omit both flags so `serverag` uses the recorded model, or rebuild the database with the new one |
| `error: the database was built with embedding model '…', but '…' is configured for this build` (makevectordatabase, exit 1) | Adding to an existing database with a different embedding model from the one recorded in it | Use the recorded `--embedding_model` / `--embedding_source`, or pass `--overwrite` to rebuild the database with the new model |
| `Error: the database holds N-dimensional vectors, but … produces M-dimensional vectors` (serverag, exit 1) | A database without a recorded model is queried with a different embedding model from the one `makevectordatabase` built it with | Pass the same `--embedding_model` / `--embedding_source` to both commands (the summary line `makevectordatabase` prints names them) |
| No relevant information found for *every* question | A database without a recorded model is queried with a different embedding model that happens to produce vectors of the same size | As above; rebuilding with the current `makevectordatabase` records the model so this is caught at startup |

---

*Last reviewed: 20261204*
