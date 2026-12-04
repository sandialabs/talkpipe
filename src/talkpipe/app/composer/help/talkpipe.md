# TalkPipe in brief

TalkPipe is a Python toolkit for building data and AI workflows out of small
parts that pass items to each other.

## Four words

- An **item** is one thing moving through: a string, a number, a dictionary,
  a document read from a file.
- A **source** produces items: `echo` (text you give it), `prompt` (lines you
  type), `rss`, `readEmail`.
- A **segment** takes items in and gives items out: read a file, ask a
  model, keep the first five, print.
- A **pipeline** is a source followed by segments, joined with `|`.

Pipelines are **streams**. Each item goes all the way through before the next
one starts where it can, so a pipeline can run over more data than fits in
memory, and results appear as they are ready.

## Two ways to write the same pipeline

**ChatterLang**, a small text language. This is what the composer writes:

```
INPUT FROM echo[data="1,2,3"] | cast[cast_type="int"] | scale[multiplier=10] | print
```

**The pipe API**, the same components as Python objects:

```python
from talkpipe.pipe import basic, io, math

pipeline = io.echo(data="1,2,3") | basic.Cast(cast_type="int") | math.scale(multiplier=10)
print(list(pipeline()))        # [10, 20, 30]
```

Every built-in component works in both. Use ChatterLang for workflows you
want to read, store and change without touching code, and the pipe API when
the pipeline is part of a program.

## What comes with it

Language-model segments for several providers, embeddings and vector search,
file and web readers, and general-purpose data segments. See
[Components worth knowing](topic:components). Next:
[ChatterLang on one page](topic:chatterlang) and
[Items and fields](topic:data).
