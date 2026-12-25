# Reading, chunking and searching documents

**Turn a folder of files into something you can search: list the files, read
them, cut them into passages, index the passages, and query the index — with
keyword search (SQLite full-text search), vector search (LanceDB), or a full
RAG answer.**

[makevectordatabase and serverag](makevectordatabase-and-serverag.md) do the
vector half of this in two commands. This page shows the pieces they are made
of, so you can change any of them, and covers keyword search as well. Every
piece is an ordinary source or segment: `chatterlang_reference_browser`
(`show readFile`, `show searchFTS`, …) lists each one's parameters.

The examples are ChatterLang scripts. Save one to a file and run it with
`chatterlang_script --script index.script`, or compile it in Python with
`compiler.compile(script)`. Those that call a model use Ollama
(`source="ollama"`); any provider works, see
[Model and source configuration](model-and-source-configuration.md).

| Step | Segments | What comes out |
|------|----------|----------------|
| list | `listFiles` | file paths |
| read | `readFile` (or `readpdf`, `readcsv`, …) | one record per file, or per row |
| cut | `splitText`, `shingleText`, or both at once with `processDocuments` | passages |
| index | `indexFTS` (keywords) / `makeVectorDatabase` (vectors) | the same items, now stored |
| search | `searchFTS` / `searchVectorDatabase` | `SearchResult` items |
| answer | `ragToText`, `ragToBinaryAnswer`, `ragToScore` | the model's answer |

For a first look there are shorter ways: `readDocuments[path="mydocs"]` lists
and reads a folder in one step, and `readTable[path="data.csv"]` makes each row
of a table an item. To get facts out of documents without an index, ask a model
about each one and check what it says:

```chatterlang
INPUT FROM readDocuments[path="mydocs"]
| findInText[find="company, amount", field="content"]
| print
```

Each answer comes with the sentence it was read in, and `check` says when the
answer or the sentence is not in the text. `classify[field="content",
labels="invoice,letter,other"]` puts each document under a label, and
`compareAnswers` counts how many labels agree with known ones. An empty `check`
does not mean the model understood the text.

---

## 1. Listing the files

`listFiles` is a segment: the patterns are the items it receives, not
parameters.

```chatterlang
INPUT FROM echo[data="mydocs"] | listFiles | print
```

- A folder (no wildcard) lists what is in it, its subfolders included (without
  going into them); `files_only=true`, below, leaves the subfolders out.
- `recursive=true` makes a folder (no wildcard) list everything beneath it,
  to any depth, as if `/**/*` had been written after it. It is for a folder
  that is not known when the script is written, where the pattern cannot be
  typed:

  ```chatterlang
  INPUT FROM askFile[directory=true] | listFiles[recursive=true, files_only=true] | print
  ```

  The default is `false`, and a pattern that already has a wildcard is used
  as written whatever `recursive` says.
- `*`, `?` and `[abc]` work as in the shell, and `**` reaches into
  subfolders: `"mydocs/**/*"` is every file under `mydocs`, `"mydocs/**/*.md"`
  every Markdown file.
- `~` is expanded. A relative pattern is relative to the directory the
  command runs in, so a script that works in one directory finds nothing in
  another. A pattern that matches nothing logs a warning naming the
  directory it looked in.
- Several patterns: `echo[data="notes/*.md,reports/*.pdf"]` (`echo` splits at
  commas).
- `files_only=true` leaves out folders, which `readFile` would skip anyway.
- `full_path=false` emits file names instead of absolute paths. With
  `recursive=true` or `**`, two files of the same name in different
  subfolders then come out alike, so leave it at its default when the files
  are to be read.

Its patterns are plain strings and what it emits is declared as a path, so
it fits after a step that emits text (`echo`) or a path (`askFile`), and
`readFile` and the other segments that ask for a path fit after
it (see [Types](../architecture/types.md)).

## 2. Reading them

`readFile` picks a reader by the file's extension:

| Extension | What it emits | Needs |
|-----------|---------------|-------|
| `txt`, `md`, `rst` | the file's text | — |
| `html`, `htm` | the readable text of the page | — |
| `docx` | the document's paragraphs | — |
| `pdf` | the text of every page | `pip install "talkpipe[pypdf]"` |
| `csv`, `tsv` | **one record per row**: `content` is `column: value, …`, and each column is also a field of its own | — |
| `jsonl` | **one record per line**; a line's `content`, `title`, `id` keys are used when present | — |
| `json` | the whole file as text in `content`, the parsed value in `value` | — |

Every record has the fields `content` (the text), `source` (the file's
path), `id` and `title` (the file name; for rows, the file name or path
plus the row number). Point later steps at them by name:
`llmPrompt[field="content"]`, `indexFTS[field_list="content,title,source"]`.

A file with another extension is skipped (`skip_unsupported=false` raises
instead), and a file that cannot be read — a missing path, a damaged PDF, a
PDF without `talkpipe[pypdf]` — is logged with the reason and skipped, so one
bad file does not stop a batch (`skip_errors=false` raises instead).

```chatterlang
INPUT FROM echo[data="mydocs/**/*"]
| listFiles
| readFile
| formatItem[field_list="title:File,content:Text"]
| print
```

The per-format readers (`readtxt`, `readpdf`, `readdocx`, `readcsv`,
`readtsv`, `readjson`, `readjsonl`, `readhtml`) do the same for one format
regardless of extension.

## 3. Cutting them into passages

A search finds passages, not files, and a model is given a few passages, not
whole documents, so long text is cut up first.

- `splitText[field="content", criteria=300]` cuts text into chunks of at
  most 300 characters, moving each cut back to whitespace so no word is
  split. It emits one item per chunk.
- `shingleText` joins consecutive chunks of the same document into
  overlapping passages (*shingles*).
- `processDocuments` does all of it at once — list the files, read each one,
  split, shingle — and emits records with the passage in `shingle_text` (and
  in `content`), plus `source`, `id` and `title`. It is what
  `makevectordatabase` uses. It takes the **patterns** as its items, like
  `listFiles`, so do not put `listFiles` in front of it (a folder in that
  list would be read twice):

```chatterlang
INPUT FROM echo[data="mydocs/**/*"]
| processDocuments[chunk_size=300, shingle_size=3, overlap=1, quiet=true]
| print
```

### Choosing the sizes

With `processDocuments` (and `makevectordatabase --chunk_size …
--shingle_size … --overlap …`) a stored passage is `shingle_size` chunks of
`chunk_size` characters, and the next passage starts `shingle_size - overlap`
chunks later:

| chunk_size | shingle_size | overlap | passage (characters) | step between passages |
|-----------:|-------------:|--------:|---------------------:|----------------------:|
| 300 (default) | 3 (default) | 1 (default) | up to ~900 | 600 |
| 200 | 3 | 1 | up to ~600 | 400 |
| 500 | 2 | 1 | up to ~1000 | 500 |

So `chunk_size` is a third of what is embedded and shown to the model with
the defaults; size the *passage*:

- **It must fit the embedding model.** English runs at roughly four
  characters per token; a passage of ~900 characters is ~225 tokens, well
  inside the context of common embedding models. A passage that is too long
  is shortened and retried by `makevectordatabase` (`--on_token_overflow
  truncate`, its default); the `makeVectorDatabase` segment defaults to
  `on_token_overflow="error"`, which stops instead.
- **Smaller passages retrieve more precisely**, larger ones carry more
  context per hit. A few hundred to about a thousand characters suits prose;
  short notes or one fact per line suit smaller passages.
- **The model reads `limit` passages.** `serverag --limit 5` with the
  defaults sends up to ~4,500 characters of background. A small local model
  answers better with fewer, shorter passages (`--limit 3`); a large one can
  take more.
- **Overlap** keeps a sentence that straddles a cut whole in at least one
  passage. `overlap=0` stores less but can split an answer in two.

Rows of a `csv`, `tsv` or `jsonl` file are chunked one after another, each
starting on a new line, so one passage can hold several rows; it keeps the
`id` and `title` of the last of them. For one passage per row, skip the
shingling: `| readFile | indexFTS[...]`, or
`| readFile | toDict[field_list="content,source,id,title"] | makeVectorDatabase[embedding_field="content", ...]`
(`makeVectorDatabase` stores dictionaries, and `readFile` emits records, so
`toDict` turns one into the other).

## 4. Keyword search with SQLite

SQLite comes with Python, so nothing extra is installed; the index is one
file.

```chatterlang
INPUT FROM echo[data="mydocs/**/*"]
| listFiles
| readFile
| indexFTS[index_path="./keyword_index.db", field_list="content,title,source", overwrite=true]
| progressTicks[tick_count=1, print_count=true]
```

`field_list` names the fields stored and searched (`a:b` stores field `a`
as `b`). Map a unique field to `doc_id` (`"id:doc_id,content,title"`) to
replace a document when it is indexed again instead of adding a copy.

Search it with SQLite's full-text query syntax: words (`lens`; several words
must all appear), `AND` / `OR` / `NOT` in capitals, `"a phrase"`,
`title:orchard*` for one field, `hel*` for a prefix. A query that is not
valid syntax, such as a question with punctuation, is searched for word by
word:

```chatterlang
INPUT FROM echo[data="Fresnel AND Paris"]
| searchFTS[index_path="./keyword_index.db", limit=3]
| formatItem[field_list="document.title:Title,score:Score"]
| print
```

Each result is a `SearchResult` with `score` (higher is better), `doc_id` and
`document` (the stored fields), one item per hit (`all_results_at_once=true`
gives one list per query instead).

Scripts written for Whoosh (`indexWhoosh` and `searchWhoosh`, with a folder as
the index) still run throughout TalkPipe 1.x, with a deprecation warning;
TalkPipe 2.0 removes them. `indexFTS` and `searchFTS` take the same
parameters, so moving means renaming the two segments, pointing `index_path`
at a file, and indexing the documents again.

## 5. Vector search with LanceDB

The vector database is a folder too. Build it from passages, naming the
field to embed and the embedding model:

```chatterlang
INPUT FROM echo[data="mydocs/**/*"]
| processDocuments[quiet=true]
| makeVectorDatabase[path="./vector_db", embedding_field="shingle_text",
                     embedding_source="ollama", embedding_model="nomic-embed-text",
                     overwrite=true]
| progressTicks[tick_count=1, print_count=true]
```

Query it with the **same** embedding model. `searchVectorDatabase` takes the
question as text and emits the hits as one list per question:

```chatterlang
INPUT FROM echo[data="Who keeps the lighthouse diary?"]
| searchVectorDatabase[path="./vector_db", embedding_source="ollama",
                       embedding_model="nomic-embed-text", limit=3]
| print
```

`makevectordatabase` records the embedding model in the table, but only
`serverag` and a later `makevectordatabase` read that record; the segments
need `embedding_source` and `embedding_model` (or the
`default_embedding_model_*` settings). A score is the cosine similarity,
from -1 to 1. For your own vectors, `llmEmbed`, `addToLanceDB` and
`searchLanceDB` are the lower-level pieces.

**Which embedding model:** any the provider serves. With Ollama,
`nomic-embed-text` (small and fast) or `mxbai-embed-large` (larger); with no
server, model2vec's `minishlab/potion-base-8M`
(`embedding_source="model2vec"`, see [Model2vec embeddings](model2vec-embeddings.md));
with OpenAI, `text-embedding-3-small`. Changing the model means rebuilding
the database.

## 6. A RAG answer

`ragToText` searches the database, puts the passages in front of the
question, and asks a chat model. `content_field` names the field of the
*incoming item* that holds the question:

```chatterlang
| toDict[field_list="_:question"]
| ragToText[path="./vector_db", content_field="question",
            embedding_source="ollama", embedding_model="nomic-embed-text",
            completion_source="ollama", completion_model="llama3.2", limit=3]
| print
```

Saved as `ask.script`, it answers each line of standard input:

```bash
echo "When did the last keeper leave?" | chatterlang_script --stdin --script ask.script
```

The answer ends with the source files of the passages it was given
(`append_sources_to_output=false` leaves them off). "No relevant information
found." means the model judged the passages do not answer the question: try a
smaller `limit` with a small model, or other sizes in step 3.
`chatterlang_serve --script ask.script` serves the same thing behind a web
form, except that the server hands the script a dictionary whose `prompt`
field holds the question: there, replace the first line with
`| toDict[field_list="prompt:question"]`.

---

*Last reviewed: 20261205*
