# TalkPipe developer handbook

Contributor-oriented reference: glossary, repository conventions, parameter semantics, and standard configuration keys.

## Glossary

* **Unit** - A component in a pipeline that either produces or processes data.  There are two types of units: Sources and Segments.
* **Segment** - A unit that reads from another Unit and may or may not yield data of its own.  All units that
are not at the start of a pipeline are Segments.
* **Source** - A unit that takes nothing as input and yields data items.  These Units are used in the
"INPUT FROM..." portion of a pipeline.

## Conventions

### Code quality

Ruff (lint and Black-compatible formatting) and mypy gate CI: any finding
from `ruff check .`, `ruff format --check .`, or `mypy` fails the build, with
no advisory mode. The rule set (`[tool.ruff]`) and the type-checking
baseline (`[tool.mypy]`) live in `pyproject.toml`; `ruff check --fix . &&
ruff format .` fixes most lint and format findings. `pre-commit install`
(opt-in, per clone) runs the same three checks on every commit. mypy runs in
`strict` mode on `src/`: every function is fully annotated, generic types
carry their parameters (`dict[str, Any]`, `AbstractSegment[Any, Any]`, never
bare `dict` or `AbstractSegment`), calls into untyped code and untyped
decorators are errors, re-exports must be explicit (`__all__` or
`from x import y as y`), and a typed function may not return an untyped `Any`.
Do not add `# type: ignore` without an error code and a reason. Where a value
comes from an untyped library (`json.load`, numpy's `tolist()`, a stubless
client), give it a typed local (`values: list[float] = ...`) or convert it
(`int(...)`, `str(...)`) before returning it; where a stubless library's
decorator is applied (parsy's `@generate`), bind it to a typed alias first as
`chatterlang/parsers.py` does.

The package ships a PEP 561 `py.typed` marker, so these annotations are the
public typing contract: a consumer's type checker sees talkpipe's real types
rather than `Any`. In particular `@source`, `@segment`, and `@field_segment`
are typed decorators -- `@segment()` on `def f(items: Iterable[int], n: int)
-> Iterator[str]` yields a factory typed `(n: int) -> AbstractSegment[int,
str]` -- so downstream projects can enable mypy's
`disallow_untyped_decorators`. Keep parameter annotations on segments and
sources honest (`str | None` if `None` is accepted, defaults in the function
signature rather than only in the decorator), because they are now what
consumers are checked against.

### Declared signatures

Every built-in source and segment declares what it requires and emits
([Declared input and output types](../architecture/types.md));
`tests/talkpipe/test_signatures_complete.py` fails for one that does not,
unless it is listed there with a reason. A declaration must match what the
code does: CI runs the suite a second time with
`TALKPIPE_CHECK_SIGNATURES=1`, which checks every emitted item against its
component's declaration. Run that locally after adding or changing a
component. Mark the fields of any model or `TypedDict` a component emits as
`Content()` (one of them `primary=True`) or `Meta()`.

### Versioning

TalkPipe follows [semantic versioning](https://semver.org/). Releases are
`vMAJOR.MINOR.PATCH` git tags (pre-releases `v1.2.0b1`, `v1.2.0rc1`); the
package version is derived from the tag by `setuptools_scm`, so there is no
version string to edit.
How a release is cut — tagging, publishing, and advancing `stable` — is
described in [`RELEASING.md`](../../RELEASING.md).

- **PATCH** — bug fixes only; no new public names, no behavior changes a
  correct program could observe except the fix.
- **MINOR** — new segments, sources, parameters, modules, and features;
  existing public API keeps working. May emit new `DeprecationWarning`s.
- **MAJOR** — may remove anything that has been deprecated for at least one
  minor release, and may make other breaking changes, each listed in the
  changelog.

(During 0.x development the convention was looser: each 0.MINOR series was
mostly backward compatible and PATCH releases carried substantial new
capability. That period ended with 1.0.0.)

### Stability and deprecation policy

**Public surface.** The following are the public API. Within a major series
they keep working, and anything that will go away is announced first:

- The top-level `talkpipe` exports (`compile`, `segment`, `source`,
  `field_segment`, `register_segment`, `register_source`, `AbstractSegment`,
  `AbstractSource`, `AbstractFieldSegment`) and the `__all__` of
  `talkpipe.pipe`, `talkpipe.chatterlang`, and `talkpipe.llm`.
- Every non-underscored name in these modules:
  `talkpipe.util.config`, `talkpipe.util.constants`,
  `talkpipe.util.data_manipulation`, `talkpipe.llm.config`,
  `talkpipe.chatterlang.compiler`, `talkpipe.chatterlang.registry`,
  `talkpipe.pipe.core`, `talkpipe.pipe.basic` (a facade re-exporting
  `talkpipe.pipe.debug`, `.flow`, `.fields`, `.filters`, `.collect`,
  `.hashing`, and `.shell`, which are public too), `talkpipe.pipe.io`,
  `talkpipe.search.*`, `talkpipe.pipelines.*`, `talkpipe.catalog`,
  `talkpipe.pipe.signature`, `talkpipe.pipe.category`, `talkpipe.pipe.check`,
  `talkpipe.pipe.interact`.
- The extension-point base classes and their documented abstract methods:
  `AbstractSegment`, `AbstractSource`, `AbstractFieldSegment`,
  `AbstractLLMPromptAdapter`, `AbstractEmbeddingAdapter`, the
  `registerPromptAdapter` / `registerEmbeddingAdapter` hooks, and
  `resolve_source_and_model`, which applies the configured default model
  source and name to a caller's `source` / `model` arguments.
- Every registered ChatterLang segment and source **name**, its parameter
  names, and the shape of what it yields, as documented in the generated
  reference (`chatterlang_reference_generator`).
- The `talkpipe.plugins`, `talkpipe.sources`, and `talkpipe.segments`
  entry-point groups and the `initialize_plugin()` protocol; for the Composer,
  the `talkpipe.composer.plugins` and `talkpipe.composer.recipes` groups and
  the documented members of `talkpipe.app.composer.api.Composer`.
- The console scripts and their documented flags.
- Configuration key names documented in this handbook and in
  [Configuration](../architecture/configuration.md).

**Not covered.** Anything else under `talkpipe.app.*` than the console-script
behavior and the Composer API (the FastAPI apps' internals, HTML, and helper functions), any name
starting with `_`, test utilities, and the exact wording of log messages and
exceptions. These may change in any release.

**Deprecation.** Something leaving the public surface first emits a
`DeprecationWarning` naming the replacement, is documented as deprecated, and
stays for at least one MINOR release; it is removed no earlier than the next
MAJOR release. Currently deprecated: the misspelled aliases `addToLancDB` /
`searchLancDB` (use `addToLanceDB` / `searchLanceDB`), the alias `fileToText`
(use `readFile`), `indexWhoosh` / `searchWhoosh` (use `indexFTS` /
`searchFTS`), the commands `chatterlang_workbench` (use `chatterlang_composer`)
and `run_doc_examples` (use `python -m talkpipe.app.doc_examples`), `AbstractEmbeddingAdapter.execute()` (use `execute_one()` /
`execute_batch()`), and the ChatterLang spelling that omits the `|` between an
input source and the first segment (`INPUT FROM echo[data="1"] print`; write
`INPUT FROM echo[data="1"] | print`) — all scheduled for removal in 2.0.

**Two names, one case apart.** `readJsonl` (`talkpipe.pipe.io`) yields the
parsed JSON object from each line; `readjsonl` (`talkpipe.data.extraction`)
yields an `ExtractionResult` per line, like the other `read<format>` file
readers. Both are supported and neither is deprecated — pick by whether you
want raw objects or the extraction wrapper.

### Codebase Structure

The main breakdown of the codebase — firm but not strict, since a source could sometimes fit in either operations or data.

* **talkpipe.app** - Contains the primary runnable applications.
  * Example: chatterlang_script
* **talkpipe.operations** - Contains general algorithm implementations.  Associated segments and sources can be included next to the algorithm implementations, but the algorithms themselves should also work stand-alone.
  * Example: bloom filters
* **talkpipe.data** - Contains components having to do with complex, type-specific data manipulation.
  * Example: extracting text from files.
* **talkpipe.llm** - Contains the abstract classes and implementations for accessing LLMs, both code for accessing specific LLMs and code for doing prompting.
  * Example: Code for talking with Ollama, OpenAI, or Anthropic
* **talkpipe.pipe** - Code that implements the core classes and decorators for the pipe api as well and misc implementations of helper segments and sources.
  * Example: echo and the definition of the @segment decorator
* **talkpipe.chatterlang** - The definition, parsers, and compiler for the chatterlang language as well as any chatterlang specific segments and sources
  * Example: the chatterlang compiler and the variable segment

### Source/Segment Names

- **For your own Units, do whatever you want!** These conventions are for authors writing units intended for broader reuse.
- **Classes that implement Units** are named in CamelCase with the initial letter in uppercase.
- **Units defined using `@segment` and `@source` decorators** should be named in camelCase with an initial lowercase letter.
- In **ChatterLang**, sources and segments also use camelCase with an initial lowercase letter.
- Except for the **`cast`** segment, segments that convert data into a specific format—whether they process items one-by-one or drain the entire input—should be named using the form `[tT]oX`, where **X** is the output data type (e.g., `toDataFrame` outputs a pandas DataFrame).
- **Segments that write files** use the form `[Ww]riteX`, where **X** is the file type (e.g., `writeExcel` writes an Excel file, `writePickle` writes a pickle file).
- **Segments that read files** use the form `[Rr]eadX`, where **X** is the file type (e.g., `readExcel` should read an Excel file).
- **Parameter names in segments** should be in all lower case with words separated by an underscore (_)

### Parameter Names

These parameter names should behave consistently across all units:

- **item** should be used in field_segment, referring to the item passed to the function.  It will not
  be a parameter to the segment in ChatterLang.

- **items** are used in segment definitions, referring to the iterable over all the pieces of data in the stream.
  It will not be a parameter used anywhere as a parameter in ChatterLang.

- **set_as**
  If used, any processed output is attached to the original data using bracket notation. The original item is then emitted.

- **fail_on_error**
  If True, the exception should be raised, likely aborting the pipeline.  If False, the operation should continue
  and either None should be yielded or nothing, depending on the segment or source.  A warning message should be logged.

- **field**
  Specifies that the unit should operate on data accessed via “field syntax.” This syntax can include indices, properties, or parameter-free methods, separated by periods.
  - For example, given `{"X": ["a", "b", ["c", "d"]]}`, the field `"X.2.0"` refers to `"c"`.

- **field_list**
  Specifies that a list of fields can or should be provided, with each field separated
  by a comma.  In some cases, each field needs to be mapped to some other name.  In
  those cases, the field and name should be separated by a colon.  In field_lists,
  the underscore (_) refers to the item as a whole.
  - For example, "X.2.0:SomeName,X.1:SomeOtherName".  If no "name" is provided,
  the fieldname itself is used.  Where only a list of fields is needed and no names,
  the names can still be provided but have no effect.

### General Behavior Principles

* Units that have side effects (e.g. writing data to a disk) should generally also pass
on their data.

### Source and Segment Reference

The `chatterlang_workbench` command starts a web service designed for
experimentation, and links to HTML and text versions of every source and
segment included in TalkPipe.

Two more scripts installed with talkpipe cover the same reference material from
the terminal: `chatterlang_reference_browser` searches and explores sources and
segments interactively, and `chatterlang_reference_generator` writes
single-page HTML and text versions of all of that documentation.

### Standard Configuration File Items

Configuration constants can be defined either in ~/.talkpipe.toml or in environment variables.  Any constant defined in an environment variable needs to be prefixed with TALKPIPE_, so email_password becomes TALKPIPE_email_password.  In ChatterLang, a script can reference any such key as a parameter with $var_name, which resolves to the environment variable TALKPIPE_var_name or to var_name in talkpipe.toml.

For how `model`, `source`, and LLM defaults interact across segments and CLIs, see [Model and source configuration](../guides/model-and-source-configuration.md).

* **default_embedding_model_source** - The default source (e.g. ollama, openai, or model2vec) to be used for creating sentence embeddings.
* **default_embedding_model_name** - The name of the LLM model to be used for creating sentence embeddings.
* **MODEL2VEC_REVISION**, **MODEL2VEC_CACHE_DIR** - Optional settings for `source="model2vec"` embeddings. See [Model2vec embeddings](../guides/model2vec-embeddings.md).
* **default_model_name** - The default name of a LLM model to be used in chat
* **default_model_source** - The default source (e.g. ollama, openai, or anthropic) to be used in chat
* **email_password** - Password for the SMTP server
* **logger_files** - Files to store logs, in the form logger1:fname1,logger2:fname2,...
* **logger_levels** - Logger levels in the form logger1:level1,logger2:level2
* **recipient_email** - Who should receive a sent email
* **rss_url** - The default URL used by the rss segment
* **sender_email** - Who the sender of an email should be
* **smtp_port** - SMTP server port
* **smtp_server** - SMTP server hostname

---

*For the main project overview, see the [project README](../../README.md).*
