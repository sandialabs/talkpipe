# Changelog

## Unreleased

- **Composer plugins see what the redesign added.** `Composer.items(id)` gives
  what a step passed on in the last run, `my_steps()` the user's own steps, and
  `was_stopped()` whether Stop ended the run. A plugin with a language model can
  write steps: `step_request()` is what to tell the model, `add_my_step()` adds
  the answer once the user has read the code and agreed, and `add_assistant()`
  puts a **Send to** button in *Ask your AI assistant for a step*.
  `open_settings()` opens Settings. All are additions.
- **A source's signature says it requires nothing.**
  `catalog.signature_of(<source>).requires_text()` returned `anything`, the
  text for a segment that takes any item. A source takes no input, and the
  text is now `nothing`. Segments are unchanged.
- **`makevectordatabase` takes several paths.** The command read one path or
  pattern and, since 1.5.0a7, warned about any further ones; given an
  unquoted pattern, which the shell turns into one argument per file, it
  indexed the first file only. Every path or pattern on the command line is
  now indexed into the one table, before or after the options, and the
  warning is gone. A path or pattern that matches no files still stops the
  run with exit status 1. A command line with one path does what it did.
- **Deprecated: the `run_doc_examples` command.** It is a development tool,
  and a user's PATH is no place for it. It keeps working, but shows a
  `DeprecationWarning` on start and will be removed in 2.0. Use
  `python -m talkpipe.app.doc_examples`, which does the same.
- **The Composer is no longer part of the `all` extra.** Since 1.5.0a1
  `talkpipe[all]` also installed PySide6, a few hundred megabytes, in every
  application and server that asks for `all`. It is what it was in 1.4.1
  again; install `talkpipe[composer]`, or `talkpipe[all,composer]`, for
  `chatterlang_composer`.
- **The parameter check also covers `int | float`.** A quoted value that
  cannot be a number, such as `scale[multiplier="ten"]`, was not reported for
  a parameter annotated `int | float`, and `scale` repeated the text instead
  of multiplying. It is now reported like `firstN[n="two"]` (`scale:
  parameter multiplier expects int or float, but got "ten".`). **Behavior
  change:** such a script, which ran before, now logs a warning, and fails to
  compile under `type_check=error`. Text that reads as a number is still left
  alone.
- **Fixed: the lines typed at `prompt` are one stream.** Each line used to go
  through the later steps as a run of its own, so `INPUT FROM prompt | firstN`
  never stopped, and counting, sorting or grouping saw one line at a time. Now
  `firstN` ends the script after the first line. **Behavior change:** a step
  that needs all of its input, such as `sortBy` or `makeLists`, answers once,
  when the input ends, instead of after every line; steps that take one item at
  a time, such as `llmPrompt`, still answer each line. After an error the
  prompt still carries on, and the steps start again with the next line.
- **New `dropRepeats` and `sameSpelling`.** `dropRepeats` passes each item on
  once, comparing all fields or the ones named, and forgets nothing.
  `distinctBloomFilter` stays as it was for endless streams, and now warns when
  more different items arrive than its `capacity`, where it starts to drop
  items that are no repeats. `sameSpelling` makes texts that differ only in
  capitals, spaces or hyphens one spelling (the first seen, lower or upper
  case) and takes other names for the same thing; `summarizeBy` warns when
  groups differ only in that.
- **Several tables at once.** `readTable` takes a folder or a pattern such as
  `data/*.csv` and reads the files as one table, with a field `file`. The new
  `lookUp` adds columns of a second table by a field both have; an entry that
  is there twice stops it, and items that are not found are counted.
- **What a step leaves out is logged.** `keepWhere` and `dropRepeats` say how
  many items they left out; `logging.basicConfig()` shows it.
- **Fewer dead ends in the table steps.** `asNumbers` with `comma="decimal"`
  reads `1.034,11` and `1.300` as thousands, and logs the entries that had no
  comma to say so. `compareAnswers` has `show="wrong"` for the items that are
  wrong. `regexReplace` leaves empty fields alone and removes what it finds when
  no replacement is given, takes plain text with `plain=true`, and warns when it
  found nothing. `lambda` names the field that is missing and those
  there are.
- **The Composer is organised around your data.** The empty canvas asks what
  you have: a table, documents, text, lines typed while it runs, a script, a
  step someone sent, or an example with its data. A table is shown as it was read, with its header
  row, number columns and empty cells, before it becomes a step. Steps are
  listed by what they are for and searched in everyday words, and forms offer
  the fields there are.
- **A component can say what it is for.** `@declare_category("text",
  title="...", words="...")` puts a source or segment in one of ten categories,
  or one of its own; the catalog reports it, the generated reference and the
  assistant in the workbench use it, and the Composer groups, names and finds
  steps by it. Every built-in declares one. A plugin that also runs on older
  releases sets the `__category__` attribute instead.
- **Nothing runs in the Composer until you ask.** Opening data adds the step
  that reads it, and an export runs nothing: *Try the copy* is left to you.
- **The Composer shows the items at every step.** After a run, *Items* shows
  what the selected step was given and what it passed on, each card says how
  many items left it, and items from before a change are marked. A run can
  start from the selected step with the items already there (F8), and items can be
  copied or saved as CSV. A run can also use
  twenty items picked at random.
- **Steps that work can be kept as one step.** *Keep as a Step…* writes them
  as a Python file with typed settings, a docstring and example items, listed
  under *My steps* from then on. It opens on a canvas again, and works in
  scripts, in other programs and through `talkpipe.catalog`. *Delete this
  step…*, on its right-click menu, removes it again: it names the workflows
  known to use it, warns that whatever uses it stops working, and moves the
  file to the trash. *Look inside* is there too, and *Description and
  settings…* changes what an open step says of itself.
- **Export… gives you the workflow as code for your own application.** It opens
  the *Export* tab: the ChatterLang script, a Python function, pipe-API Python, a
  shell command or a compose service, each with the lines that use it. A bar
  suggests it after a good run, until *Show this next time* is unticked there or in
  *Settings ▸ Composer*.
- **The real names of sources and segments are on the canvas.** Each card, and
  the Selected step tab, shows the name used in scripts under the title.
- **A workflow can be exported as a Python module.** It has
  the workflow as a Python function of a file, a list of items or a DataFrame,
  runs that copy when asked and says whether it gave the same items,
  and offers the ways to use it: in code, as a .zip for a colleague, in a
  small window, as a command, as a script, or as a web page. The folder is a
  Python module that can be copied into a program, and exporting again updates it with
  the same name and settings. A second table that a step reads goes with it, and
  a workflow that gets its data itself has a command that refuses a file. The
  folder and the .zip open
  in the Composer again, with the steps they use.
- **The Composer helps with what is missing.** A step that needs a language
  model and has none asks which to use; a step no component covers becomes a
  request for an AI assistant with your field names in it; and *Paste
  Script* finds the script inside an assistant's answer.
- **New steps for tables**: `readTable` emits each row as an item whose fields
  are the columns; `keepWhere`, `summarizeBy`, `sortBy` and `asNumbers` work on
  the fields of any items. They stop at a field that is not there or a word
  among numbers instead of guessing, and count empty values. `summarizeBy`
  names each result after its field, as in `mean Yield MPa`. A number with a
  comma stops `asNumbers` until its `comma` setting says what the comma means,
  and `readTable` finds the header by its line or by a column name and can
  skip a line of units. `readDocuments`
  reads a folder of documents.
- **New steps for model answers**: `classify` puts each item under one of your
  labels, `findInText` finds facts with the sentence each came from and flags
  numbers that are not in the text (`set_as` keeps the document with them,
  `multi_emit` gives each finding as an item of its own), and `compareAnswers` counts how many
  answers match known ones, and how many had none to compare with.
- **`LanceDBDocumentStore.update_document` no longer loses the document.**
  Called without a vector, it deleted the row before reading the old vector
  from it, so it returned `False` and the document was gone. A new vector of
  the wrong dimension lost the document the same way. The row is now replaced
  in one step: leaving the vector out keeps the stored one, and a rejected
  update leaves the document as it was.
- **`readEmail` gets past a message with an unknown character set.** A
  header or body naming a character set Python does not know, or a header
  with raw non-ASCII bytes, raised `LookupError` and ended the fetch, so the
  messages after it were never read. Such text is now read as UTF-8.

## 1.5.0a7 (2026-12-14)

- **`makevectordatabase` says when it ignores arguments.** The command
  reads one path or pattern. Given an unquoted pattern, the shell passes it
  one argument per file, and every file after the first was dropped
  without a word, so the index held one file and the run reported success.
  It now warns on standard error with the arguments it ignored and how to
  quote the pattern (`"docs/*.md"`); what is indexed and the exit status
  are unchanged. The model2vec guide's example quotes its pattern.
- **A signature built by hand takes Python annotations.** `IO((), int)`,
  `With(INPUT, "length", int)` and `Requires(str, "name")` now mean what
  `declare_io(emits=int)`, `field_io` and `need` mean with the same
  arguments. They used to keep the Python class as it was, which matched
  no type: the component was described as emitting `<class 'int'>` and a
  correct pipeline after it was reported as a mismatch. Signatures written
  with `STR`, `INT` and the other ready-made types are unchanged.
- **`talkpipe_precache_model2vec` names the extra it needs.** Run in an
  install without the `model2vec` extra, it prints `error: Model2Vec is not
  installed. Install with: pip install "talkpipe[model2vec]"` and exits with
  status 1, where it used to end in a traceback about `huggingface_hub`.
- **The Composer points an unknown component at the Modules panel.** The
  Problems entry for a step whose source or segment is not registered (a
  workflow opened without the module file it uses, say) now adds that a
  component of your own comes from a module file attached in the Modules
  panel.
- **Documentation.** The types page says that a Python annotation or one
  of the ready-made types goes wherever `need`, `field_io`, `With` and `IO`
  take a type. The `chatterlang_serve` page says that the streaming form
  empties a field after a submission instead of putting its `default`
  back, and to use `persist: true` for a default that should hold. The
  Composer page lists all eight TalkPipe help pages, and says that the
  model list of every provider leaves out the providers that did not
  answer.
- **`chatterlang_reference_browser` shows what a component requires and
  emits.** `show <name>` now has the `Requires:` and `Emits:` lines the
  generated reference already had, for every component that declares its
  types (a source has only `Emits:`). A `@field_segment`'s `field` and
  `set_as` are listed as `str | None = None`, which is what they are,
  instead of as `str` with no default; `catalog.parameters_of` and the
  generated reference report them the same way.
  **Behavior change:** a program that compares those texts sees
  `str | None` and `None` where it saw `str` and an empty default, the same
  as a class-based segment has always reported. The Composer no longer takes
  that `None` for a column to keep apart, in a table that has a column called
  `None`.
- **`chatterlang_composer` says when there is no display.** Started on
  Linux with neither `DISPLAY` nor `WAYLAND_DISPLAY` set (a remote shell, a
  container), it prints what it needs and exits with status 1, where Qt
  used to abort the process with advice to reinstall the application.
  Setting `QT_QPA_PLATFORM` yourself skips the check. The Composer's
  install notes now name the `libxcb-cursor0` system library Qt needs on
  an X11 desktop.
- **Two error messages say what to do next.** A segment or source name
  that is not registered and resembles no registered name now suggests
  loading the file that registers it (`chatterlang_script --load-module
  <file>`, or importing it before compiling) ahead of the list of
  available names. A `lambda` or `lambdaFilter` expression refused for
  containing a prohibited piece of text (`file` in `filename`, say) now
  explains that the text is refused inside longer names too, and gives the
  way round it: `field="filename", expression="item.upper()"`.
- **Composer recipes and plugin documentation.** The three recipes that
  read `docs/*.md` say to set the pattern to files of your own and where a
  relative pattern is looked up. The Composer documentation says which
  plugin API calls return dictionaries and which return `Component`
  objects, and `Composer.component` has a docstring.
- **Composer plugins and packages can add recipes, and plugins can read
  them.** `Composer.add_recipe(name, summary, script)` (or with a `Recipe`,
  now exported from `talkpipe.app.composer.api`) lists a starter workflow
  in the Recipes tab after the built-in ones, and a package can offer
  recipes without a plugin function through the new
  `talkpipe.composer.recipes` entry-point group. `Composer.recipes()`
  returns every recipe, built-in and added, with its `name`, `summary`,
  `script` and the components it uses that are `missing` from this
  install; `recipes_changed` is emitted when one is added. The built-in
  recipes and the tab's behaviour are unchanged.
- **`makeVectorDatabase` no longer needs `embedding_model` and
  `embedding_source`.** Left out, they fall back to the configured
  `default_embedding_model_name` and `default_embedding_model_source`, as
  they already do on `searchVectorDatabase` and `ragToText`, so a script
  that builds an index follows the setting like the one that searches it.
  Both are declared as configured by those settings, so the Composer no
  longer marks them as required and offers its source and model pickers
  for them. `path` is still required: `MakeVectorDatabaseSegment` keeps its
  parameter order, and raises `ValueError` when `path` is not given.
- **The Composer's tab groups are now projects, and module files belong
  to the project instead of to single workflows.** A module that is loaded
  works in every open workflow. It is either global (Settings ▸ Extra
  modules, loaded whatever project is open) or the project's: the Modules
  panel shows which as its scope, with **Make Global** and **Keep with
  This Project** to move a file. File ▸ Save Project (it was Save Tab
  Group) writes a `.tpproject` file: the open workflows, as before, and
  the project's module files (`"modules": ["my_segments.py"]`), with paths
  relative to the project's folder. One project is open at a time: opening
  one closes what is open and asks once before loading its modules, File ▸
  New Project starts an empty one, and closing a project whose module list
  has changed asks whether to save it. A `.tpflow` file no longer names
  module files; one from an earlier pre-release that does hands them to
  the open project when opened. Run with Config edits the project's list.
  `MainWindow.save_group` and `save_group_dialog` are now `save_project`
  and `save_project_dialog`, `set_workflow_modules` is
  `set_project_modules`, and plugins read the loaded module files with
  `Composer.modules()`; a `.tpgroup` file from an earlier pre-release
  still opens.
- **The module file that the Composer's New Module writes is fully
  annotated.** Its segment and source declare the items they take and emit
  (`Iterable[Any]` in, `Iterator[str]` and `Iterator[int]` out) and describe
  their parameters with `Annotated[...]`, with a comment saying what
  talkpipe and the Composer read from each annotation.
- **The ChatterLang Composer has a Modules panel for components of your
  own, and loads a module file again when you come back from your editor.**
  The panel (a tab beside Workflow, Ctrl+4) lists the module files in use,
  the scope of each (global, or this project), its status and the
  components it registers. **New…** (also File ▸ New Module) writes a file
  with a segment and a source to start from, attaches it and opens it in the
  computer's editor for Python files; **Attach…** takes several existing
  files at once, as does dropping `.py` files on the panel; **Remove**,
  **Edit**, **Reload** and moving a file between this project and the
  global list are there too. The composer has no editor of its own: save the
  file in yours, switch back, and the component list, the parameter forms
  and the fit marks follow, with the status bar saying what was loaded. A
  component the file no longer registers now leaves the list (it used to
  stay until the composer restarted). A module that replaces an existing
  component is pointed out as a note under Problems and marked in the list,
  and removing the module puts the original back. A module that stops
  loading is shown as out of sync wherever its components appear: its last
  good version stays usable on the canvas, while Run and Serve, which read
  the file itself, fail until it loads again. Modules declined when a
  file naming them was opened are listed as not loaded, with **Load** to load them.
  Run with Config and Settings ▸ Extra modules work as before. For this the
  component registries gained `remove(name)`.
- **New: `fileInfo` emits a file's metadata without reading it.** Each path
  it receives (a string or a `Path`, or with `field=` an item holding one)
  becomes a `FileInfo` with `path`, `name`, `size` in bytes, `modified` (an
  ISO 8601 timestamp) and `is_dir`, taken from `os.stat` alone, so binary
  and unreadable files are described too; `set_as=` attaches it to the item
  instead. A path that does not exist raises `FileNotFoundError`. "List the
  files in a folder with their sizes" is now
  `INPUT FROM echo[data="~/Documents"] | listFiles | fileInfo | print`.
  It declares a path in and a `FileInfo` out, so the catalog and the
  Composer offer it after `listFiles`.
- **New: `listFiles[recursive=True]`** lists every file beneath a folder
  given without wildcards, not only its top level, so a folder chosen at run
  time can be walked without building glob syntax in a lambda:
  `INPUT FROM askFile[directory=True] | listFiles[recursive=True, files_only=True]`.
  The default is `False`, so existing scripts behave as before, and a
  pattern that already has wildcards is used as written.
- **New: `writeCsv`, the counterpart of `readcsv`.** It writes each item as a
  row of a CSV file through Python's `csv` module, so values containing
  commas, quotes or newlines survive a round trip through `readcsv`, and
  passes every item through unchanged. `fields` names the columns in order (a
  comma-separated string in ChatterLang, a list in Python; dotted paths
  reach nested values, from dictionaries or objects); left out, the columns
  are the keys of the first item. `header=False` drops the header row,
  `delimiter="\t"` writes TSV for `readtsv`, and `fail_on_missing=False` with
  `default` fills in fields an item lacks. Like `writeString`, it opens the
  file only when there is something to write, so an upstream failure leaves
  an existing file intact. It declares that it emits the items it receives
  and reads each of `fields` from them, so the type check, the catalog and
  the Composer report a column the incoming items lack (a mismatch, or only
  possible with `fail_on_missing=False`), and `fname` is a path parameter.
  Example: `| readcsv | writeCsv[fname="names.csv", fields="name,city"]`.
- **Docs: `lambda` and `lambdaFilter` say what an expression can and cannot
  use, and `listFiles` says its items are strings.** The reference entries of
  the two expression segments now list the available built-ins and the
  pieces of text that are refused (generated from the tables `compileLambda`
  checks, so they cannot drift), state that no modules are available and an
  expression therefore cannot touch the file system, and show
  `item.endswith(('.txt', '.md'))` for matching several extensions and the
  `field=` parameter for a field whose name is refused (`filename`).
  `listFiles` states that each path is a plain `str`, not a `pathlib.Path`,
  and points to `fileInfo` for size and modification time. The Composer help
  has a new page, "Python expressions in a step", saying the same. No
  behaviour changes.
- **Fixed: `item` and dictionary keys are visible inside comprehensions,
  generator expressions and nested lambdas** in `lambda`, `lambdaFilter` and
  the other segments built on `compileLambda`. An expression such as
  `any(item.endswith(e) for e in ['.txt', '.md'])` used to compile and then
  fail on every item with `NameError: name 'item' is not defined`. Only
  expressions that raised before behave differently; a dictionary key still
  shadows a built-in or `item` of the same name.

## 1.5.0a6 (2026-12-13)

- **New: list the models your LLM sources offer.** The `listModels` source
  emits one record per model (`source`, `model`, `capabilities`), and
  `talkpipe.llm.model_listing.list_models()` returns the same list in
  Python. `source` restricts it to one provider and `kind` to
  `"completion"` or `"embedding"` models. Ollama reports what each model
  does; OpenAI does not, so its models are listed under both kinds. A
  source that cannot be reached is left out with a warning
  (`fail_on_error=True` raises instead). Adapters gain an optional
  `list_models` classmethod; an adapter without it keeps working and is
  left out of the listing.
- **The ChatterLang Composer lets you pick a provider and a model from a
  list.** The `source` and `model` fields of a model step (and the
  embedding ones of the RAG and vector database segments) have a ▾ button
  that lists the registered providers, or the models of the step's
  provider. The models are looked up in the background; when a provider
  cannot list them (no API key, server not running), the list says why.
  Typing a name works as before, and an empty field still uses your
  settings. The provider field now comes before the model field, since
  which models can be chosen depends on the provider.

## 1.5.0a5 (2026-12-11)

- `chatterlang_composer`, run in an installation without the `composer`
  extra, now says so: that the Composer is an optional part of talkpipe,
  that this installation was made without the extra, and the command that
  adds it. Before, it said that PySide6 was not installed, which read like
  a broken install.
- **Fixed: `debounce` and `threaded` emitted nothing when another step
  followed them.** Since 1.5.0a1 both failed on their worker thread
  (`greenlet.error: Cannot switch to a different thread`) and the pipeline
  ended normally with no output, in ChatterLang and the pipe API alike. A
  segment may now read its input on a thread of its own with a step after
  it; signals it does not process are still passed on, ahead of its next
  output.
- `debounce` and `threaded` raise an exception from the steps before them
  instead of ending the stream early without a word.
- **Renamed: the `gauge` and `progress` segments are now `showGauge` and
  `showProgress`, and `showTable`'s `fields` is now `field_list`.** The
  display segments now share the `show` prefix with `showTable` and
  `showImage`, and `field_list` is what `print`, `toDict` and `formatItem`
  call a list of fields. The widget names given to `show` (`"gauge"`,
  `"progress"`) are unchanged. 1.5.0a4 shipped the old names; scripts that
  use them need the new ones.
- `register_widget` can now give a built-in question (`"text"`, `"choice"`,
  …) a `parse` of its own. Before, the built-in check of the answer ran
  instead and the `parse` passed was ignored.
- **The ChatterLang Composer does much less on each keystroke and
  selection.** It used to repeat this work on every change; now:
  - The component list redraws only when what it shows has changed. The
    status dots are drawn once instead of about 200 times per change.
  - Links are redrawn when their own steps move or their selection changes,
    not on every paint.
  - What can come before a step is worked out once per step and
    parameters, as what can follow one already was.
  - The Settings page reads the configuration file once per reload instead
    of at each keystroke.
  - The help search reads its pages once.
  - The Export pane writes the workflow out only while it is in view.
  - A Dashboard table takes a large batch of rows at once instead of one
    row at a time.
  - The Script panel keeps its scroll position while you edit a step.
- The Composer no longer has a mode for a talkpipe without type
  information (`components.has_type_information`, the notice above the
  canvas, `MainWindow.typed`). talkpipe always includes it, so that code
  could never run.
- A newline or control character in a module path no longer breaks the
  Composer's compose-file export: its YAML strings are now fully escaped.

## 1.5.0a4 (2026-12-10)

- **Sources and segments can ask the user something and show them
  something, wherever the pipeline runs.** A component calls `ask` or `show`
  (`talkpipe.pipe.interact`) and the host of the process decides how that
  looks. In the ChatterLang Composer a question is a dialog and a display is
  drawn on a new **Dashboard** tab beside Output; from a command line a
  question is a typed line and a display is text on standard error, so
  standard output stays the pipeline's.
  - New sources `askFile`, `askUrl`, `askText` and `askChoice`, and new
    segments `gauge`, `progress`, `showTable`, `showImage` and `saveAs`.
  - An asking component takes a `key` and a `default`: a configuration
    value under that key answers in place of a person, the default is used
    when nobody is there to ask, and with neither the run fails saying
    which key to set instead of waiting on a prompt nobody sees.
  - `register_widget` declares a new kind of question or display with a
    text form every host can use; a Composer plugin can draw it better with
    `composer.add_widget`. `InteractionHost` and `set_host` are for a new
    place to interact. `@declare_interaction` marks a component, and
    `catalog.signature_of(...).interacts` reports it.
  - In the Composer, the `prompt` source asks for its lines the same way.
    It behaves as before in a terminal.
  - Five Composer recipes show them and need no model, no outside service
    and no network: *Greet by name* (`askText`), *Pick from a list*
    (`askChoice`), *Count the words of a file you choose* (`askFile`,
    `showTable`), *Watch a gauge and a progress bar* (`progress`, `gauge`)
    and *Fill a table and save it* (`showTable`, `saveAs`). The Composer's
    help has a page on them, *What a run asks and shows*.
  - *Index files for word search* asks for the folder to index (`askFile`
    with `directory=True`) instead of reading a fixed `docs/*.md`, and
    shows on the Dashboard how many files it has found and how many
    entries it has indexed (`progress`).
- **A parameter that is a path or a web address can be chosen, or asked at
  each run, in the Composer.** Such a parameter has a **…** button in the
  step's form: choose a file or a folder, or pick *Ask each run* to get a
  dialog every time Run is pressed. `catalog.parameters_of` reports a
  parameter's `format` (`"path"`, `"url"` or empty), and the file-name
  parameters of `writeString`, `writePickle`, `indexFTS`, `searchFTS` and
  `prompt` are now annotated `PathStr`.
- **The release process is split into preparation and publication.**
  RELEASING.md and the release checklist now separate what an agent does
  before a tag exists (changelog, tests, scans, build, fresh install, the
  Composer check, every step of every tutorial with a real model, the
  documentation examples, the container) from what a person does (tag, push,
  advance `stable`, publish). They also say where each kind of release may
  be tagged: an alpha on `main` or a feature branch, a beta or release
  candidate on `main` only, a final release on `main` with `stable` advanced
  to it. Security hotfixes are unchanged.
- **Composer recipes that need nothing set up.** The Recipes tab now
  starts with eight workflows that use no model, no outside service and no
  network, so they run as soon as they are on the canvas: *Filter and
  format numbers*, *Tidy and deduplicate text*, *Count words as you type*,
  *Find files that mention a word*, *Index files for word search* and
  *Search your files* (full-text search with `indexFTS` and `searchFTS`),
  *Two branches side by side* (a fork) and *Double in a loop* (a loop and
  a variable). The recipes that use a model follow them, unchanged.
- **Smaller fixes to asking and showing.**
  - The Composer's Serve asks the parameters set to *Ask each run*, once
    when it is pressed, and gives the server the answers; such a workflow
    used to fail to start with an unknown configuration value.
  - A Composer run that prints nothing because a question was cancelled
    says so, rather than suggesting the workflow lacks a print step.
  - From a command line, a gauge and a progress count in the same run are
    drawn side by side on the one line they share; the last one drawn used
    to hide the others.
  - `askChoice` names its choices when an answer will not do, typed or
    from its configuration key (`'Green' is not a choice: type one of red,
    green, blue, or its number from 1 to 3`).
  - An optional path or web-address parameter, such as `askFile`'s
    `default`, reads `str | None` in `chatterlang_reference_browser` and
    in `catalog.parameters_of`, not its typing internals; its `format` key
    says which it is.
  - The README and the documentation hub point to the steps that ask and
    show; the `chatterlang_script` reference has a section on them; and
    *Extending TalkPipe* names their module for the Pipe API
    (`talkpipe.pipe.interactive`), says what a host's `ask` is given, and
    tests a component with a host that answers from a list.
    *Declared input and output types* lists every key `parameters_of`
    returns.
  - From a command line, output printed while a gauge or a progress count
    is on the terminal goes above its line, which is drawn again below it;
    the printed item used to land on the end of the line (`Done: 1 of 51`
    for 1 of 5, then `1`).
  - `chatterlang_serve` never asks a question at the server's terminal: a
    step that asks takes its key or its default, as in a served Composer
    workflow, instead of holding the request until someone typed at the
    server.
  - A question left unanswered by a component that does not catch
    `InteractionCancelled` reports `The question 'Name' was not answered
    (cancelled).` rather than the bare widget name (`Error: text`).
  - `ask("choice", options=...)` takes the options as a comma-separated
    string too, as `askChoice` does; such a string used to offer its
    characters one by one.
  - `@declare_interaction` refuses a word other than `"asks"` or `"shows"`
    with a `ValueError`, rather than letting the component pass for one that
    neither asks nor shows; a host without an `ask` method says what to add
    (or to set `can_ask = False`) instead of a bare `NotImplementedError`.
  - `showImage` says it takes an image that `loadImage` read where it said
    "a loaded image", and `saveAs` says that each run, so each served
    submission, writes its file anew.
  - The documentation says what a served workflow does with steps that ask
    and show (in the `chatterlang_serve` reference and the Composer's), how
    to declare a display widget and a host with nobody to ask, which kind a
    component that both asks and shows declares, where `interacts` is in
    *Declared input and output types*, and the Pipe API import beside the
    Composer's ask-and-show section. The ChatterLang reference points to
    the Composer instead of the deprecated Workbench.

- **Structured answers from Ollama's cloud models.** `llmScore`,
  `llmBinaryAnswer`, `llmExtractTerms` and any `llmPrompt` with an
  `output_format` failed with a validation error ("Input should be an
  object") on models such as `gpt-oss:120b-cloud`, which ignore the JSON
  schema Ollama sends with the request and answer in prose or with a bare
  number. With an `output_format`, the Ollama adapter now also asks for the
  JSON object in the system prompt, as the Anthropic adapter already did.
  This fixes the *Score and keep the best* recipe with those models.

- **Security: raised dependency floors** because advisories now cover the
  old floors: `lxml_html_clean>=0.4.7` (<=0.4.6 has two advisories) and
  `filelock>=4.3.0` (<4.3.0 has known advisories) in the `dev` and
  `model2vec` extras. An environment that pins an older `lxml_html_clean`
  has to move up to install this release.

## 1.5.0a3 (2026-12-08)

The third alpha of the ChatterLang Composer and declared input and output
types: several workflows open at once in tabs, File ▸ Open Recent, and a
way to test a step's outside service (a model) before running. Install it
with `pip install --pre "talkpipe[all]"`.

- **A step that relies on an outside service can be tested from the
  Composer.** The model steps (`llmPrompt`, `llmScore`, `llmExtractTerms`,
  `llmBinaryAnswer`, `llmVisionPrompt`, `llmEmbed`) carry a mark on their
  corner: a yellow caution sign until the step is tested, a green tick when
  the model answered, and the red exclamation mark, already shown for a
  missing parameter, when the test failed (the reason is listed under
  Problems). Clicking the mark tests that step, as does Run ▸ Test Selected
  Step (F7); Run ▸ Test All Steps (Shift+F7) tests every one and is greyed
  out when the workflow has none. Nothing is tested unless asked, since a
  test sends the provider a small request, and an untested or failed step
  can still be run. A result is kept until the model, the provider, the
  settings or the extra modules change, and is not saved with the workflow.
  A component of your own gets the mark by declaring a check:
  `@declare_check(function, depends_on=(...))` from the new
  `talkpipe.pipe.check`, where the function receives the step's parameters
  and raises `CheckFailed` with the reason. `talkpipe.catalog` gains
  `check_params`, `check_component` and `check_step` to list and run
  checks from Python.

- **The Composer's File menu has Open Recent.** It lists the last ten
  workflows and tab groups opened or saved, the latest first, and opens
  the one chosen in a tab like File ▸ Open. A tab group is listed once,
  not each of its workflows; a file that has been moved or deleted is
  reported and taken off the list, and Clear Menu empties it. The list is
  kept with the Composer's other settings.

- **The Composer holds several workflows at once, in tabs.** Each tab has
  its own canvas, file, name, undo history, input and output. File ▸ New
  starts a workflow in a new tab and File ▸ Open opens each chosen file in
  one (several can be chosen; `chatterlang_composer a.tpflow b.tpflow` does
  the same); they used to replace what was on the canvas. Double-clicking
  a tab names its workflow, and the name is saved in the `.tpflow` file.
  Each tab runs on its own, so one workflow can be served while another
  runs: a running tab is marked ▶ (⇄ when served) with its name in green,
  and the status bar lists what is running from any tab. File ▸ Save Tab
  Group writes a `.tpgroup` file listing the open workflows, and opening it
  opens them all. For plugins, `Composer` reads and edits the tab in front;
  `MainWindow.new_workflow()` and `load()` still replace the workflow of
  that tab, and `new_tab()` and `open_file()` are the new ones.

## 1.5.0a2 (2026-12-07)

The second alpha of the ChatterLang Composer and declared input and output
types: a faster-feeling start, `prompt` under Run on Windows, and the
common output steps listed first. Install it with
`pip install --pre "talkpipe[all]"`.

- **The Composer's Run works with `prompt` on Windows.** A workflow that
  starts with the `prompt` source printed nothing there: prompt_toolkit on
  Windows reads the console's keyboard whatever standard input is, so the
  lines typed into the Composer never arrived. The process behind Run now
  has `prompt` read plain lines from its standard input on every platform,
  and reads and writes UTF-8.
- **The Composer's splash screen shows how far starting has got.**
  Reading every registered source and segment imports all of them, which
  takes seconds and used to happen with nothing painted, so the application
  looked blocked or greyed out. `chatterlang_composer` now reads them on a
  background thread while the splash screen stays up with a progress bar
  along its bottom and "Loading sources and segments: n of m"; the window
  opens when they are all read. The time spent reading counts towards the
  splash's minimum, and a click dismisses it only once reading is done.
  With `--no-splash` the window appears when everything is read, as before.
- **The Composer lists `print`, `diagPrint` and `firstN` with the best
  fits.** They are useful after any step, but as segments that take
  anything they were pale green and far down the component list. They are
  now bold green after every step, including one whose output type is not
  known.

## 1.5.0a1 (2026-12-05)

An alpha of the ChatterLang Composer and declared input and output types.
Install it with `pip install --pre "talkpipe[all]"`.

- **The release process tries the Composer with a model.** RELEASING.md
  and the release checklist add a step: build a pipeline that calls an LLM
  in `chatterlang_composer`, run it, export the script and run that with
  `chatterlang_script`. `scripts/composer_llm_check.py` does the same
  offscreen through the Composer's own window and API, for a release run
  without a display. Alpha tags (`vX.Y.ZaN`) and pre-releases tagged on a
  feature branch are documented.
- **`chatterlang_serve` shows talkpipe's warnings.** It set up no logging,
  so the type check's warnings about the served script, the warning for a
  file pattern that matches nothing, and output asked for with
  `logger_levels` (`TALKPIPE_logger_levels`) were all discarded. It now
  configures logging as `chatterlang_script` does.
- **The Composer's Serve says when the first step reads each whole
  submission.** A workflow tested with Run gets plain lines; served, a first
  step with no `field` set (an `llmPrompt`, say) is given the form's whole
  dictionary. The Serve output now names the step and the `field` to set.
  The Composer's problem for a component the install does not know suggests
  the closest names.
- **Defaults given in a component's decorator are shown.** A default set in
  `@segment(...)` or `@source(...)` (`scale`'s `multiplier=2`, `range`'s
  `lower=0` and `upper=10`, among others) was missing from
  `chatterlang_reference_browser`, `catalog.parameters_of` and the
  Composer's parameter form, so those parameters looked as if they had none.
- **Closer hints for misspellings.** A parameter a component does not take
  is answered with the valid name it is closest to (`modle` → "Did you mean
  'model'?") before the list of valid parameters, and
  `catalog.signature_of`, `catalog.parameters_of` and `catalog.can_precede`
  name the closest registered components in the `KeyError` for an unknown
  one.
- **A component's `description` in `talkpipe.catalog` is its docstring's
  whole first sentence**, so one that wraps onto a second line
  (`llmScore`'s) is no longer cut off mid-sentence.
- **An embedding error that is raised is no longer also logged**, so a
  missing provider extra or an unreachable server is reported once;
  `llmEmbed[fail_on_error=false]` still logs the items it skips.
- **Documentation:** `llmScore`'s help calls `source` the model provider;
  the model-configuration guide's `llmVisionPrompt` example passes a field
  name as `image_field`; Tutorial 1 names its index file
  `full_text_index.db` throughout; the Composer's help pages use the words
  "type check", "error" and "remote server" where they explain them, so its
  search finds them.

- **The Composer's compose export uses the image for the installed
  talkpipe**: the image tagged with its version for a release, `experimental`
  for a pre-release, and `latest` only for a development build. It always
  named `latest`, the newest final release, which lacks what a pre-release
  added.
- **`catalog.signature_of`, `catalog.sources()` and `catalog.segments()`
  describe each component**: the first line of its docstring, as
  `description` (also in `to_dict()`), so an agent choosing a source has
  something to read. `can_follow` and `emitted_type` raise `CompileError`
  for a script that does not parse, as they do for an unknown name, instead
  of answering as if nothing were known.
- **Compiling catches a required parameter left out of a function
  component.** A source or segment written as a decorated function
  (`splitText`, `regexReplace`, `echo`, and components of your own) that is
  not given a
  parameter it cannot run without now fails to compile with a
  `CompileError` naming it, as class-based components already did, instead
  of compiling and then failing with a `TypeError` when the pipeline runs.
  A script that compiled and ran before is unaffected.
- **`catalog.parameters_of(name)` lists a component's parameters** (name,
  type, default, description, whether it is required, and the configuration
  key that fills it in), what `chatterlang_reference_browser` shows, so a
  program or a model can fill in a candidate's parameters. `can_follow` and
  `emitted_type` now raise `CompileError`, with the closest names, for a
  script that names an unregistered component, instead of treating it as
  unknown and offering every segment after it. `CompileError` can be
  imported from `talkpipe.chatterlang`.
- **The types guide says more about building pipelines with an agent:**
  what the type check confirms and what it does not, constraining a small
  model's choice, keeping components with side effects (`deleteFile`,
  `writeString`, `sendEmail`, …) away from it, and catching the
  `CompileError`. The first lines of `llmPrompt`'s and `htmlToText`'s
  descriptions now say what they do, and `llmPrompt`'s names the
  `TALKPIPE_OLLAMA_SERVER_URL` variable.
- **The search guide uses SQLite full-text search.** *Reading, chunking and
  searching documents* now indexes and searches with `indexFTS` and
  `searchFTS` (one SQLite file, nothing to install) instead of the
  deprecated Whoosh segments, and says how to move a Whoosh script across.
- **The Composer clears the output of a workflow it replaces.** New, Open,
  Paste Script and Import Script with replace, and a recipe's *Replace
  workflow* no longer leave the previous workflow's run output under the
  new drawing. The Composer page also describes a variable's type after a
  loop as the composer shows it.

- **Catalog candidates say what else they need and what they do.** Each
  candidate from `catalog.can_follow` and `catalog.can_precede` now carries
  `required` (parameters it cannot be built without that its suggested
  parameters do not set, such as `system_prompt` for `llmScore`) and
  `description` (the first line of its docstring), both also in
  `to_dict()`. `describe_candidates` adds `[also needs …]` to such a line,
  and with `descriptions=True` ends each line with the description, so an
  agent choosing the next step can write a script that compiles.
- **Documentation leads with the Composer and the declared types.** The
  README opens with what TalkPipe is for, a new Composer screenshot, a
  section on pipelines that know their types (the check before running,
  what fits next, and `talkpipe.catalog` for agents), one-line hello-world
  examples that need no configuration, what the base install includes,
  `talkpipe[all]`, a `uv tool install` route for trying it out, and the layer diagram, now an SVG
  with the applications beside the three layers they draw on. The Composer
  is described as where a pipeline is designed and exported, with Run and
  Serve for testing. Getting started adds the type check, `can_follow` and
  a drag-and-drop start; the types guide shows an agent growing a pipeline
  one valid step at a time.
- **The install instructions say the new features need the pre-release.**
  The README, Getting started and the Composer page now say at each install
  step that the Composer, the type check and `talkpipe.catalog` come only
  with the pre-release until it is final (`pip install --pre`, `uv tool
  install --prerelease allow`): a plain install gets the previous release,
  which has none of them and no `composer` extra.
- **The catalog's candidates are documented in full.** The types guide now
  describes a candidate's `specific` (made for the upstream's items, the
  composer's bold green; the quickest filter for a list handed to a model),
  `note`, `aliases` and `kind`, the order candidates come in, and
  `catalog.can_precede` for what can come before a step. It also says that
  `chatterlang()` holds only the parameters that make a candidate fit, so a
  segment with a required parameter of its own (`llmExtractTerms`'s
  `system_prompt`) must be given it before the script compiles. Getting
  started shows how to print a candidate's `emits` as text.
- **Composer recipes say where their models come from.** *Ask a model*,
  *Index documents for search* and *Ask your documents* now name the
  Edit ▸ Settings keys (or the step parameters) that choose the language
  and embedding models, instead of a default model that a new install does
  not have.
- **Declared types match what the components do.** An audit of every
  source and segment found a few declarations that said less than the code:
  `fillNull`, `regexReplace` on a field, `makeVectorDatabase`, and
  `addToLanceDB` without `metadata_field_list` work only on dictionaries and now say so, so the type check and the
  composer flag them after a step that emits text. `downloadImageURL` says
  it can give `None` (with `fail_on_error=False`), `indexWhoosh` with
  `yield_doc` says it yields a dictionary, and `reduceTSNE` declares the
  array it emits. `print` and `log` no longer annotate their items as
  integers, and the docstrings of `writeString`, `writePickle` and
  `describe` now say what they emit.
- **Fixed: `fileExistsFilter` works on objects.** It read the path with
  `item.get`, so after `readFile` (whose items are `ExtractionResult`
  objects) it failed with an `AttributeError` although its declaration said
  it fits. It now reads the field as `deleteFile` does; dictionaries behave
  as before.

- **Deprecated, to become errors in TalkPipe 2.0:** a fractional `LOOP`
  count (`LOOP 2.7 TIMES`, which runs twice) and an unknown option in an
  inline `fork([...] ...)` now raise a `DeprecationWarning`, also logged,
  naming the line and column or the option. Both still compile as before.
  Also announced: in 2.0 a `TALKPIPE_*` environment value written as a plain
  decimal number (`3`, `0.5`) becomes a number instead of text; code that
  needs text should convert with `str()`.

- **Fixed: signals reach every step of a longer pipeline.** A segment that
  does not process signals is meant to pass them on, but in a chain of three
  or more steps (`a | b | c`, and every ChatterLang script of that length)
  the middle steps dropped them, so a `Flush` from `flushN` or `flushT`, or a
  signal from your own source, never reached a signal-aware step behind an
  ordinary one. Adding a step to a pipeline with `|` now links it to the
  step before, as `segment | segment` always did. The last step still keeps
  signals out of a pipeline's results.
- **`super().__init__(process_signals=True)` works** in a class-based
  segment or source, as the signals documentation shows; the base classes
  rejected the keyword.
- **Fixed: rows of one file no longer run together in `processDocuments`
  and `makevectordatabase`.** The rows of a csv, tsv or jsonl file are
  chunked one after another and joined without a separator, so the last word
  of a row ran into the first word of the next (`2011name: Tomas`). Each row
  now starts on a new line. Single-text files are stored exactly as before.
- **`listFiles` warns when a pattern matches nothing**, naming the pattern
  and, for a relative one, the directory it was resolved from. A misspelled
  folder or a script run from another directory used to produce nothing
  without a word.
- **A missing file is reported once.** `readFile` logged a path that does
  not exist both as an error and as a skipped-file warning; the warning
  remains.
- **Composer: a step that lacks a required parameter no longer reads
  "default settings"** above its "! needs …" line; it reads "settings
  needed".
- **Composer: the Compose service export mounts a relative module file.**
  A module named `mymod.py` was written as the volume `mymod.py:/app/…`,
  which compose reads as the name of a volume; it is now `./mymod.py`.
- **Composer: a Python (pipe API) export that falls back to compiling the
  script no longer imports the classes it does not use.**
- **`chatterlang_reference_browser` keeps parameter tables readable**: the
  type column is capped in width, so one long annotation no longer widens
  every line, and a blank default (a delimiter of `" "`) is shown quoted.
- **`makevectordatabase --help` and `processDocuments` explain the sizes**:
  a stored passage is `--shingle_size` chunks of `--chunk_size` characters,
  about 900 characters with the defaults, overlapping by `--overlap` chunks.
- **Docs:** a new guide, *Reading, chunking and searching documents*: listing
  a folder (recursively with `**`), what `readFile` reads from each format
  and the extras it needs, the fields it emits, cutting text into passages
  and choosing the sizes, keyword search with Whoosh, building and querying
  a LanceDB database from a script, and a RAG answer; linked from the README
  and the documentation hub. The makevectordatabase guide lists
  `--shingle_size`/`--overlap` and every supported file type, says a folder
  works, shows the `prompt` field of the serverag API, says the search
  segments need the embedding model named, and suggests a smaller `--limit`
  for small models. `processDocuments` takes patterns itself and should not
  follow `listFiles` (a folder would be read twice). The chatterlang_serve
  reference has a Python client example and says what a script receives,
  how the form encodes numbers and checkboxes, that form defaults are not
  applied to API calls, that a script with its own source ignores what is
  posted, and what a failing script returns (500). The signals page
  describes what the code does; the pipe API page warns that the `fork()`
  helper defaults to round-robin, says how branches run and fail, that a
  bare source has no `as_function`, and its first end-to-end example takes
  the file paths it is called with. The composer docs and help say that
  relative paths are resolved from where the composer or the export runs,
  and that the Compose service does not mount the data a step reads.
  `readFile`'s docstring lists the formats it reads.

- **Fixed: a file-only configuration read no longer hides the environment.**
  `get_config(ignore_env=True)` stored its result as the cached
  configuration, so every later `get_config()` in the process missed all
  `TALKPIPE_*` variables. In the composer this happened on closing Edit ▸
  Settings: a value set "for this session" showed as not set in the step
  form. A file-only read is now made fresh each time and never cached.
- **`--name=value` works on the command line** wherever `--name value` sets
  a configuration value for `$name` (`chatterlang_script`,
  `chatterlang_serve`). It used to become a flag called `name=value`, so the
  value was silently ignored. `chatterlang_script --help` now mentions
  these values.
- **Fixed: Paste Script and Import Script keep a quoted-text source whole.**
  `INPUT FROM "Hello, World!"` (and `INPUT FROM $key`) became
  `echo[data=...]`, which split the text at its commas. It now becomes
  `echo[data=..., delimiter=""]`, and a step's form shows that value as
  `""` and keeps it (typing `""` sets an empty text value; an empty field
  is still "not set").
- **`echo[delimiter=""]` emits the string whole.** The documented way,
  `delimiter=None`, cannot be written in ChatterLang; an empty delimiter
  used to fail with "empty separator".
- **A missing field is no longer silent in `llmPrompt` and `concat`.** A
  misspelled `field` (`readFile | llmPrompt[field="contents"]`) sent the
  model the text `None`, and `concat` wrote `None` into its result, without
  a word. Both still do, for compatibility, but log a warning naming the
  field and the item's type.
- **Clearer ChatterLang errors.** A syntax error now gets a hint for a
  backslash before a quote (strings have no escapes; double the quote), for
  `LOOP` followed by a constant or `$key` (it takes a number written in the
  script), and for keywords written in lower case. `INPUT FROM name` where
  `name` is a `CONST` says it is a constant, and reading an unset
  `@variable` suggests a stored one with a similar name.
- **Clearer type-check messages.** A segment that needs a number and
  receives text is told to `cast[cast_type="int"]` first; a plain string
  where a path or web address is wanted is described as "may or may not
  be that", with the `cast` that settles it, instead of reading like a
  definite mismatch.
- **Composer: `cast` is no longer called undeclared.** A component whose
  types depend on a required parameter not yet set is shown as emitting
  "depends on cast_type" instead of "does not declare its input or output
  types"; `catalog.can_follow` gives the same note.
- **Composer: Settings refuses a key that cannot be a `$name`** (one with a
  space, say) with a message saying so, instead of blaming the file.
- **Composer: the Python export forms say where each `$key` comes from**, as
  the shell command already did.
- **Docs:** ChatterLang's quoting rules (both quote kinds, a doubled quote
  for a quote inside, no backslash escapes), that keywords are capitals,
  that `LOOP` takes a literal number, and the `snippet` segment (whose
  documentation now names its real parameter, `script_source`); that a
  value from the environment is always text; the composer's Run feeds
  plain text lines, and a key of your own is saved as text; the composer
  help agrees with Settings about provider keys; `chatterlang_script`'s
  standard-input example names a model; the pipe API decorator examples run
  as written; a reference docstring example no longer uses `->` as an arrow.
- **Fixed: a dictionary field named like a dict method is read as the
  field.** `field`, `field_list` and the other field paths looked up an
  attribute before the dictionary key, so a field called `items`, `keys` or
  `values` gave the method's result instead of its value, and one called
  `clear` emptied the item. A dictionary's own key now comes first;
  attributes still serve objects, and dictionaries that lack the key.
- **Fixed: `@segment` and `@source` without parentheses take the
  function's parameters**, as the documentation says and as `@field_segment`
  already did. `@segment def repeat(items, times=2)` used to accept only
  `process_metadata`, so `repeat(times=3)` and `| repeat[times=3]` failed.
  Functions with no parameters of their own are built as before.
- **Composer: Export includes the module files from Settings.** A workflow
  whose components come from a module named under Edit ▸ Settings ▸ Extra
  modules ran in the composer but exported without it, so the shell command
  and the Python files failed with "not found". Every export form now loads
  the same modules Run and Serve use.
- **Composer: a plain dictionary no longer marks `loadImage` as made for
  it.** After a step that emits dictionaries of unknown values (CSV rows, a
  source of your own) the component list showed `loadImage` in bold green,
  because such a dictionary might be an `ImageResult`; it is now listed as
  one of the segments that take the item. `catalog.can_follow` reports the
  same.
- **Reading a variable nothing was stored in says so.** `INPUT FROM @name`
  before any pipeline ran `| @name` failed with `Error: 'name'`, blamed on
  the next segment. It now names the variable and the fix, and is reported
  as raised in the variable source. The error is still a `KeyError`.
- **Clearer messages and help.** `as_function(single_out=True)` says what to
  change when the pipeline emits other than one item;
  `chatterlang_reference_browser --help` prints its usage instead of
  starting the browser; `listFiles` documents that its patterns are its
  input items, with ChatterLang and pipe API examples.
- **Docs:** pointing `source="openai"` at a local OpenAI-compatible server
  needs `OPENAI_API_KEY` set to a placeholder; the composer help no longer
  lists `None` as a ChatterLang value; the composer page says exports carry
  the module files; pointers to the deprecated workbench now lead to the
  composer; a protocol example's output is corrected.
- **Fixed: an embedding step with no provider or model configured now says
  what to set.** `llmEmbed` (and the RAG and vector database segments built
  on it) reported a missing provider as `Source 'None' is not supported`,
  and a missing model only on the first item, as the Ollama client's own
  validation error. Both are now a `ValueError` when the segment is built,
  naming the parameter and the `default_embedding_model_source` /
  `default_embedding_model_name` settings. model2vec, which has a default
  model, is unchanged.
- **The `rss` source warns when it cannot read the feed.** An HTTP error or
  a document that is not a feed is logged as a warning instead of looking
  like a feed with nothing new; `poll_interval_minutes=-1` (one poll, then
  the run ends) is now described on the parameter.
- **`ragToText`, `ragToBinaryAnswer` and `ragToScore` declare that they need
  a dictionary or object item**, whatever `content_field` is, since they
  keep what they retrieve on the item. Tools that read the declared types
  (the composer, `catalog.can_follow`) now mark them as not fitting after a
  step that emits plain text, which fails at run time.
- **Composer fixes.** A step added by dragging it onto the canvas or by
  double-clicking it in the component list brings the Selected step panel
  to the front, as a click on a step does, so its form is showing (the
  Recipes tab stayed in front). The *Ask your documents* recipe wraps the
  typed question with `toDict` before `ragToText` (it failed on every
  question), and the *News feed digest* recipe polls its feed once and
  finishes instead of waiting ten minutes for the next poll.
- **Docs:** the quickstart no longer says `serverag` needs the embedding
  flags (it uses the ones the database records); the composer page says how
  to install and start it at the top.
- **Fixed: every request to `chatterlang_serve`, the workbench and the other
  FastAPI apps failed in a fresh install** with `TypeError: get_logger()
  takes 1 positional argument`. opentelemetry-api 1.46.0, which FastAPI
  installs, changed a call signature FastAPI still uses. talkpipe now
  requires `opentelemetry-api<1.46` until a FastAPI release fixes the call.
- **New: ChatterLang Composer, a desktop workflow builder**
  (`chatterlang_composer`, code in `talkpipe.app.composer`). Sources and
  segments are dragged onto a canvas and linked into pipelines; the
  component list marks which segments fit after the selected step, from the
  declared input and output types; a form edits parameters; forks, loops
  and variables are drawn; Run and Serve work from the window; an existing
  script can be pasted or imported. It needs PySide6, which only the new
  **`composer` extra** installs: `pip install "talkpipe[composer]"`. It is
  also part of `all`, so `pip install "talkpipe[all]"` now brings PySide6
  (Qt, a few hundred megabytes); the container image lists the other extras
  and stays without it.
  Without it the command is present and says what to install. See
  `docs/api-reference/chatterlang-composer.md`. It starts behind a splash
  screen with the talkpipe logo (`--no-splash` skips it). The canvas has Tidy, zoom and
  Fit buttons in its bottom right corner, and zooms from them, the View menu (Ctrl++, Ctrl+-, Ctrl+0), Ctrl with the wheel, or a
  trackpad pinch. It is drawn in light colours
  whatever the desktop's theme, so a dark desktop does not leave light text
  on its light panels.
- **Composer plugins.** A package can add to the composer through the
  `talkpipe.composer.plugins` entry-point group: a callable that receives
  the window's `Composer` (`talkpipe.app.composer.api`), which reads the
  workflow (script, steps with their types and problems, what fits after a
  step), edits it through the same checked, undoable paths as the window
  (add, link, set parameters, remove, import a script), runs it and listens
  for changes, and adds panels (`add_pane`, by default a tab beside the
  Selected step panel, or a column of its own with `area="column"`) and
  Plugins-menu entries. A plugin's panel is listed in the View menu and the
  Plugins menu, to show again once closed. A failing plugin is listed under
  Problems; `--no-plugins` or `TALKPIPE_COMPOSER_NO_PLUGINS=1` starts
  without any.
- **Strings that are file paths or web addresses can say so.** `PathStr`
  and `UrlStr` (`talkpipe.pipe.signature`) are `Annotated[str, ...]`: the
  values stay ordinary strings and no pipeline fails a check over them: a
  plain string where a path or a web address is wanted is "possible", which
  tools show as doubtful and the compiler does not report.
  `cast[cast_type="path"]` (also `"url"`, `"link"`) says which kind a string
  is. `listFiles`, the file readers,
  `ExtractionResult.source`, `downloadURL` and an RSS entry's `link` use
  them, so types read `path` and `url`, and `catalog.can_follow` points a
  file reader at the field that is a path (`readcsv[field="source"]` after
  `readFile`) instead of at the text. A segment that wants a path is no
  longer pointed at prose when no field is one. `fileExistsFilter` and
  `deleteFile` now declare the field they read.
- **A parameter can name the configuration key that fills it in**:
  `ConfiguredBy("default_model_name")` after the description in its
  `Annotated[...]`. It shows as `configured_by` in `/api/reference` and in
  the generated reference. A second argument gives the component's own
  value for when the key is not set (`configured_default`). Every built-in
  parameter that reads the configuration is marked: models and sources,
  timeouts, e-mail, MongoDB, the RSS feed address, the download user agent.
- **Segments declare the fields their parameters make them read**:
  `print`, `log`, `hash`, `toDict`, `setAs`, `formatItem`, `concat`,
  `longestStr`, `fillTemplate` (every `{field}` of the template),
  `sendEmail`, `writeString`, `writePickle`, `mongoInsert`, `indexWhoosh`,
  `addToLanceDB`, `makeVectorDatabase`, `llmVisionPrompt`, `debounce`,
  `shingleText`, `lambdaFilter`, `makeLists`, `diagPrint`,
  `distinctBloomFilter` and `appendRagSources`. A field that is not there
  is a type mismatch where the segment would fail and only "possible"
  where it carries on (`Requires(..., lenient=True)`). `also_reads` and
  `need_each` (`talkpipe.pipe.signature`) declare such fields in one line.
  As with every type mismatch, the default is a warning at compile time.
- **`catalog.can_follow` tells a segment that asks for what arrives from
  one that takes anything** (`Candidate.specific`), and lists the former
  first.
- **`catalog.can_precede(segment, **params)`** answers the other direction
  of `can_follow`: the sources and segments whose items a segment can take.
  A number or a record where a `Path` is wanted is now a definite mismatch
  (it was "possible"); a `str` there is still only doubtful. A path or web
  address found in a metadata field is no longer reported as doubtful.
- **The composer's "Python function" export compiles the workflow's
  ChatterLang script** (`pipeline = compile(SCRIPT)`) and makes `run` of it
  with `as_function`, whatever the workflow's shape. "Python (pipe API)"
  remains the form written with talkpipe's classes and `|`.
- **A requirement can say the component converts its input**
  (`need(..., converts=True)`, `field_io(..., converts=True)`): the type is
  what the component is made for, and nothing else is a mismatch. The
  `llmPrompt` family and `llmEmbed`, which call `str` on their item, now
  declare `str` this way, so they count as made for text (bold green in the
  composer after a step that emits text, and text-emitting components are
  bold green before them) while still taking anything.
- **The composer's component list can show what can come before a step**
  ("What can come before" / "What can follow" above the list): select a
  segment and the sources and segments that emit what it needs are marked,
  and a double click puts one in front of it. With no step selected the
  list is about the last step of the pipeline (the first, for what can
  come before), and a double click adds there; it used to add an unlinked
  step.
- **The composer marks a step whose required parameters are not all set**:
  a light red border, a red ! on its corner, and the names of the
  parameters on the step. It was an amber outline, the same as a doubtful
  type.
- **The composer uses all of it.** The component list shows segments made
  for the selected step's items in bold green, those that take anything in
  pale green, and a file reader after a plain string in amber. A step's
  form shows the configured value in
  an empty field and says which parameters the settings already cover; the
  parameters that point a step at its input are also filled in when a link
  is made by hand.
- **The composer has built-in help** (Help ▸ Composer Help, F1): fifteen
  short pages, eight on the composer and seven on talkpipe itself (the
  ideas, ChatterLang on one page, items and fields, the components worth
  knowing, calling a workflow from Python, components of your own), with a
  search box. Hovering over a parameter in the Selected step panel shows its
  description, type and default, also for `field` and `set_as` where a
  component does not document them. The Recipes tab is in front when the
  composer opens (`Composer.add_pane(..., front=True)`).
- **The composer comes with two plugins**, each a tab beside the Selected
  step panel (`talkpipe.app.composer.builtin`, declared in the
  `talkpipe.composer.plugins` entry points like any other plugin).
  **Recipes** puts a starter workflow on the canvas in one undoable step.
  **Export** shows the workflow as a ChatterLang script, pipe-API Python, a
  Python function (the pipeline, then optionally `run`, made of it with
  `as_function` with its `single_in` and `single_out` to choose, and an
  example of calling it), a `chatterlang_script` command or a compose
  service, to copy or save. `Composer.path()` gives the file the workflow
  was opened from or saved to.
- **The composer's Settings window shows and changes talkpipe's
  configuration** (Edit ▸ Settings, the TalkPipe configuration page). It
  lists `~/.talkpipe.toml`, the `TALKPIPE_*` environment variables and the
  settings talkpipe documents, with what each is for and values to try, and
  the `$key`s the open workflow reads. A value is saved to the file (only
  that key's line is rewritten) or set as an environment variable for the
  session, which the workflows the composer runs inherit.
- **Deprecated: `chatterlang_workbench`.** It keeps working and is still
  installed, but prints a deprecation notice on start (and raises a
  `DeprecationWarning` from `main()`), gets no new features and will be
  removed in a future release. Use `chatterlang_composer`.
- **New: full-text search on SQLite FTS5.** `indexFTS` and `searchFTS`
  (`talkpipe.search.sqlite_fts`) keep a full-text index in one SQLite file;
  SQLite comes with Python, so nothing extra is installed. They take the
  same parameters as `indexWhoosh` and `searchWhoosh`. Tutorial 1 now uses
  them.
- **Deprecated: `indexWhoosh` and `searchWhoosh`.** They stay supported and
  maintained throughout the 1.x series; TalkPipe 2.0 removes them and the
  `whoosh` dependency (Whoosh has had no release since 2016). They now give
  a `FutureWarning` that says so and names the replacement. To move, rename
  the segments, point `index_path` at a file (e.g. `./full_text_index.db`)
  and index the documents again: a Whoosh index cannot be converted.
- **Fixed: `--port` outside 0–65535 is rejected** by `chatterlang_serve`,
  `serverag` and `chatterlang_workbench`, which now exit with
  `invalid port 99999: must be between 0 and 65535`. The value used to wrap,
  so the server printed one port and listened on another. `--port 0` still
  lets the operating system pick a free port.
- **Changed: a missing `--load-module` file stops `chatterlang_script` and
  `chatterlang_workbench`** with `ERROR: Custom module file not found: …`
  and exit status 1, as `chatterlang_serve` already did. It used to be a
  warning, and the run then failed with a "segment not found" error that
  hid it. `load_module_file()` itself is unchanged (missing files still
  return `None` unless `fail_on_missing=True`), and so is a module listed
  in the workbench's `TALKPIPE_workbench_load_modules` setting.
- **Changed: a missing field names what is there.** `extract_property` (and
  every segment that reads a `field`) now says
  `Property 'format' not found in the input data of type 'dict'; available:
  'name', 'text'` instead of printing a raw `<class 'dict'>`. The type is the
  one the lookup failed in, so a dotted path reports the nested value, and
  the message lists a dictionary's keys or a model's fields (up to 20) or a
  list's index range. Code that matched the old text after `of type` needs
  updating; the exception is still an `AttributeError` starting
  `Property '<name>'`.
- **Run-time errors name the segment that raised them.**
  `chatterlang_script` now prints `Error: Stop argument for islice() must be
  None or an integer: … (in segment 'firstN')`, and `chatterlang_serve` and
  the workbench report the segment the same way. The pipeline runner
  (pipelines, scripts, loops and fork branches) records the segment on the
  exception: by its ChatterLang name in a compiled script, by its class name
  in the pipe API. It is also added as an exception note, so tracebacks show
  it. The exception's type and message are unchanged. New in
  `talkpipe.pipe.core`: `raised_in(exc)` and `describe_error(exc)`, and the
  `chatterlang_name` attribute the compiler sets on each source and segment.
- **Fixed: every request to `chatterlang_serve`, the workbench and the other
  FastAPI apps failed in a fresh install** with `TypeError: get_logger()
  takes 1 positional argument`. opentelemetry-api 1.46.0, which FastAPI
  installs, changed a call signature FastAPI still uses. talkpipe now
  requires `opentelemetry-api<1.46` until a FastAPI release fixes the call.
- **Fixed: the options of an inline `fork(...)` were parsed and then
  ignored.** `fork([mode="round_robin"] a, b)` broadcast every item to every
  branch whatever was written. `mode`, `max_queue_size` and `num_threads`
  are now passed to the fork. A fork with no options broadcasts as before.
  A script that wrote `mode="round_robin"` now gets round-robin, which is
  what it asked for but not what it was getting; an invalid mode or size is
  a compile error, and an unknown option name is ignored with a warning.
  The options are now documented in the ChatterLang guide.

### Added

- **Declared input and output types.** Every source and segment can say what
  it emits and what it requires, and every built-in now does. A signature is
  computed from a component's class and parameters without constructing it
  (`describe_io()` on a component, pipeline or compiled script;
  `talkpipe.pipe.signature` for the type model). Decorated functions are
  declared by their own item annotations; `@declare_io` covers classes and
  outputs that depend on parameters such as `set_as`. A component that
  declares nothing is unknown and behaves exactly as before. See
  [Declared input and output types](docs/architecture/types.md).
- **`field="<content>"`: the previous step's primary content, by name.** A
  parameter that names a field of the incoming item can be given the marker
  `"<content>"` (`CONTENT` in `talkpipe.pipe.signature`):
  `readFile | llmPrompt[field="<content>"]` in ChatterLang,
  `llmPrompt(field=CONTENT)` in the pipe API. It is replaced when the
  pipeline is put together, never per item: by the primary content field of
  the record the previous step is declared to emit, or by the whole item
  after a step that emits plain values. When that cannot be decided (no
  primary content field, a union that disagrees, an undeclared previous
  step) the pipeline is not built: a `CompileError` of kind `"type"` or a
  `PipeTypeError` that says why and asks for the field by name, in every
  `type_check` mode. A segment still holding the marker when it is run on
  its own fails the same way. `infer_script` types such a stage as if the
  path had been written and reports it in `StageType.resolved`. Opt-in: a
  segment with no `field` still receives the whole item. Only a parameter
  the segment declares as a path is affected: anywhere else (a template, a
  pattern, a segment that declares nothing, a source) the text `<content>`
  is the plain value it always was, and the type check notes it with a
  warning. A dictionary key spelled exactly `<content>` is read with
  `field="_.<content>"`. See
  [the content marker](docs/architecture/types.md#the-content-marker).
- **Field roles.** Fields of the items TalkPipe emits are marked content or
  metadata, with one primary content field (`Content()`, `Meta()`,
  `Internal()` inside `Annotated`). The dictionaries emitted by `rss`,
  `readEmail`, `shingleText` and `processDocuments` are described by
  TypedDicts (`RssItem`, `EmailItem`, `ShingleDetail`, `DocumentChunk`); the
  items themselves are unchanged.
- **Type checking when a pipeline is put together.** The ChatterLang compiler
  infers types through a whole script before constructing anything, and `|`
  checks each link. A definite mismatch between declared components, such as
  `set_as` on a plain string, is a `PipeTypeWarning` by default and the
  pipeline is still built. The new `type_check` configuration value makes it
  an error (`CompileError` of kind `"type"` with line and column;
  `PipeTypeError` from `|`) or turns it off. The message says how to correct
  a wrong declaration and how to turn the check off, from ChatterLang as
  from `|`, and a `type_check` value that is not `warn`, `error` or `off` is
  logged once instead of being ignored silently. The guide covers setting
  the mode from Python, filtering the warning, and replacing the declaration
  of a component you do not own.
- **Parameter literals are checked too.** A quoted value that cannot be the
  number or boolean its parameter is annotated as, such as `firstN[n="two"]`
  or `llmPrompt[temperature="hot"]`, is reported by the same check at the
  component's line and column (`firstN: parameter n expects int, but got
  "two".`) instead of failing at run time with an unrelated message. It
  follows `type_check` like any other mismatch and is deliberately narrow:
  text that reads as a number, constants, `@variables`, `$keys`, lists and
  parameters with any other annotation are left alone.
- **`talkpipe.catalog`**: `signature_of`, `sources`, `segments` and
  `can_follow`, which lists the segments that can be piped after an upstream
  with the parameters that make each fit and what the pipeline would then
  emit; `emitted_type` and `describe_candidates` give an upstream's type and
  a candidate list as text.
- The workbench `/api/reference` entries carry `input`, `output`,
  `shape_params` and `declared`; `/api/lint` reports type mismatches at their
  line and column; next-component suggestions are limited to segments that
  can take the items at the cursor. The generated reference shows what each
  component requires and emits.
- `Signal`, `is_signal`, `create_signal` and `process_signals=` as the
  documented names for in-stream control objects, beside `Metadata`,
  `is_metadata`, `create_metadata` and `process_metadata=`, which are
  unchanged. `process_signals=` is accepted by constructors, in ChatterLang
  and as an argument to `@segment`, `@source` and `@field_segment`.
- `TALKPIPE_CHECK_SIGNATURES=1` checks every emitted item against its
  component's declaration, for test runs.
- `talkpipe.chatterlang.parsers.parse_for_analysis` parses a script that is
  going to be examined rather than run: a `$key` that is not configured on
  this machine is kept as a `ConfigRef` placeholder instead of raising, and
  type inference treats it as an unknown value. `talkpipe.catalog`
  (`emitted_type`, `can_follow` on a script) uses it, and the workbench lint
  now checks the rest of such a script as well as reporting the key.
  `script_parser.parse` and compiling are unchanged and still raise.
- Component parameters say whether they are required: `ParamSpec.required`
  and a `required` key on each `/api/reference` parameter, true when the
  parameter has no default and no decorator supplies one. The generated
  reference marks such parameters `(required)`. An empty default alone never
  said so, because a default of `""` and the `field` / `set_as` of a field
  segment look the same.

### Fixed

- The generated reference and `/api/reference` no longer list a segment's
  input stream as one of its configuration parameters.
- The component reference no longer lists `**kwargs` or `*args` as a
  parameter (`fillNull`, `reduceTSNE`); a component that takes extra keyword
  arguments says so with `accepts_extra` (`ComponentInfo`, `/api/reference`).
  A parameter annotated `Annotated[T, "..."]` in a module with postponed
  annotations is shown as `T` with its description instead of the raw
  annotation text (`llmVisionPrompt`, `downloadImageURL`).
- The `prompt` source logs a downstream error as one line (`Error while
  processing prompt input: <message>`) instead of a full traceback after
  every failed input. The traceback is still logged, at DEBUG
  (`--logger_levels talkpipe.pipe.io:DEBUG`), and prompting continues as
  before.
- Importing the Whoosh search components under Python 3.12 or later no
  longer prints `SyntaxWarning: invalid escape sequence` lines from the
  whoosh package the first time it is loaded.
- A ChatterLang syntax error names what was expected in words (`a segment
  name`, `a quoted string`, `whitespace`) instead of by regular expression
  (`[a-zA-Z][a-zA-Z0-9_]*`, `\s+`). The workbench's log line for a failed
  lint gives the same located message, counted from one, rather than the
  parser's zero-based position.
- `chatterlang_script`, `chatterlang_serve` and `chatterlang_workbench` show
  a type mismatch once, as the log line, instead of also printing the
  `PipeTypeWarning` with a file path and source line. Library code still
  gets both; `talkpipe.chatterlang.compiler.log_type_warnings_only()` does
  the same for an application of your own.
- **A fork now has a line and column in type inference**, like a source or
  a segment, so a tool that maps types to script lines can place it.

## 1.4.1 (2026-12-09)

This patch release is an exception to the versioning policy: besides fixes
it adds new segments and public names and deprecates the Whoosh segments,
which would normally wait for a minor release.

- **New: full-text search on SQLite FTS5.** `indexFTS` and `searchFTS`
  (`talkpipe.search.sqlite_fts`) keep a full-text index in one SQLite file;
  SQLite comes with Python, so nothing extra is installed. They take the
  same parameters as `indexWhoosh` and `searchWhoosh`. Tutorial 1 now uses
  them.
- **Deprecated: `indexWhoosh` and `searchWhoosh`.** They stay supported and
  maintained throughout the 1.x series; TalkPipe 2.0 removes them and the
  `whoosh` dependency (Whoosh has had no release since 2016). They now give
  a `FutureWarning` that says so and names the replacement. To move, rename
  the segments, point `index_path` at a file (e.g. `./full_text_index.db`)
  and index the documents again: a Whoosh index cannot be converted.
- **Fixed: `--port` outside 0–65535 is rejected** by `chatterlang_serve`,
  `serverag` and `chatterlang_workbench`, which now exit with
  `invalid port 99999: must be between 0 and 65535`. The value used to wrap,
  so the server printed one port and listened on another. `--port 0` still
  lets the operating system pick a free port.
- **Changed: a missing `--load-module` file stops `chatterlang_script` and
  `chatterlang_workbench`** with `ERROR: Custom module file not found: …`
  and exit status 1, as `chatterlang_serve` already did. It used to be a
  warning, and the run then failed with a "segment not found" error that
  hid it. `load_module_file()` itself is unchanged (missing files still
  return `None` unless `fail_on_missing=True`), and so is a module listed
  in the workbench's `TALKPIPE_workbench_load_modules` setting.
- **Changed: a missing field names what is there.** `extract_property` (and
  every segment that reads a `field`) now says
  `Property 'format' not found in the input data of type 'dict'; available:
  'name', 'text'` instead of printing a raw `<class 'dict'>`. The type is the
  one the lookup failed in, so a dotted path reports the nested value, and
  the message lists a dictionary's keys or a model's fields (up to 20) or a
  list's index range. Code that matched the old text after `of type` needs
  updating; the exception is still an `AttributeError` starting
  `Property '<name>'`.
- **Run-time errors name the segment that raised them.**
  `chatterlang_script` now prints `Error: Stop argument for islice() must be
  None or an integer: … (in segment 'firstN')`, and `chatterlang_serve` and
  the workbench report the segment the same way. The pipeline runner
  (pipelines, scripts, loops and fork branches) records the segment on the
  exception: by its ChatterLang name in a compiled script, by its class name
  in the pipe API. It is also added as an exception note, so tracebacks show
  it. The exception's type and message are unchanged. New in
  `talkpipe.pipe.core`: `raised_in(exc)` and `describe_error(exc)`, and the
  `chatterlang_name` attribute the compiler sets on each source and segment.
- **Fixed: every request to `chatterlang_serve`, the workbench and the other
  FastAPI apps failed in a fresh install** with `TypeError: get_logger()
  takes 1 positional argument`. opentelemetry-api 1.46.0, which FastAPI
  installs, changed a call signature FastAPI still uses. talkpipe now
  requires `opentelemetry-api<1.46` until a FastAPI release fixes the call.
- **Fixed: the options of an inline `fork(...)` were parsed and then
  ignored.** `fork([mode="round_robin"] a, b)` broadcast every item to every
  branch whatever was written. `mode`, `max_queue_size` and `num_threads`
  are now passed to the fork. A fork with no options broadcasts as before.
  A script that wrote `mode="round_robin"` now gets round-robin, which is
  what it asked for but not what it was getting; an invalid mode or size is
  a compile error, and an unknown option name is ignored with a warning.
  The options are now documented in the ChatterLang guide.
- **Security: raised dependency floors** because advisories now cover the
  old floors: `lxml_html_clean>=0.4.7` (<=0.4.6 has two advisories) and
  `filelock>=4.3.0` (<4.3.0 has known advisories) in the `dev` and
  `model2vec` extras. An environment that pins an older `lxml_html_clean`
  has to move up to install this release.

## 1.4.0 (2026-12-02)

- **Security: raised dependency floors** to clear advisories:
  `pydantic>=2.14.0` (algorithmic complexity), `websockets>=17.4` (resource
  exhaustion; a transitive dependency of `fastapi[standard]`, floored here
  because nothing above it sets one), and in the `dev` extra
  `platformdirs>=4.14.0` (six advisories; it arrives through `virtualenv`).
  Two existing floors moved up one step because advisories now cover the
  old floor itself: `pymongo>=4.18.3` and, in the `dev` extra,
  `virtualenv>=21.14.13`. An environment that pins an older `pydantic`,
  `websockets` or `pymongo` has to move up to install this release.

- **`INPUT FROM $name` no longer crashes on a number or boolean value.** A
  configuration value given as `--name 42` on the command line (or `name = 42`
  in `~/.talkpipe.toml`) is stored as a number, and using it as a pipeline's
  input failed with a traceback ending `'int' object has no attribute
  'is_variable'`. The value is now emitted as one item of text (`42`,
  `True`), the same as a value set through a `TALKPIPE_` environment
  variable. String values and `$name` inside `[...]` parameters are unchanged.

- **`serverag` says at startup when the table it was pointed at does not
  exist.** A mistyped `--path` or `--table_name` used to start normally and
  answer every question with "No relevant information found.", which looks
  the same as documents that do not cover the question. It now prints
  `Warning: no table 'docs' found in the database at '...'` on stderr. The
  server still starts, so a database built afterwards is picked up as before.
  The "Failed to initialize RAG pipeline" error also lost a doubled full stop.

- **A mistyped script path is called out.** `chatterlang_script --script
  nosuch.script` and `chatterlang_serve --script nosuch.script` treat a value
  that is neither a file nor a configuration key as an inline script, so the
  error was a syntax error in the file name. For a one-word value the error
  now adds that it "is not an existing file or a configuration key, so it was
  read as an inline script".

- **A malformed `~/.talkpipe.toml` is named in the error.** The
  `tomllib.TOMLDecodeError` raised for a syntax error in the configuration
  file now carries a note with the file's path; the exception type and
  message are unchanged.

- **`talkpipe_plugins --reload <name>` exits with status 1 when the reload
  fails.** It printed `Failed to reload plugin: <name>` and exited 0. Scripts
  that ignored the output and relied on the zero status need to handle the
  failure.

- **Documentation:** the troubleshooting tables in the model/source and
  `makevectordatabase`/`serverag` guides quote the messages the tools print
  today, and the interactive Pipe API examples say how to leave the prompt
  loop (Ctrl+D).

- **A mistyped parameter on a function-based component now lists the valid
  ones.** Components made with `@segment`, `@field_segment` or `@source`
  used to answer `scale[mult=2]` with a bare
  `scale() got an unexpected keyword argument 'mult'`, while class-based
  components listed their parameters. Now:
  - ChatterLang rejects the name when the script is compiled, as it already
    did for class-based components:
    `Segment 'scale' was given invalid parameters: scale() got an unexpected
    keyword argument 'mult'. Valid parameters: multiplier, process_metadata.`
    This is earlier than before: such a script used to compile and fail only
    when it ran. Functions that take `**kwargs` are not checked.
  - In the pipe API the error is still a `TypeError` raised when the
    pipeline runs, with `Valid parameters: ...` appended to the original
    sentence. A `TypeError` raised inside the function body is passed
    through unchanged.

- **`chatterlang_serve` and `serverag` no longer send `speaker=()` in the
  `Permissions-Policy` header.** `speaker` is not a feature any browser
  recognises, so the directive restricted nothing and Chrome logged
  `Error with Permissions-Policy header: Unrecognized feature: 'speaker'.`
  in the console on every page. The header is now `camera=(),
  microphone=(), geolocation=(), payment=(), usb=(), magnetometer=(),
  gyroscope=()`; the policy browsers enforce is unchanged. Deployments or
  tests that pin the header's exact value need the new string.

- **`chatterlang_script --stdin`** feeds each line of standard input
  (trailing newline stripped) to a script that starts with `|`, so
  `cat file | chatterlang_script --stdin --script '| ...'` works as a shell
  filter. Previously such a script ran over nothing, printed nothing and
  exited 0, and piped input was ignored. Without the flag nothing changes:
  standard input is not read. Combining `--stdin` with a script that has its
  own `INPUT FROM` source exits 1 with a message instead of ignoring one of
  the two inputs.
- **Clearer error for `set_as` on a bare value.** Any segment's `set_as` fed
  an item that cannot take a field (a string from `echo`, an int, a tuple)
  used to fail with `'str' object has no attribute 'vector'`, which read like
  an internal bug. The error now names `set_as` and the item's type and shows
  the fix: wrap the value with `| toDict[field_list="_:text"]` and point the
  segment's `field` at `text`, or remove `set_as`. The exception is still an
  `AttributeError` (the original is chained as its cause), and dictionary and
  object items behave as before.

- **`.as_function()` warns when a bare string is passed as the input
  iterable.** With the default `single_in=False`, calling the function with a
  `str` (or `bytes`) still processes it one character at a time, as before,
  but now emits a `UserWarning` pointing at `single_in=True` or wrapping the
  value in a list. Lists, generators and `single_in=True` calls do not warn.

- **`chatterlang_serve`: the `/stream` page's status indicator no longer
  shows "Connection error" permanently under `--require-auth`.** A browser
  event stream cannot send the `X-API-Key` header, so `/output-stream` now
  also accepts the session cookie of an existing session (sessions are only
  created by requests that presented the key; the key is never put in a
  cookie or URL). The page waits with "Enter your API key to connect" and
  opens the stream after the first successful submission. The header keeps
  working for API clients, and nothing changes without `--require-auth`.

- **`chatterlang_serve` sends an unchecked checkbox as `false`.** The form
  pages left an unchecked checkbox out of the JSON they submit, so a script
  reading that field hit a missing key on exactly the submissions where the
  box was left alone. Every checkbox field is now present in the payload,
  `true` or `false`. Scripts that treated a missing field as "off" keep
  working when they test the value (a missing key and `false` are both
  falsy); a script that tested for the key's presence now sees it.

- **Fixed: the generated component reference shows parameter types by name.**
  `chatterlang_reference_generator` (text and HTML) and the shared
  `talkpipe.util.doc_extraction` helpers rendered a parameter annotated with a
  plain class as its raw Python repr, e.g. `reset: <class 'bool'> = True`; it
  now reads `reset: bool = True`, and `typing` annotations drop their module
  prefix (`Optional[int]`, `Any`). This is a visible change to the generated
  output and to `ParamSpec.annotation` / `extract_parameters_dict()` values,
  including the synthetic `field` and `set_as` entries for field segments;
  anything that matched the old `<class '...'>` text needs updating.

- **`serverag` refuses a database built with a different embedding model**
  instead of answering every question with "No relevant information found."
  `makevectordatabase` (and `build_rag_database` and the `makeVectorDatabase`
  segment) now record the embedding source and model in the LanceDB table's
  schema metadata, and `serverag` defaults `--embedding_source` /
  `--embedding_model` to the recorded values (ahead of the config defaults).
  At startup it exits with an error naming both models when the configured
  embedder differs from the recorded one, and, for a non-empty table, embeds
  one probe string and exits with an error naming both vector sizes when the
  dimension differs from the stored vectors'. Adding to a database is
  checked the same way: without `--overwrite` / `overwrite`, a build into a
  non-empty table that records a different embedding source or model now
  fails with `EmbeddingModelMismatchError` before any document is read,
  instead of mixing two models' vectors in one table. Databases built before
  the model was recorded keep working, with the dimension check only. New
  library helpers: `read_embedding_info`, `check_query_embedder`,
  `check_append_embedder`, and
  `record_embedding_config` in `talkpipe.pipelines.vector_databases`, and
  `LanceDBDocumentStore.vector_metadata` / `set_vector_metadata`.

## 1.3.1 (2026-11-12)

- **Security: raised the `pypdf` floor** in the `pypdf` extra (and so in
  `all`) to `pypdf>=6.21.4`, clearing seven advisories published on
  2026-10-30 against earlier releases (crafted PDFs causing infinite loops,
  long runtimes or large memory use while parsing cross-reference tables
  and streams, page trees, page labels, encrypted files and strict-mode
  errors). `uv.lock` moves `pypdf` to 7.0.1; pypdf 7.0 removed only APIs
  that TalkPipe does not use (it reads PDFs with `PdfReader`, `pages` and
  `extract_text()`), so the floor stays on the 6.x line rather than forcing
  a major upgrade on installs that already have a fixed 6.x.

## 1.3.0 (2026-11-11)

- **Documentation: a shorter path to a first working pipeline.** The README
  now opens with a one-minute, no-LLM example run from the command line, and
  it and the getting-started guide explain the pieces every example relies on
  but that were only defined in the architecture and contributor pages: what
  a source, a segment and a pipeline are, what `.as_function()`, `single_in`
  and `single_out` do, why some scripts start with `|` and others with
  `INPUT FROM`, and what `toDict[field_list="_:text"]` means. The Eliza
  examples show their expected output, the README's ChatterLang example shows
  the command that runs it and says why `hello` is dropped, the documentation
  table and "Next Steps" point at `chatterlang_reference_browser` /
  `chatterlang_reference_generator` for the list of sources and segments, and
  the getting-started guide says that `"docs/*.md"` in the RAG commands is a
  placeholder. Every `pip install "talkpipe[...]"` in the guides and tutorials
  is now quoted, as the README already advised for zsh.

- **Documentation: the ChatterLang reference and the provider guide now run
  as written.** The ChatterLang page opens with a "language at a glance"
  section (one runnable script, its output, and a table of the rules:
  statements end with `;`, sources, segments, variables, constants, `$key`,
  loops, forks), and its variable, constant, loop and fork snippets are
  complete scripts — the fork example showed a syntax the parser does not
  accept and a segment that does not exist. The README no longer says newlines
  separate pipelines (only `;` does). In the model-and-source guide the
  examples that started with `prompt[data=...]` use `echo`, and the `llmEmbed`
  and `llmVisionPrompt` examples build the dictionary item they need. The
  `chatterlang_serve` reference shows a request that matches its first script,
  with the response, names the provider in the examples that relied on a
  configured default, and notes that an unchecked checkbox is left out of the
  submitted JSON. The configuration page's script example runs, the two
  spellings `--require-auth` (`chatterlang_serve`) and `--require_auth`
  (`serverag`) are both given, and the debugging section prints the resolved
  configuration instead of describing log output that never appeared. The
  README's short RAG example now retrieves an answer and says what a
  `No relevant information found.` reply means, its provider prerequisites
  are a list, and the container memory note lives in the container guide.

- **`$key` that is not configured is a one-line error.** A ChatterLang script
  that used an unset `$key` failed with a bare `KeyError` under a long parser
  traceback. Compiling it now raises `UnknownConfigValueError` — a
  `CompileError` that is also a `KeyError`, so existing handlers still catch
  it — whose message names the key and the three places to set it; the
  command-line tools print it as their usual `Error: ...` line, and the
  workbench editor marks the script instead of failing the lint request.

- **Hints for two common first mistakes.** A syntax error caused by a missing
  `;` between statements keeps its message and adds a hint that statements
  are separated by `;`, not by newlines. Piping into a segment or source that
  was not called (`echo(...) | uppercase` instead of `uppercase()`) raises a
  `TypeError` that says to call it, in place of one about
  `registerUpstream()` missing an argument.

- The workbench's "Agent Conversation", "Web Page Summarizer" and "Document
  Evaluation" examples say in a comment that they use the configured default
  model and how to name one inline; `constructRagPrompt` and `makeLists` have
  descriptions of their own in the component reference.

- The `toDict` reference entry describes the `field_list` format
  (`field:name` pairs, `_` for the whole item, dotted paths) with examples.

- **Clearer errors for a missing provider package or model setting.** The
  "is not installed" errors for the optional extras (`ollama`, `openai`,
  `anthropic`, `model2vec`, `pypdf`, `pillow`) and the workbench's suggestion
  hint now print the install command with the extra quoted
  (`pip install "talkpipe[ollama]"`), so it can be pasted into zsh. The
  "Model name and source must be provided..." error keeps that sentence and
  now adds which of the two is missing and the parameter, `~/.talkpipe.toml`
  key and environment variable that supply it.

- `chatterlang_serve` (and so `serverag`) flushes its startup banner, so the
  user-interface and API URLs appear immediately when output goes to a pipe or
  a log file rather than a terminal.

- `run_doc_examples --help` prints a usage description and exits; it used to
  ignore the flag and start extracting and running every example under the
  current directory.

- **Fixed `processDocuments` splitting words at chunk boundaries.**
  `splitText` with an integer criteria cut the text at fixed character
  offsets and `ProcessDocumentsSegment` joined the pieces with a space, so a
  boundary inside a word produced text like "scan ner" in the stored and
  embedded content, and a keyword search for the whole word missed it.
  `splitText` now moves a cut that would land inside a word back to the last
  whitespace, keeping that whitespace at the end of the chunk, so chunks are
  still at most `criteria` characters and still concatenate to the original
  text; a run of non-whitespace longer than the limit is cut at the limit as
  before. `ProcessDocumentsSegment` joins shingles with `""` instead of
  `" "`, so each shingle is exactly the original text of its chunks.
  Documents indexed from now on are stored intact; existing indexes keep the
  broken text until they are re-embedded. `shingleText` itself is unchanged,
  including its default `" "` delimiter.

- **`LanceDBDocumentStore.vector_search` (and so `searchLanceDB`) now searches
  with the cosine metric and returns the cosine similarity as the score**, in
  [-1, 1], for normalized and unnormalized vectors alike. Previously it searched
  with LanceDB's default squared-L2 metric and scored `max(0, 1 - distance)`,
  which clipped every hit with cosine similarity at or below 0.5 to 0.0 (most
  hits for unit-length embeddings) and scored unnormalized embeddings 0.0
  outright, so consumers could not rank, threshold or merge on the score.
  Result order is unchanged for unit-length embeddings; the score values
  change, so callers that filter on a score threshold should re-check it.
  talkpipe creates no vector index on its tables, so existing databases need
  no rebuild.

- `AbstractRAGPipeline` gained a retrieval seam to match its completion seam.
  `make_retrieval_segment()` builds the stage that sets `_background`, and
  `make_pipeline()` calls it; by default it is the same
  `SearchVectorDatabaseSegment` over `path` as before. A new optional
  `retrieval=` keyword on `RAGToText`, `RAGToBinaryAnswer` and `RAGToScore`
  accepts any segment, or a zero-argument callable returning one, that sets
  `_background` to a list of `SearchResult`; a callable is invoked once per
  `make_pipeline()` so each session gets its own state. Consumers with
  retrieval the composite cannot express (keyword branches, filters, fan-out
  over several databases) can now plug it in and keep the composite's prompt,
  conversation memory and completion stages instead of copying them. Existing
  calls are unaffected.

- `LanceDBDocumentStore` gains three public methods so consumers no longer
  need its private `_get_table()` / `_get_db()`: `delete_by_id_prefix(prefixes)`
  deletes every document whose ID starts with any of the given prefixes
  (one string or an iterable; matched literally, batched 50 per predicate, a
  no-op when the table does not exist); `drop()` drops the store's table (a
  no-op when it does not exist, and the next add recreates it); and
  `vector_search_raw(vector, limit)` returns `(distance, SearchResult)` pairs
  with LanceDB's cosine `_distance` (`1 - cos`) beside each hit, for merging
  hits across stores by distance, nearest first. `vector_search` now delegates
  to `vector_search_raw` and behaves as described above.

- `ProcessDocumentsSegment` (`processDocuments`) takes `quiet=False`. With
  `quiet=True` it no longer prints each file's path and a tick per chunk to
  stdout; the paths are logged at DEBUG on the
  `talkpipe.pipelines.vector_databases` logger instead. `build_rag_database` passes
  a new keyword-only `quiet=` argument through, so servers and background
  indexers can build databases without console noise. The default is
  unchanged, so `makevectordatabase` prints as before.

## 1.2.0 (2026-10-24)

- `build_rag_database` accepts pre-made chunks: a new keyword-only
  `chunks=` argument (an iterable of dicts shaped like
  `ProcessDocumentsSegment` output) is embedded and stored directly, with
  `source_pattern` passed as `None`. The preflight, dimension check,
  overflow truncation and skip accounting apply unchanged. This lets a
  caller chunk documents once, index the chunks for keyword search, and
  embed the same chunks later. Passing both or neither raises
  `ValueError`; existing calls are unaffected.
- **Security: raised the `Pillow` floor** in the `pillow` extra (and so in
  `all`) to `Pillow>=13.0.0`, clearing six advisories against earlier
  releases. `uv.lock` moves `pillow` to 13.0.0.
- **Security: raised dependency floors** to clear advisories against
  earlier releases: `pypdf>=6.21.2` in the `pypdf` extra (and so in `all`);
  `certifi>=2026.10.19` in the core dependencies (it arrives through
  `requests` and `httpx`); `filelock>=4.2.1` in the `model2vec` extra (it
  arrives through `huggingface-hub`); and `virtualenv>=21.14.9` and
  `filelock>=4.2.1` in the `dev` extra (they arrive through `pre-commit`).
  `uv.lock` moves `certifi` to 2026.10.23, `filelock` to 4.2.4, `pypdf` to
  6.21.2, `virtualenv` to 21.14.13, and `packaging` to 26.3.

## 1.1.1 (2026-10-16)

- A bare word in a chatterlang parameter that names no `CONST` (for
  example `tools=[lookup_ticket]` instead of `tools=["lookup_ticket"]`)
  now fails compilation with `Segment 'llmAgent': unknown constant
  'lookup_ticket' in tools=. A bare word refers to a CONST; quote it for
  the string "lookup_ticket", or declare it first (CONST lookup_ticket =
  ...)`. It used to surface as the raw `KeyError` text, `Segment
  'llmAgent' could not be created: 'lookup_ticket'`. The error is a
  `bad_param` `CompileError` naming the segment or source, so the workbench
  lint shows it like other parameter errors.
- `--logger_levels` (and `configure_logger` / the `configureLogger`
  segment) no longer prints every log line twice. A named logger got its
  own console handler and its records also propagated to the handler
  `logging.basicConfig` had put on the root logger; the named logger now
  stops propagating. A `logger_files` entry for the root logger therefore
  does not receive a named logger's records: name the same logger in
  `logger_files` (the docstring says so).
- `chatterlang_reference_generator` no longer drops the first parameter of
  every plain segment from the `.html` and `.txt` references it writes.
  The extractor already removes the data parameter (`items` / `item`) by
  name, and the generator then removed the first remaining parameter by
  position as well, so `cast` was documented without `cast_type`,
  `llmPrompt` without `model`, `print` without `pprint`, and so on.
  `chatterlang_reference_browser` and the workbench, which do not apply
  that second filter, were already correct.
- The `dev` extra moves ruff to the 0.17 series (`>=0.17.0,<0.18`), with
  the ruff-pre-commit hook on v0.17.0 to match; a dependency update had
  widened the pin to `<0.18` without moving the hook. The code needed no
  changes for the new release's rules or formatting.

## 1.1.0 (2026-10-12)

- Added `talkpipe.llm.config.resolve_source_and_model(source, model)`: applies
  the configured default model source and name (`default_model_source` /
  `default_model_name`, from `TALKPIPE_*` environment variables or
  `~/.talkpipe.toml`) to a caller's `source` / `model` arguments, using each
  as passed when given, and raises the usual "Model name and source must be
  provided" `ValueError` when either is still missing. `llmPrompt` and
  `llmVisionPrompt` now call it instead of carrying their own copy of the
  fallback; their behaviour and error messages are unchanged. Code built on
  TalkPipe that takes its own `model` / `source` arguments can call it rather
  than re-implementing the rule. The helper does not check that the source
  is registered; callers keep their own `getPromptSources()` check.
- **Container images report the released version.** The `Dockerfile` pinned
  the package version to `0.1.0` for setuptools_scm because `.dockerignore`
  excludes `.git`, so every published image, `v1.0.1` and `v1.0.2`
  included, reported `talkpipe.__version__` as `0.1.0`. The pin is now a
  build argument with that default (`--build-arg TALKPIPE_VERSION=X.Y.Z`),
  and the CI container job computes the version with setuptools_scm from
  the checked-out tag and passes it in. A plain `podman build .` still
  succeeds and still reports `0.1.0`.
- CI: the security scanners run from a virtual environment of their own, and
  the dependency scan is given the packages installed in the project's
  environment. The scan used to cover the environment that also held the
  scanners, so an advisory against one of their dependencies (`nltk`, which
  `safety` requires and talkpipe does not) failed the build with nothing in
  the project to fix. The scan still fails on any finding in what the project
  installs.
- CI: `publish-package` depends on `build-container` again, so a release
  reaches PyPI only after both container images (`linux/amd64`,
  `linux/arm64`) were built and pushed. A failed container build used to
  leave a PyPI release with no matching image. Publishing to PyPI happens
  only from a GitHub release; a release created elsewhere does not upload.
- **Security: raised dependency floors.** `pymongo>=4.18.2` (GridFS delete
  file-ID matching, connection-string host injection, client-side field
  level encryption KMS endpoint, BSON encoding overflow) and, in the `pypdf`
  extra, `pypdf>=6.19.0` (runtime and memory exhaustion on crafted PDFs).
  `uv.lock` also moves `urllib3` to 2.8.0 and `virtualenv` (dev only) to
  21.14.5 to clear their advisories.
- CI: Dependabot version-update PRs target `main` instead of the default
  branch `stable`, which only ever points at a release. Security alerts
  still come from `stable`, so they reflect what is released.

## 1.0.2 (2026-09-25)

- **`max_tokens` caps the length of an LLM response.** `llmPrompt` and the
  guided-generation segments built on it (`llmScore`, `llmExtractTerms`,
  `llmBinaryAnswer`) accept `max_tokens`, as do the Ollama/OpenAI/Anthropic
  prompt adapters: the most tokens the model may generate per response
  (output only; prompt tokens do not count). The Ollama adapter's chat path
  sent only `temperature`, so a model that never emitted a stop token
  generated until its context window filled; `timeout` fails the pipeline
  in that case, while `max_tokens` bounds the item. It maps to `num_predict`
  on Ollama, `max_output_tokens` on the OpenAI Responses API, and
  `max_tokens` on Anthropic, where it replaces the adapter's 4096 (still the
  value when unset). The default is `None`, which leaves every request
  exactly as it was; there is no global config key, the option is
  per-segment. On reasoning/thinking models the thinking tokens count
  against the cap, and a truncated response from a guided-generation segment
  fails schema validation rather than returning a partial result. Prompt
  adapters that take no `max_tokens` (such as `eliza`, or third-party
  adapters that predate it) keep working and ignore it.
- **Removed: the TalkPipe App Center.** The single-file installer previewed in
  the 1.0.2 betas (`appcenter/`, its release assets, and the rolling
  `experimental` GitHub release that served them) is gone; it never shipped in
  a full release. The TalkPipe applications install directly with
  `uv tool install` — the README lists them with the commands. Textual and
  pytest-asyncio left the `dev` extra. The `experimental` *container* image
  tag for pre-releases is unaffected.
- **Deprecated: omitting the `|` between an input source and the first
  segment.** `INPUT FROM echo[data="1,2"] print` has always parsed as though
  the pipe were there — an accident of the grammar, and an inconsistent one,
  since every *later* pipe was required and `INPUT FROM echo[data="1,2"] print
  print` was a syntax error. Such scripts still compile and run unchanged, but
  compiling one now emits a `DeprecationWarning` naming the line and column of
  the segment that needs the pipe, logs the same message (so it is visible to
  anyone running `chatterlang_script`, where Python hides deprecation warnings
  by default), and marks the spot in the workbench editor. The spelling will
  be a syntax error in TalkPipe 2.0. Nothing else changed: a pipeline with no
  input source of its own — a fork branch, a fork consumer
  (`fork_name -> print`), or a fragment such as `| print` — still begins with
  a bare segment, and spellings that were errors before are still errors.
- **Documentation: TalkPipe is provider-neutral, and the docs now say so.**
  Several places read as though Ollama were required — prerequisite lists that
  named only Ollama, a quickstart whose LLM section began "requires
  `talkpipe[ollama]` and Ollama running", RAG prerequisites that asked for an
  Ollama completion model, and an installation note that suggested provider
  API keys could live in `~/.talkpipe.toml`. The model and source guide gained
  an authoritative **LLM providers** section — the four built-in providers
  (Ollama, OpenAI, and Anthropic for chat and vision; Ollama, OpenAI, and
  in-process model2vec for embeddings, plus the scripted eliza fallback), what
  each one needs, how to select it per segment or by default, and how to
  register an adapter of your own — and the README, quickstart, docs index,
  RAG guide, tutorials, and command references link to it instead of repeating
  it. Existing examples still use Ollama; they now say so and show the
  one-parameter switch. Segment docstrings, `serverag` /
  `makevectordatabase` / `chatterlang_workbench` help text, and the workbench's
  example scripts name the alternatives too.

- **`serverag` no longer fails silently.** With no embedding or completion
  model configured — the state a first-time user is in — it exited 1 with
  nothing on stdout or stderr, in both web and `--interactive` mode. The
  validation message existed but went only to `logger.error`, and the library
  attaches a `NullHandler` to its own logger, so `logging.lastResort` never
  fired and the message was discarded unless the user happened to pass
  `--logger_levels`. The startup failure now goes straight to stderr
  (`Error: Failed to initialize RAG pipeline: ... Check
  --embedding_model/--embedding_source ...`), the traceback stays on the debug
  log, and logging is configured on every run as `makevectordatabase` and
  `chatterlang_script` already did.

- **A component that rejects its options is now a `CompileError`, not a
  traceback.** ChatterLang compilation wrapped only `TypeError` from a
  segment's or source's constructor, so the most common newcomer mistakes —
  `llmPrompt[source="llamacpp"]`, or `llmPrompt` with no model configured —
  escaped as raw `ValueError`s: `chatterlang_script` printed a full Python
  traceback, and `--verbose` made no difference because the friendly handler
  never saw them. Such failures now read
  `Error: Segment 'llmPrompt' could not be created: <why>`, with the traceback
  behind `--verbose`, and the workbench's lint endpoint reports them like any
  other compile error.

- **Unsupported LLM sources say what is supported.** `llmPrompt` and
  `llmVisionPrompt` reported only `Unknown source: <name>`; they now match
  `llmEmbed`: `Source 'llamacpp' is not supported. Supported sources are:
  ['anthropic', 'eliza', 'ollama', 'openai']`. The chat and embedding segments
  also no longer log these messages in addition to raising them, which printed
  them twice.

- **Documentation corrections**, mostly found by walking the docs as a
  first-time reader:
  - The README's RAG-at-a-glance intro said questions were asked "against the
    App Center" — a find/replace slip; it is the vector store. The `tmp://`
    scheme it uses is now explained (in-process, discarded at exit) there and
    in the model2vec guide, where splitting the example across two processes
    silently returned "No relevant information found."
  - The model2vec guide named `potion-base-8M` as the default model with 256
    dimensions; the default is `potion-retrieval-32M` with 512. The model
    table gained a dimensions column, the "256" comment now names the model
    the snippet actually passes, the Python-API example passes the model it
    precaches, and the offline section warns that a model missing from the
    cache fails under `HF_HUB_OFFLINE=1` with an error that does not name it.
  - The reference-browser walkthrough showed invented transcripts —
    `filterEmails`, `extractAttachments`, `mongoConnect`, `mongoQuery`,
    `parseEmailHeaders`, and a `readEmail` parameter list the source never
    had. Replaced with real output.
  - `chatterlang_serve`'s reference now says that `/history` and the SSE
    stream are scoped to the `talkpipe_session_id` cookie (its own `curl`
    example returned an empty history), that results come back in the
    `/process` response rather than over `/output-stream`, that `--script` is
    optional, and that `/docs` exists.
  - Fixed two dead anchors (the model/source guide's own table of contents,
    and the plugin manager's link into the extension guide), removed a
    troubleshooting row that told readers to check `DEFAULT_*` keys the same
    page says do not exist, documented `chatterlang_script --verbose`, noted
    that the ChatterLang architecture page's Ollama examples work with any
    provider, added the model2vec and lazy-loading pages to the docs index,
    showed `makevectordatabase`'s expected output, quoted the
    `pip install "talkpipe[...]"` extras so they work in zsh, and pointed the
    Python prerequisite at the versions CI actually tests.

- `chatterlang_workbench` now exits within a couple of seconds of Ctrl-C even
  while a request is still running. It used to wait for that request to
  finish — a script started from the editor, or the suggestions sidebar's LLM
  call, could hold the process for a minute or more — because uvicorn's
  graceful shutdown had no time limit, and a second Ctrl-C did not help
  because Python then waited for the worker thread the request ran on before
  exiting. Running requests now get a two-second grace period, after which
  the workbench exits without waiting for them.
- The `pypdf` extra now requires pypdf 6.16.1 or later. Earlier releases can
  be driven into an infinite loop by a crafted PDF through
  `TreeObject.insert_child`; the floor is a security minimum, and every
  fresh install already resolved above it.

## 1.0.1

- The Anthropic adapter no longer sends the `temperature` parameter. The
  Anthropic API removed sampling parameters on current models and the
  anthropic 1.x SDK rejects `temperature` with a `TypeError` (fresh installs
  resolve to 1.x, so `complete_text_without_context()` — used by connection
  probes and LLM summarization — failed with
  `Messages.create() got an unexpected keyword argument 'temperature'`).
  A requested temperature is now dropped with a warning in the log instead.
## 1.0.0

- `ShingleText` and `AbstractFieldSegment` no longer call the item's `.copy()`
  method when shallow-copying for `set_as` output; they use `copy.copy()`,
  which works for dicts and pydantic models alike. Pydantic v2 deprecates
  `BaseModel.copy()`, so streams of pydantic models no longer emit a
  `DeprecationWarning` on these paths.

## 1.0.0b5 (2026-08-21)

- Fixed: the `talkpipe.pipe.basic` facade left out the names the module had
  imported for its own use rather than defined, so `from talkpipe.pipe.basic
  import AbstractFieldSegment` — and the same for `AbstractSegment`,
  `segment`, `source`, `field_segment`, `toDict`, `fill_template`,
  `extract_property`, `assign_property`, `compileLambda`, `dict_to_text`,
  `extract_template_field_names`, `get_all_attributes`, `get_type_safely`,
  `configure_logger`, `get_config`, `parse_key_value_str`, `run_command` and
  the `registry` module — raised `ImportError` even though the objects
  themselves had not moved. Downstream packages did import them from there,
  so the split was not the source-compatible change it was meant to be. The
  facade now re-exports them from their real homes in `talkpipe.pipe.core`
  and `talkpipe.util`, and a test pins the full list.

## 1.0.0b4 (2026-08-21)

- `serverag` now keeps one RAG pipeline per browser session instead of
  rebuilding it on every request. Rebuilding reconnected to the database and
  replaced the LLM adapter each time, so the multi-turn conversation memory
  (`--memory_mode` and friends) silently reset after every question; sessions
  never share a pipeline, so one user's conversation cannot leak into
  another's. `ChatterlangServer` serialises requests within a session and gives
  processor functions a per-session `session.state` dict for such objects.
  The `ragToText` / `ragToBinaryAnswer` / `ragToScore` segments likewise build
  their internal pipeline once and reuse it across calls, matching how
  `llmPrompt` keeps its memory.
- The `chatterlang_serve` web pages work offline. The Markdown renderer
  (`marked`) and sanitiser (`DOMPurify`) used by `/stream` were loaded from
  `cdn.jsdelivr.net`; they are now vendored and served from the package under
  `/static/serve/` (licenses in `static/serve/vendor/LICENSES.txt`), and the
  Content-Security-Policy allows scripts from the server's own origin only,
  with no inline scripts. The two pages' HTML, CSS and JavaScript, previously
  ~1250 lines of f-strings inside `chatterlang_serve.py`, are now templates
  (`talkpipe/app/templates/chatterlang_serve/`) and static files
  (`talkpipe/app/static/serve/`) sharing one form/fetch implementation, the
  same arrangement the workbench uses. Theme, panel position and size are
  passed to the stylesheet as data attributes and a CSS variable; the `/`
  page's content no longer hides under a top/left/right form panel.
- `chatterlang_serve` and `chatterlang_workbench` share their common plumbing
  through the new `talkpipe.app.server_common`: host/port and `--load-module`
  arguments, turning leftover `--key value` arguments into `$key`
  configuration, constant-time API-key comparison, static asset mounting,
  interactive-script detection and output rendering. `chatterlang_workbench`
  gains the `-o`/`-p` short options `chatterlang_serve` already had, and
  `chatterlang_serve --form-config $name` now falls back to a file named
  `name` when the configuration value is unset, as the `chatterlangServer`
  segment already did, instead of failing.
- `talkpipe.pipe.basic` (1250 lines, thirty-odd unrelated segments) is split
  into themed modules: `talkpipe.pipe.debug` (`diagPrint`, `describe`,
  `progressTicks`, `configureLogger`), `flow` (`sleep`, `firstN`, `everyN`,
  `debounce`), `fields` (`cast`, `toDict`, `formatItem`, `setAs`,
  `extractProperty`, `set`, `concat`, `slice`, `longestStr`, `flatten`,
  `fillTemplate`, `copy`, `deepCopy`), `filters` (`isIn`, `isNotIn`,
  `isTrue`, `isFalse`, `lambda`, `lambdaFilter`), `collect` (`toList`,
  `toDataFrame`), `hashing` (`hash`, `hash_data`) and `shell` (`exec`). The
  entry points now name the new homes. ChatterLang scripts are unaffected,
  and `talkpipe.pipe.basic` remains as a facade that re-exports every public
  name, so existing imports keep working.
- `pandas` and `python-docx` are imported inside the one segment each that
  uses them (`toDataFrame`, `readdocx`) rather than when their modules load.
  Importing talkpipe is lighter, and this is the groundwork for making them
  (and the other dependencies only some users need) optional extras, which is
  a breaking change reserved for 2.0.

## 1.0.0b3 (2026-08-20)

- The API key that `chatterlang_serve` generates when `--require-auth` is set
  without a key is no longer written to the log (clear-text logging of a
  credential). Since that leaves a CLI operator with no way to learn the key,
  the command now refuses to start in that state and says how to supply a
  key; the `ChatterlangServer` class still generates an unlogged random key,
  readable from its `api_key` attribute.
- The container image no longer ships pip: it is removed after installing the
  application, along with the pip self-upgrade that would have left a second
  copy behind. pip's vendored-code SBOM was being reported by image scanners
  as installed setuptools and msgpack packages with known vulnerabilities,
  though nothing outside pip uses that code.
- Documentation examples now run in CI. Every Python example in the README and
  docs runs unconditionally unless the block is preceded by
  `<!-- doc-example: requires-ollama -->` (or `requires-openai` /
  `requires-anthropic`, or `skip`), in which case it is skipped only when that
  service is unavailable. Previously all examples were gated on Ollama and so
  never ran in CI; 103 of 114 examples now run offline. The tutorial scripts
  under `docs/tutorials` are compiled as tests as well, and tutorial 1's
  indexing and search steps run end to end from the committed `stories.json`.
- New tests cover the parts of the extension surface that had none: a shared
  embedding-adapter contract suite (`tests/embedding_adapter_contract_suite.py`,
  reusable by plugins) exercised against the abstract base and the Ollama and
  OpenAI adapters, `is_token_overflow_error`, the `serverag` command (CLI
  argument and config fallback wiring, fail-fast startup, the web processor
  through a real `ChatterlangServer`, and interactive mode), the
  `talkpipe_precache_model2vec` command, and the prompt adapter base's
  dependency-import errors, debug message formatting, and `execute_turn`
  default.
- Every configuration key TalkPipe reads is now named in
  `talkpipe.util.constants` (`API_KEY`, `LOGGER_LEVELS`, `SMTP_SERVER`,
  `MONGO_CONNECTION_STRING`, `WORKBENCH_*`, ...) and the call sites use the
  constants; the string values are unchanged, so existing configuration keeps
  working. `docs/architecture/configuration.md` gains a table of the
  recognized keys, and a test fails the build if any doc mentions a
  `TALKPIPE_*` variable that nothing reads. The examples that mentioned
  `TALKPIPE_DEFAULT_PORT`, `TALKPIPE_DEFAULT_HOST`, `TALKPIPE_WELCOME_SCRIPT`,
  `api_keys`, `custom_script_path`, `custom_modules`, and `mongo_uri` — none
  of which were ever read — now show real keys.
- The lazy-loading documentation no longer claims an "18x faster startup"
  from `TALKPIPE_LAZY_IMPORT`. Component loading has been on demand
  unconditionally for some time (import time is identical with the flag on
  or off); the page now explains how the registry actually resolves names,
  which operations load the whole catalogue, and how to keep custom
  components cheap to load. `LAZY_IMPORT` and `enable_lazy_imports()` /
  `disable_lazy_imports()` are documented as compatibility no-ops scheduled
  for removal in 2.0.
- CI now proves the package can be shipped: a new `package` job builds the
  sdist and wheel, `twine check`s them, installs the wheel into a clean
  virtualenv, imports the package, runs `chatterlang_script --help`, and
  loads every declared entry point. Previously the wheel was only built at
  publish time. `publish-package` no longer depends on the GitHub-only
  container job, which had left publishing blocked behind a skipped job off
  github.com.
- The `lint` job checks that the `talkpipe.sources` / `talkpipe.segments`
  entry-point tables match the `@register_*` decorators, so a component
  added without updating `pyproject.toml` fails the build. The
  `update_entry_points.py` maintainer script now preserves the `[tool.*]`
  tables that follow the entry points instead of truncating the file.
- Test coverage has a floor: `[tool.coverage.report] fail_under = 85` in
  `pyproject.toml` (measured at 87%), enforced by the `test` job.
- The Bandit configuration moved from the INI-style `.bandit` file, which
  `bandit -c` never accepted, to `[tool.bandit]` in `pyproject.toml`, and CI
  now passes it explicitly, matching local runs. The README carries CI and coverage badges, and
  `.github/CICD.md` describes the pipeline as it actually is.
- Packaging cleanup ahead of 1.0:
  - `talkpipe.__version__` is now available (read from the installed package
    metadata; setuptools_scm remains the source of truth).
  - Removed three runtime dependencies that nothing in the package imports:
    `ipywidgets`, `deprecated`, and `build` (a build frontend that had been
    listed as a runtime requirement). Installs get lighter; nothing else
    changes.
  - Added PyPI classifiers for Python 3.11–3.13, `Typing :: Typed`, the
    intended audience, and topics.
  - `talkpipe.search` and `talkpipe.data.text` are now regular packages with
    an `__init__.py` instead of relying on implicit namespace packages for
    their entry points to resolve.
  - Removed `setup.py`, which shelled out to `chatterlang_reference_generator`
    at build time and, on failure, shipped files containing the error text as
    the reference docs; nothing in the package read those files. The
    generator remains available as a console script.
  - Removed the stray `test-workflow.yml` at the repository root and the
    unpackaged `bin/config-analyzer.py` and `bin/config_bash` scripts, and
    dropped the dead `[tool.pytest.ini_options]` block from `pyproject.toml`
    (`pytest.ini` is the pytest configuration).
- Documented the security trust model in `docs/architecture/security.md`
  (linked from the README and the docs index). TalkPipe is a programming
  language with a security model analogous to Jupyter's: a ChatterLang script
  is a program that runs with its user's privileges, so reading files and
  configuration via `$name`, running programs via `exec`, and evaluating
  Python via `lambda` are language capabilities, not vulnerabilities; the
  `lambda` denylist and the `exec` command allow-list are guard rails against
  accidents, not sandboxes; and `chatterlang_workbench`, `chatterlang_serve`,
  and `serverag` are protected the way a notebook server is. The `run_command`
  and `compileLambda` docstrings now say the same instead of describing
  themselves as injection prevention.
- Stated the 1.0 stability and deprecation policy: the README `Status`
  section now describes semantic versioning from 1.0.0 and the supported
  Python versions, and the developer handbook lists the public surface
  (modules, base classes, segment/source names, entry-point groups, console
  scripts, configuration keys), what is not covered, and the rule that
  anything removed first emits a `DeprecationWarning` for at least one minor
  release. It also explains the `readJsonl` (raw JSON) vs `readjsonl`
  (`ExtractionResult`) pair, and both docstrings now cross-reference each
  other.
- Resolving a deprecated segment alias through the registry — the misspelled
  `addToLancDB` / `searchLancDB` and the duplicate `fileToText` (alias of
  `readFile`) — now emits a `DeprecationWarning` naming the replacement. The
  aliases keep working and remain hidden from listings; they are scheduled
  for removal in 2.0. `AbstractEmbeddingAdapter.execute()`'s deprecation
  message, which said it would be removed in 1.0, now says 2.0.
- Hardened the ChatterLang servers ahead of 1.0, without changing the default
  loopback experience:
  - `ChatterlangServer` / `chatterlang_serve` / `serverag` no longer ship a
    built-in default API key. `api_key` defaults to `None`; with
    `--require-auth` and no key given or configured, a random key is generated
    and printed once at startup. Key comparison is constant-time.
  - A session cookie the server does not recognise is never adopted as the
    session id; a fresh id is issued instead. The cookie's `Secure` flag is now
    a `secure_cookies` constructor / segment parameter and `--secure-cookies`
    CLI flag (default off, for plain-HTTP localhost).
  - Form-config values (labels, placeholders, defaults, options) are
    HTML-escaped when rendered.
  - `chatterlang_workbench` prints a banner explaining that it executes
    arbitrary scripts as the current user, refuses to bind to a non-loopback
    host unless `--allow-remote` is passed, and gains optional token
    authentication (`--api-key` / `TALKPIPE_WORKBENCH_API_KEY`) that gates
    every route doing work behind an `X-API-Key` header; the UI picks the token
    up from a one-time `?key=` query parameter.
- Configuration is no longer written to the debug log in the clear: a new
  `talkpipe.util.config.redact()` masks key/token/password/secret/connection
  string values, and the config loader, `add_config_values`, and the email
  segments log through it. The MongoDB segments no longer log connection strings
  or full documents.
- The bandit scan reports LOW-severity / LOW-confidence findings too (the
  tree is clean at that level).
- Bounded the buffers that could previously grow without limit for the life of
  a process: the `threaded` segment's queue (new `maxsize` parameter, default
  100; the producer thread is now shut down when the consumer stops early),
  the `fork` output queue (bounded like its inputs, with feeding moved to its
  own thread so bounded queues cannot deadlock, and an upstream error now
  propagates instead of hanging), the robots.txt parser cache (an LRU of 256
  domains), and the workbench's log capture (10,000 entries, oldest dropped)
  and compiled-script store (100 entries, least recently used evicted).
- Made the component registry, the configuration cache, the workbench's
  suggestion availability cache, and the persistent `ExpiringDict` safe to use
  from several threads at once: concurrent lookups no longer race on lazy
  discovery, the config is published only once fully built, and mutations to
  the on-disk cache are serialized.
- Library logging no longer surprises host applications: importing `talkpipe`
  installs a `NullHandler` on the `talkpipe` logger, importing the workbench
  module no longer reconfigures the root logger (that now happens only in its
  `main()`), the two remaining library `print()` calls go through logging (the
  interactive `prompt` source still shows a one-line error on stderr), and the
  documentation for `configureLogger` / `configure_logger` now states that it
  reconfigures the calling process's logging.
- Every network client now carries a timeout so a hung server fails a pipeline
  instead of blocking it forever. `llmPrompt`, the Ollama/OpenAI/Anthropic
  prompt adapters and the Ollama/OpenAI embedding adapters accept a `timeout`
  (seconds; default from the `llm_timeout` config key, 120 if unset);
  `sendEmail`/`readEmail` and `send_email`/`fetch_emails` accept `timeout`
  (`email_timeout`, default 30); `mongoInsert`/`mongoSearch` accept `timeout`
  (`mongo_timeout`, default 30, applied as server-selection and connect
  timeouts). Prompt adapters that take no `timeout` (such as `eliza`) keep
  working; asking them for one raises `ValueError` rather than being ignored.
- Connections are released on every exit path: the `rss` source closes its
  SQLite connection, `readEmail`/`fetch_emails` log out of IMAP, and
  `mongoInsert`/`mongoSearch` close their client even when the consumer stops
  early or an error is raised mid-stream.
- `ChatterlangServer.stop()` now actually stops a server started in the
  background (it previously logged and did nothing): the server runs under a
  `uvicorn.Server` whose exit flag `stop()` sets before joining the thread.
- `LanceDBDocumentStore` logs a warning naming the operation and table when
  `get_document`, `vector_search`, `delete_document`, `update_document`,
  `count`, or `list_ids` swallows an exception; the neutral return values are
  unchanged, so a LanceDB outage is no longer indistinguishable from an empty
  database.
- Fixed `configure_logger` (and the `configureLogger` segment) raising
  `NameError` when `logger_files` was given without `logger_levels`. File
  handlers now take the target logger's effective level, so the two options
  work independently.
- The `snippet` segment now logs a warning when its `script_source` is not an
  existing file and is being treated as inline script text, and raises
  `FileNotFoundError` when the value clearly looks like a path (a single
  token containing a path separator or ending in `.script`/`.txt`), instead
  of surfacing a confusing parse error for a mistyped filename.
- `fork` now propagates an exception raised inside a branch to the caller once
  the other branches have drained. Previously a crashed branch was
  indistinguishable from an empty one. Also removed a spurious
  `Queue.task_done()` call in the branch worker.
- The `chatterlangServer` HTTP handlers that run pipelines (`/process`,
  `/history`) are now plain synchronous handlers so FastAPI runs them in its
  threadpool; previously they were `async def` and blocked the event loop for
  the duration of each pipeline run. The SSE output stream no longer blocks the
  loop while waiting for output.
- Declared the `stripBase64` segment in the `talkpipe.segments` entry points,
  so it is available by name without first importing its module. A new test
  asserts every decorator-registered source and segment has an entry point.
- Added `RELEASING.md` describing how a release is cut: the version comes
  from the git tag via setuptools_scm, the tag conventions, the publish
  workflow, and fast-forwarding `main` afterwards.

## 1.0.0b2 (2026-08-16)

- Fixed the `chatterlangServer` segment's `$VAR` form of `form_config`, which
  passed the variable name to `get_config` as its `reload` flag and so used the
  entire config as the form definition. The named variable is now looked up in
  the config, matching the `chatterlang_serve` CLI; an unset variable still
  falls back to treating the name as a file path.
- Fixed `ragToText` failing on the first item when `append_sources_to_output`
  is `False` and no `set_as` is given: the source-appending segment is now
  omitted entirely when there is nothing to append, so the pipeline yields the
  LLM answer directly (as text without `set_as`, or in that field with it).
- Tightened the mypy gate two steps towards `strict`: `disallow_incomplete_defs`
  and `disallow_untyped_defs` are now on, so every function in `src/` must be
  fully annotated (parameters and return). Roughly 430 functions across the
  package -- the built-in segments, the ChatterLang parser/compiler and
  server, the LLM adapters, and the data/search/util helpers -- received
  their missing annotations; no runtime behavior changed. `warn_return_any`
  is on as well, so a typed function cannot leak an untyped value from a
  stubless library through its return; the handful of such sites (numpy
  `tolist()`, `json.load`, config lookups, SDK responses) now type or convert
  the value explicitly.
- talkpipe now ships a PEP 561 `py.typed` marker, so type checkers in
  downstream projects use its annotations instead of treating the package as
  untyped. To make that useful, `@source`, `@segment`, and `@field_segment` are
  typed decorators: `@segment()` on a function `(items: Iterable[T], ...params)
  -> Iterable[U]` yields a factory typed `(...params) -> AbstractSegment[T, U]`,
  and `@register_source` / `@register_segment` accept and return whatever they
  wrap unchanged. Consumers can therefore turn on mypy's
  `disallow_untyped_decorators`. Exposing the real types surfaced a few
  annotations that were narrower than the code (all corrected, no behavior
  change): `diagPrint`'s `output` accepts `None` and `level` accepts a numeric
  level as well as a name; the RAG pipelines' `diagPrintOutput` is a `str |
  None` output target, not a bool; `echo`'s `delimiter` defaults to `","` in the
  function signature and accepts `None`; `searchLanceDB`'s `path` is `str |
  None` (it already raised a clear error on `None`); segments declared to take
  an `Iterator` now take any `Iterable`.
- mypy now runs in `strict` mode on `src/`, completing the tightening
  roadmap: every generic type carries its parameters (`dict[str, Any]`,
  `AbstractSegment[Any, Any]`, ...), calls into untyped code and untyped
  decorators are errors, and re-exports are explicit. Two things are visible
  from outside: `field_segment` factories are typed via a small
  `FieldSegmentFactory` protocol, and imports that relied on implicit
  re-exports (`talkpipe.pipe.io.AbstractSegment`,
  `talkpipe.util.data_manipulation.parse_key_value_str`) now come from their
  defining modules -- the public re-exports in `talkpipe`, `talkpipe.pipe`,
  `talkpipe.llm`, and `talkpipe.chatterlang` already declare `__all__` and are
  unchanged.

## 1.0.0b1 (2026-08-15)

- Resolved the dependency vulnerabilities reported by the `safety` scan
  (149 findings, now zero) without changing behavior or adding dependencies:
  - Declared dependencies that were previously unbounded now carry a security
    floor — the lowest release of that package with no known vulnerability —
    so a resolver can no longer select a known-vulnerable old release. Affects
    `prompt_toolkit`, `pydantic`, `requests`, `numpy`, `python-docx`, `pandas`,
    `feedparser`, `lxml`, `lxml_html_clean`, `fastapi`, `ipywidgets`,
    `pymongo`, `scikit-learn`, `uvicorn`, `pyyaml`, `pytest`, `pytest-cov`,
    `anthropic`, `Pillow`, and `pypdf`. Every floor is well below the version
    already being resolved, so nothing about an actual install changes.
  - The `starlette` security override moves from `>=0.49.1` to `>=1.3.1`,
    covering the advisories published since that pin was added.
  - The `pypdf` floor is what protects installs against CVE-2026-71870 and
    CVE-2026-71852, both unbounded memory/CPU consumption on crafted PDFs
    (large `/ToUnicode` streams and large CID font width ranges); releases
    below 6.15.0 are affected. (Development note, not part of any install: the
    committed `uv.lock` was refreshed to match, moving `pypdf` 6.14.2 ->
    6.16.1.)
  - The `safety` scan now actually gates CI. `.safety-policy.yml` no longer
    auto-ignores findings against the installed environment or against
    unpinned declared requirements, and the bandit and safety report steps no
    longer swallow a scanner failure with `|| true`, so a new advisory turns
    the build red instead of passing silently.
  - When no `SAFETY_API_KEY` is available the scan falls back to the free
    vulnerability database (`safety check`) instead of failing for lack of
    authentication. Both paths still fail the build on a known vulnerability;
    the fallback's data is simply older than the authenticated scan that gates
    pushes.
- Adopted ruff (lint and formatting) and a gating mypy baseline for the
  library, which previously had no lint tooling: an explicit rule set and a
  permissive-but-gating mypy configuration in `pyproject.toml`, tools pinned to
  a minor series, an opt-in pre-commit config, and a standalone `lint` CI job
  that the security scan and container build depend on. The autofixes and
  formatter were applied across the tree; the remaining findings were fixed by
  hand (exception chaining, module loggers instead of the root logger, explicit
  `__all__` for package re-exports, shared test fixtures registered as a pytest
  plugin). Typing `assert`s in library code became explicit checks that raise a
  descriptive error, since asserts are stripped under `-O`. No runtime
  behavior changed.

## 0.14.2 (2026-07-28)

- Made the `downloadURL` segment far more likely to succeed on real-world
  pages, without new dependencies:
  - Requests now send a browser-like User-Agent (configurable via the
    `user_agent` config key) plus `Accept`/`Accept-Language` headers, instead
    of the literal `*` many sites reject as a bot.
  - Transient failures — connection errors, timeouts, HTTP 408/429/5xx — are
    retried with exponential backoff (new `retries` parameter, default 2),
    honoring the server's `Retry-After` header.
  - Any 2xx response is accepted instead of only 200.
  - Pages served without a declared charset are decoded with requests'
    content-based encoding detection rather than the ISO-8859-1 fallback,
    fixing mojibake on undeclared-UTF-8 pages.
  - robots.txt fetches send the same identification headers as page fetches.
- Reused loaded model2vec `StaticModel`s across `Model2VecEmbedder`
  instances: models are cached for the life of the process (keyed by loader
  class, model name, revision, and cache folder), so applications that rebuild
  pipelines frequently no longer reload the vectorizer or contact the Hugging
  Face Hub on every construction.
- Streamlined the README for readability, and documented that building a
  large vector database inside a container needs the podman machine VM to have
  more than its default memory allocation.

## 0.14.1 (2026-07-22)

- `makevectordatabase` caps the number of glibc malloc arenas at startup
  (new `util.os.limit_malloc_arenas()`; defers to an explicit
  `MALLOC_ARENA_MAX`; no-op without glibc). Long LanceDB ingestions had grown
  resident memory without bound because freed memory stranded in per-thread
  arenas under the multithreaded writer; measured peak RSS dropped by about a
  third with no throughput change.
- Added a workbench video demo to the documentation.

## 0.14.0

- ChatterLang Workbench fixes found in usability testing:
  - Editor hint popups (the autocomplete list and the hover help) now mount on
    `document.body` (CodeMirror `tooltips({parent})`) and carry an explicit
    workbench-owned `z-index`. Inside the editor pane, Firefox's fallback to
    absolute tooltip positioning clipped any part of a hint overlapping the
    right-hand Suggestions panel; hints now always draw above the panels in all
    browsers.
  - Clicking a suggestion in the Suggestions sidebar now replaces the partial
    (or complete) component/parameter name the cursor sits against instead of
    appending after it — typing `llmP` and clicking `llmPrompt` yields
    `llmPrompt`, not `llmPllmPrompt`.
  - The Output and Logs panes scroll to the bottom as new lines arrive.
    Previously a long output grew the pane beyond its box (flex min-height),
    so the pane never actually scrolled.
  - New copy and save buttons next to the clear (trash) button on the
    Output/Logs bar copy the visible pane to the clipboard or download it as a
    text file.
  - When no suggestion LLM is configured, the sidebar status and `/api/suggest`
    error now spell out that an LLM endpoint needs to be configured and give
    example providers ("such as ollama, openai, anthropic, ..." — plugins can
    register additional sources) rather than the bare "no model configured".
  - Hover help is styled again: current CodeMirror wraps hover content in a
    `.cm-tooltip-hover` host, so the old `.cm-tooltip.workbench-hover` compound
    selector never matched and the card rendered unstyled/unbounded.
  - Editor hint popups no longer jitter on Firefox. Firefox fails CodeMirror's
    fixed-positioning probe on every measure cycle, so each update positioned
    the tooltip as fixed and then rewrote it as absolute — a per-keystroke
    double paint. Tooltips now use absolute positioning explicitly.
  - The autocomplete popup no longer slides around when it opens near the right
    edge of the window. There CodeMirror places it at (viewport right − popup
    width), and the popup's natural width changes as typing filters the option
    list, moving it horizontally on every keystroke; the list now has a fixed
    width so the clamped position is constant.
  - Editor hints can no longer be permanently lost to a slow server start. The
    component reference powers the autocomplete popup, hover help, and the
    sidebar's "Likely next" list, but the frontend gave up fetching it after
    ~22s of cache-warming 503s — leaving every non-LLM hint dead until a page
    reload. It now retries through the whole warm-up, the sidebar shows
    "Loading the component reference…" (or a failure notice) instead of an
    empty list, and everything re-renders by itself the moment the reference
    arrives.
  - The heuristic "Likely next" list and the editor autocomplete no longer wait
    for the LLM before appearing. The suggestions panel used to stay hidden
    until `GET /api/settings` returned, and that endpoint probes the model
    before answering; the panel now shows as soon as the (fast) stats API
    responds, with the AI section reading "Checking LLM availability…" until
    the probe resolves.
  - The ollama and openai availability probes cap their test completion at one
    token (as the anthropic adapter already did). An uncapped probe ran a full
    generation — minutes on a thinking model — before the workbench settings
    endpoint could answer.
  - Interactive chat now shows the real error in the output pane. Because the
    pipeline runs lazily while the response streams, a provider failure
    (e.g. a missing Ollama model, whose message includes an `ollama pull` hint)
    previously aborted the stream and the browser reported a meaningless
    "network error"; the actual message is now written into the stream body.
  - The suggestions sidebar no longer mislabels a missing provider package as an
    unreachable model. When a provider dependency is not installed, the status
    now surfaces the install hint (e.g. "Ollama is not installed. Please install
    it with: `pip install talkpipe[ollama]`") instead of pointing at
    `TALKPIPE_OLLAMA_SERVER_URL`.
  - The workbench masthead now reads "ChatterLang Workbench", matching the page
    title, startup banner, `--help`, and documentation.

- Added `build_rag_database()` (talkpipe.pipelines.vector\_databases), a
  unified RAG-ingestion driver shared by the `makevectordatabase` CLI and
  downstream applications such as talkpipe-vault. Internally it is a
  standard `|` pipeline — `ProcessDocumentsSegment | (tally) | LLMEmbed |
  add_to_lancedb | (tally)`, using two private tally segments that share a
  counter object to infer embedding drops. Compared with composing
  `ProcessDocumentsSegment | MakeVectorDatabaseSegment` by hand it adds a
  robustness contract: a preflight test embedding fails fast
  (`EmbedderPreflightError`) when the embedder is unreachable or
  misconfigured, an optional expected-dimension check fails fast
  (`EmbeddingDimensionMismatchError`) instead of erroring on the first
  LanceDB write, over-long chunks are truncated by default instead of
  aborting the run, chunks whose embedding fails are counted and returned
  (`RagIngestResult.chunks_skipped`) instead of dropped silently, and
  "chunks extracted but none embedded" raises `RagIngestError` so a dead
  embedder cannot masquerade as empty documents. The CLI now reports
  files/skipped counts, gained `--on_token_overflow`
  (error|truncate|chunk\_pool, default truncate — a behavior change: an
  over-long chunk previously aborted the run), and exits non-zero with a
  clear message on ingest errors. `MakeVectorDatabaseSegment` gained an
  `on_token_overflow` passthrough (default `error`, unchanged).

- Improved workbench suggestion quality on fresh workspaces (cold start):
  - The LLM prompt's few-shot slot falls back to the built-in examples and
    tutorial seed scripts when the user's saved pipelines yield fewer than
    three similar matches, so the model always sees complete, well-formed
    ChatterLang; user pipelines still rank first as the workspace grows.
  - Suggestions are now grammar-aware: the server classifies the cursor
    position (statement start, after INPUT FROM, pipe stage, after a stage,
    inside `[...]`), tells the model what is valid there, and drops returned
    suggestions that are invalid at that position (e.g. a source
    mid-pipeline). Each suggestion carries ready-to-insert text — clicking
    `echo` on an empty script inserts `INPUT FROM echo[...]`, not a bare name.
  - The sidebar's heuristic "Likely next" list applies the same rules: it
    filters candidates by positional validity, shows the insertable form,
    re-ranks when the cursor moves, and inside `[...]` lists the enclosing
    component's parameters instead of unrelated components.
  - The prompt now includes full parameter signatures (name, type, default,
    description) for the most plausible candidates at the cursor and requires
    double-quoted string values, so params\_hint suggestions use real
    parameter names and valid syntax.
- Documented `llmPrompt`'s model sources as a plugin architecture: `ollama`,
  `openai`, and `anthropic` ship built-in, additional sources can be
  registered at runtime via `registerPromptAdapter`, and `eliza` is intended
  for testing only. The source parameter descriptions no longer imply a
  closed two-source list.
- Fixed friction points found during a second workbench-focused
  newcomer-simulation usability pass:
  - ChatterLang compile errors now recognize a source name used in segment
    position (and vice versa): a script like `echo` reports "Segment 'echo'
    not found, but a source named 'echo' exists. Sources start a pipeline:
    INPUT FROM echo | ..." instead of dumping all ~96 segment names without
    ever mentioning that `echo` exists.
  - Workbench lint (and the Check button) now validates parameter names on
    function-based components such as `echo` by reading the wrapped function's
    real signature, with a close-match hint (e.g. `delimeter=` gets
    "Did you mean 'delimiter'?"). Previously misspelled parameters on most
    components passed lint and Check silently and only failed at run time,
    although the docs claimed lint caught them.
  - `POST /api/suggest` now reports why LLM suggestions are unavailable in its
    `error` field (e.g. "no model configured", "LLM suggestions disabled
    (--no-llm-suggestions)") instead of returning `error: null`.
  - Declining the "Pipeline exists — overwrite?" confirmation returns to the
    Save-As dialog with the typed name and description intact, instead of
    silently discarding them.
  - Typing `[` after a component name immediately opens the parameter
    autocomplete list (previously it required another keystroke or
    Ctrl-Space).
  - The startup banner says "Starting ChatterLang Workbench at ..." and the
    browser tab is titled "ChatterLang Workbench", matching the documentation.
  - The workbench doc's HTTP API table now lists the request payloads
    (notably `/go` expects `{"id", "user_input"}`).

- Fixed friction points found during a workbench-focused newcomer-simulation
  usability pass:
  - `chatterlang_workbench --load-module` now works together with `--reload`:
    custom module paths are recorded in the environment and imported at app
    startup, so the auto-reloader's subprocess loads them too. Previously the
    reload child silently lost all custom components ("Segment ... not found").
  - The workbench suggestion sidebar and settings dialog now report *why* no
    LLM is available instead of always saying "No LLM configured": a
    configured-but-unreachable Ollama model names the server URL that was
    probed and points at `TALKPIPE_OLLAMA_SERVER_URL`, suggestions disabled
    via `--no-llm-suggestions` say so, and a stale `settings.json` naming an
    unknown source is called out. `PUT /api/settings` now rejects unknown
    LLM sources with a 422 instead of silently storing them.
  - Loading an example from the Examples menu now detaches the editor from the
    currently open pipeline (scratch buffer), so a reflexive Save can no longer
    overwrite a saved pipeline with example code; unsaved scratch work is now
    also protected by the discard-changes confirmation, which previously only
    guarded edits to saved pipelines.
  - The workbench UI no longer uses native `prompt()`/`confirm()`/`alert()`
    dialogs: rename uses the same styled dialog as Save As (and can edit the
    description), and delete/overwrite/discard confirmations use a styled
    confirm dialog.
  - The bottom Logs tab now fetches and polls logs when opened; previously it
    stayed empty until the toolbar Logs button was clicked.
  - Heuristic "Likely next" suggestions no longer offer sources (invalid after
    a `|`) when falling back to pipeline-start statistics mid-pipeline, and
    clicking a suggestion no longer inserts a double space after "| ".
  - The editor takes keyboard focus on page load, and the `--help` text
    describes the workbench (instead of a generic "Run the Talkpipe server")
    and documents that Settings-dialog values take precedence over the
    `--suggest-source`/`--suggest-model` flags.
  - The workbench doc page (`docs/api-reference/chatterlang-workbench.md`) was
    rewritten for the current app: it now covers `--workspace`,
    `--suggest-source`, `--suggest-model`, and `--no-llm-suggestions`, the
    editor features (autocomplete, hover help, lint, Check), the pipeline
    workspace and `.script` file format, the suggestions sidebar and its LLM
    resolution order, the remote-Ollama `TALKPIPE_OLLAMA_SERVER_URL` note, the
    HTTP API, and new troubleshooting entries — and consistently calls the app
    the ChatterLang Workbench rather than "the ChatterLang Server".
- Rewrote the ChatterLang Workbench into a full pipeline development
  environment. The editor is now CodeMirror 6 (vendored into the package —
  no CDN or network access at runtime) with ChatterLang syntax highlighting,
  context-aware autocomplete (sources after INPUT FROM/NEW, segments after
  `|`, parameter names inside `[...]`), hover documentation for components
  and parameters, and live syntax checking with did-you-mean hints plus an
  explicit full-compile Check button. Pipelines can be saved, loaded,
  renamed, and deleted in a workspace of plain `.script` files (default
  `~/.talkpipe/workbench`, `--workspace` to override) that remain directly
  runnable by `chatterlang_script`. A suggestions sidebar proposes likely
  next segments two ways: instant rankings mined from the built-in examples,
  shipped tutorial scripts, and the user's own saved pipelines, and
  LLM-generated suggestions with rationales (model resolved through the
  standard TalkPipe configuration, overridable via `--suggest-source` /
  `--suggest-model` or the in-app settings dialog; degrades gracefully to
  heuristics-only when no model is available, and `--no-llm-suggestions`
  disables the LLM layer entirely). New endpoints back these features:
  `/api/reference` (component reference as JSON), `/api/lint`,
  `/api/pipelines` CRUD, `/api/suggest`, `/api/suggest/stats`, and
  `/api/settings`.

## 0.12.7

- Fixed process memory climbing steadily when extracting many PDFs (e.g. a
  long vault ingest over a PDF-heavy corpus). pypdf's reader object graph is
  full of reference cycles, and parsing a large file promotes it to GC
  generation 2, where dead readers accumulate between Python's rare full
  collections; by the time one runs, the heap is fragmented and the memory is
  never returned to the OS, so RSS ratchets up permanently. `extract_pdf` now
  drops the reader and runs a full garbage collection after each file
  (~25ms), which keeps RSS flat: extracting 150 large PDFs previously grew
  RSS by 72MB and climbing, now under 2MB total. A cheaper generation-1
  collection was measured and does not help, since the reader graph reaches
  generation 2 during its own file's parse.

## 0.12.6

- Fixed embedded base64 payloads (e.g. images pasted into Markdown or HTML)
  poisoning vector search. A base64 blob tokenizes to nothing the embedding
  model recognizes, so its chunk embeds to a zero or degenerate vector — and
  under L2 distance against normalized embeddings, a zero vector is closer to
  every query than any unrelated real document, so one pasted image could
  outrank real content across all searches. Two layers of defense: the new
  `stripBase64` segment (`talkpipe.data.text.cleaning.strip_base64_blobs`)
  removes data URIs and long base64 runs from text while preserving the
  surrounding prose, and is applied by default in the vector-database
  indexing pipeline (`strip_base64=False` to opt out); and `addToLanceDB`
  now skips items whose vector has zero magnitude with a warning naming the
  document id (`skip_zero_vectors=False` restores the old behavior).

## 0.12.5

- Fixed `indexWhoosh` degrading quadratically when committing frequently
  (small `commit_seconds`, e.g. the commit-per-document watch configuration):
  60k docs took 988s with 5-second commits vs 42s for a single commit; now
  38s. Two compounding causes: every document went through Whoosh's
  `update_document`, which searches all committed segments for the unique
  doc_id — even though `indexWhoosh` generates fresh UUIDs that can never
  match when no doc_id is supplied — and every commit re-merged the
  accumulated segments. Documents without a caller-supplied doc_id are now
  appended with `add_document` (no per-document search), and append-only
  intermediate commits skip merging, with every 20th commit merging to keep
  the segment count bounded. Commits covering genuine upserts still merge
  every time, since `update_document`'s per-document search is only cheap
  when the segment count stays low. Memory was never at risk on this path —
  Whoosh's writer spills postings to disk at `limitmb` (128MB).
- Fixed mapping a field to `doc_id` in `indexWhoosh`'s `field_list` (e.g.
  `"id:doc_id"`) crashing with `Schema() got multiple values for keyword
  argument 'doc_id'`. The documented upsert behavior was therefore
  unreachable; it now works — items whose doc_id already exists replace the
  earlier document.

- Fixed `addToLanceDB` slowing down and steadily consuming memory during long
  ingests. Three compounding causes: every batch used `merge_insert` (an
  upsert), which without a scalar index on `id` scans the whole table per
  batch — O(n²) over an ingest — even when `doc_id_field` was unset and the
  freshly generated UUIDs could never match an existing row; every batch also
  committed a new table version whose fragments and manifests accumulated by
  the thousands because optimization only ran at the very end; and
  `optimize()` never pruned versions newer than LanceDB's week-long default
  retention. Now rows are appended directly when `doc_id_field` is unset,
  upserts keep a BTree index on `id`, the table is optimized periodically
  during ingest (new `optimize_every` parameter, default every 5000 rows; also
  exposed on `makeVectorDatabase`), and optimization prunes table versions
  older than two minutes. On a 50k-row ingest this cut wall time from 87s to
  8s and peak memory from 1.4GB to 0.8GB, with per-batch cost now flat instead
  of growing.

- `ReadFile` no longer aborts a batch when a single file with a supported
  extension fails to be read (for example a truncated or corrupt PDF, which
  pypdf surfaces as `Stream has ended unexpectedly`). Such a file is now logged
  at WARNING with its path and the error, then skipped so the remaining files
  still get processed. This mirrors the existing `skip_unsupported` behavior for
  unsupported extensions. Pass `skip_errors=False` to restore the previous
  behavior of raising the extractor's error.
- Updated model2vec to work with locally downloaded models.  If the "model" is
  an existing path, it treats that as the directory containing the model2vec
  compatible model.

## 0.12.4

- Improvements to documentation to emphasize non-reliance on different providers.
- Fixed friction points found during a Tutorial 3-focused newcomer-simulation
  usability pass:
  - `chatterlang_serve` now compiles the `--script` at startup and exits with the
    compile error instead of starting a healthy-looking server whose first request
    fails. Previously a script referencing an unregistered segment (e.g. when
    `--load-module` was forgotten) surfaced only as an opaque
    `Internal Server Error` on first submission, with the useful
    "Segment ... not found" message hidden in the server console.
  - A missing `--load-module` file is now a fatal startup error (previously a
    log warning the server sailed past), and a missing `--form-config` file
    prints a clean one-line error instead of a traceback; both explain that
    relative paths resolve against the current directory.
  - If a script compile error does slip through to request time, the HTTP
    response now carries the compile message in its `detail` field instead of a
    bare 500.
  - Tutorial 3 gained the "Using a Different LLM Provider" section Tutorial 2
    already had, additionally covering the `source`/`model` parameters on the
    tutorial's custom LLM-calling segments and the need to rebuild the Tutorial 2
    vector index if the embedding model changes. All three tutorials now place
    the section directly after Prerequisites, where a reader picking a backend
    sees it before running anything — Tutorial 1 gained one (for Step 1's
    `llmPrompt` segments; its other steps make no LLM calls) and Tutorial 2's
    moved up from the end of the page. The sections (and the prerequisites'
    install lines) now also spell out that `pip install talkpipe[all]` includes
    every provider integration (Ollama, OpenAI, Anthropic), and that each LLM
    segment takes its own `source`/`model`, so providers can be switched — or
    mixed within one pipeline — without further installs. The main README makes
    the same point where its examples start: a note in the Quick Start (after
    the provider install block) states that any provider works in any example
    via the `source`/`model` (or `embedding_source`/`completion_source`)
    parameters, and Examples 1–5 carry a one-line reminder linking back to it.
  - Tutorial 3 README: the Quick Start now says to stop the previous step's
    server before starting the next (the steps share the default port, matching
    Tutorial 2's wording); the troubleshooting table gained rows for remote
    Ollama servers and for the actual wrong-directory symptoms
    (`Custom module file not found` / `Configuration file not found`); and the executive
    summary's 500–750-word figure is now described as approximate, since output
    length varies with the model.
  - Renamed Tutorial 3's `step3_extras.py` to `step_3_extras.py` to match the
    `step_1_extras.py`/`step_2_extras.py` pattern (and Tutorial 2's
    `step_3_extras.py`), and file_structure.md now lists the Windows `.bat`
    launchers it previously omitted.

- Fixed friction points found during a second Tutorial 2-focused newcomer-simulation
  usability pass:
  - `chatterlang_serve` pages now use the form config's `title` in the browser-tab
    `<title>` (and page heading) when `--title` isn't given, so Tutorial 2's
    "Story Search by Example" shows up in the tab instead of the generic
    "JSON Data Receiver". An explicit `--title` still wins, and the old default
    remains when neither is set.
  - The tutorial prerequisites now link to the Ollama download page — previously a
    newcomer with no Ollama anywhere was told to `ollama pull` with no pointer to
    where Ollama itself comes from. Tutorial 3's Ollama prerequisite also gained the
    remote-server `TALKPIPE_OLLAMA_SERVER_URL` note that Tutorials 1 and 2 already had.

- Fixed friction points found during a Tutorial 2-focused newcomer-simulation
  usability pass:
  - The Ollama *embedding* connection error now names the server URL it tried and includes
    a copy-pastable `export TALKPIPE_OLLAMA_SERVER_URL=http://your-ollama-host:11434`
    example, matching the chat adapter's existing behavior. Previously Tutorial 2's Step 1
    failed with only the upstream client's "check that Ollama is downloaded, running and
    accessible" message, which misdirects users whose Ollama runs on another machine.
  - Tutorial 2 README: prerequisites and troubleshooting now cover remote Ollama servers
    via `TALKPIPE_OLLAMA_SERVER_URL`, mirroring Tutorial 1; the Quick Start no longer says
    to POST to the base URL for the API (that returns 405) — it points at `/process` with
    a curl example showing the expected `{"example": ...}` body; and it now says to stop
    the previous step's server before starting the next, since Steps 2 and 3 share the
    default port.
  - Tutorial 2 gained a "Using a Different LLM Provider" section: the scripts hardcode
    `source="ollama"`, but switching providers is a `source`/`model` parameter change plus
    an API key — including the caveat that changing the embedding model requires
    re-running Step 1 so index and query vectors match. The tutorials index no longer
    implies swapping LLM providers requires custom segments or plugins.
  - Tutorial 2's prerequisites no longer claim Tutorial 1 must be completed first — the
    pre-generated `stories.json` shipping with the repository is enough to start there.
  - Added the missing trailing newline to Tutorial 2's `Step_2_SearchByExample.sh`.

- Fixed friction points found during a third Tutorial 1-focused newcomer-simulation
  usability pass:
  - The remote-Ollama examples in the Tutorial 1 README, the quickstart, and the Ollama
    connection error no longer use an `http://<host>:11434` placeholder — pasted verbatim,
    the angle brackets are parsed as a shell redirection and fail with a baffling
    `bash: host: No such file or directory`. They now use the paste-safe
    `http://your-ollama-host:11434` (docs additionally say to substitute the server's
    address), so a literal paste produces a comprehensible connection error instead.
  - Tutorial 1's Troubleshooting table gained a row for the
    `Error: Ollama is not installed` failure, pointing at
    `pip install "talkpipe[ollama]"`, so the fix is findable before the first failed run.

- Fixed friction points found during a second Tutorial 1-focused newcomer-simulation
  usability pass (F-003, F-004):
  - The Ollama model-not-found error no longer prints `(status code: 404)` twice — the
    re-raised `ResponseError` now embeds the original error text without its status-code
    suffix, which `ResponseError.__str__` appends again. (F-003)
  - Tutorial 1's `Step_3_SearchStories.script` header no longer describes a command-line
    interface that doesn't exist; it now correctly names the two real interfaces, the
    REST API at `/process` and the web search form at `/stream`. (F-004)

- Fixed friction points found during a Tutorial 1-focused newcomer-simulation usability pass
  (F-002, F-003, F-005, F-006, F-007, F-008, F-009, F-011, F-012, F-013):
  - `writeString` and `writePickle` no longer open (and truncate) their output file before
    the first item arrives, so an upstream failure — e.g. Tutorial 1's Step 1 with Ollama
    unreachable — leaves a pre-existing file (like the tutorial's shipped `stories.json`)
    intact. An input stream that completes empty still produces an empty file. (F-013)
  - `chatterlang_script` now prints a one-line `Error: <message>` (exit 1) for runtime
    pipeline failures, matching its existing compile-error behavior; `--verbose` restores
    the full traceback. Previously an unreachable LLM produced a ~40-frame traceback of
    generator internals. (F-003)
  - The Ollama connection error now includes a copy-pastable
    `export TALKPIPE_OLLAMA_SERVER_URL=http://<host>:11434` example. (F-012)
  - Tutorial 1 README: prerequisites and troubleshooting now cover remote Ollama servers
    via `TALKPIPE_OLLAMA_SERVER_URL` (F-002); the Quick Start no longer claims the REST
    API is at the base URL — it is at `/process`, POSTing to the base URL returns 405
    (F-005); the skip-Step-1 tip notes that running Step 1 overwrites the included
    `stories.json` (F-006); the extras install commands are quoted for zsh compatibility
    (F-007); and prerequisites tell readers to clone the repository, since the tutorial
    files are not in the pip package (F-011).
  - Tutorials index: added the same clone step (F-011) and clarified that the 5-minute
    path uses the included `stories.json`, resolving the contradiction between the
    "Get Started in 5 Minutes" heading and the ~5-10 minute Step 1 (F-009).
  - Removed a generated `stories.json` accidentally committed at the repository root
    (it made running tutorial scripts from the wrong directory appear to succeed against
    the wrong data) and gitignored the tutorials' generated `full_text_index/`
    directories. (F-008)

- Fixed friction points found during a follow-up newcomer-simulation usability pass (F-003,
  F-007, F-008, F-009, F-011):
  - `docs/api-reference/talkpipe-ref.md` described a `chatterlang_reference_generator`
    CLI that no longer exists: a `[root_or_package]` first argument (rejected by the
    actual command), "Analyze Custom Package" / "Analyze Directory" examples, wrong
    default output filenames (`talkpipe_ref.*` vs the actual `chatterlang_ref.*`), and
    file-based browser auto-discovery (`talkpipe_ref.txt` / `unit-docs.txt`) that the
    registry-introspecting browser never does. The page now documents the real
    registry-based behavior of both tools. (F-007)
  - `chatterlang_reference_generator` treated any two arguments as output filenames, so
    a guessed flag like `--output_dir ./refdocs` silently wrote an HTML file literally
    named `--output_dir`. The CLI now uses argparse: unknown options are rejected,
    `-h/--help` works, and a lone output path errors out ("provide both html_out and
    text_out, or neither"). (F-007, F-008)
  - ChatterLang `CompileError`s raised from the Python API no longer chain the internal
    `KeyError`/`TypeError`/`ParseError` (`raise ... from None`), since the message
    already embeds the cause; tracebacks shrink to a single chain with the "Did you
    mean" text at the bottom. (F-003)
  - The `print` segment now flushes stdout per item, so pipeline output keeps its order
    relative to `progressTicks`' stderr output when redirected to a file or pipe. (F-009)
  - README now links `chatterlang_reference_browser` to `docs/api-reference/talkpipe-ref.md`
    in the Key Applications list, Command-Line Tools list, and Quick Reference table,
    which previously had no doc link for it. (F-011)

- Fixed friction points found during a newcomer-simulation usability pass:
  - `chatterlang_serve` printed its "ChatterLang Server Started" banner even when uvicorn
    failed to bind the port, leaving a success banner next to dead URLs. The server now
    pre-checks the host/port and fails fast with a clear TalkPipe-level error (exit 1 from
    the CLI) when the port is taken, blocked, or the host cannot be resolved.
  - `makevectordatabase` silently exited 0 after indexing nothing when the input pattern
    matched no files. It now exits 1 with `error: '<pattern>' matched no files`, and also
    exits 1 with a warning if the matched paths yielded zero indexed chunks.
  - ChatterLang syntax errors caused by unquoted string parameter values (e.g.
    `model=llama3.2`) now include a hint that string values must be quoted, instead of
    only parser-grammar jargon ("Expected one of: ,, \s+, ].").
  - An unknown segment/source name with a close-match suggestion ("Did you mean ...?") no
    longer also dumps the full ~100-name registry list; the full list is shown only when
    there is no suggestion to offer.
  - Runtime credential errors in the OpenAI/Anthropic prompt adapters cited the
    repo-relative path `docs/guides/model-and-source-configuration.md`, which doesn't
    exist for pip-installed users; they now link the full GitHub URL.
  - README/quickstart: the remote-Ollama instructions now say the model must already be
    pulled on the remote server (with the `OLLAMA_HOST=... ollama pull` variant), the
    README's first bare ChatterLang snippet now says how to run it
    (`chatterlang_script --script` or `compiler.compile`), and quickstart's
    `pip install talkpipe-some-plugin` placeholder is now clearly marked as
    `<plugin-package-name>`.
  - `extending-talkpipe.md`'s "Example script shape" block used parenthesis call syntax
    (`apiData(url=...)`), which ChatterLang does not parse; changed to bracket syntax.

## 0.12.3

- Fixed several doc-accuracy and rough-edge issues found during usability testing:
  - `docs/architecture/configuration.md`'s example TOML named a dead `ollama_base_url` key;
    it now shows the real `OLLAMA_SERVER_URL` key used by the README and code.
  - `OllamaPromptAdapter` now catches connection failures and re-raises with the server URL
    it tried and a pointer to `TALKPIPE_OLLAMA_SERVER_URL`, instead of a generic SDK error.
  - `serverag` resolved `--embedding_*`/`--completion_*` defaults from the wrong config keys
    (silently always falling through) and only validated provider config on the first query.
    It now resolves the correct keys and builds the pipeline once at startup so a bad or
    missing embedding/completion model or source fails immediately with an actionable error;
    `quickstart.md`'s RAG example now includes the required completion flags.
  - `extending-talkpipe.md`'s third-party plugin snippet registered a source under the
    `talkpipe.segments` entry-point group instead of `talkpipe.sources`; fixed, and added a
    complete end-to-end plugin example (package layout, `components.py`, `pyproject.toml`,
    usage).
  - `talkpipe_plugins --list` only reported the `talkpipe.plugins` entry-point group, so
    components registered via `talkpipe.segments` / `talkpipe.sources` (the pattern most
    third-party plugins use) were invisible even when working correctly. It now lists those
    too.
  - `makevectordatabase` now prints a completion summary (chunk count, output path, table,
    embedding model/source) instead of exiting silently.
  - `SearchResult.prompt_worthy_string` no longer surfaces internal underscore-prefixed
    fields (e.g. the auto-generated `_doc_id`) to the LLM, so RAG answers over string-indexed
    documents (no `title`/`source` field) don't cite a bare UUID.
  - The misspelled segment aliases `addToLancDB` / `searchLancDB` remain functional for
    backward compatibility but are now hidden from `available_names` (compiler error
    suggestions) and `talkpipe_plugins --list` via a new `DEPRECATED_ALIASES` set in the
    registry, so newcomers aren't shown two spellings with no indication which is canonical.
  - Documented that `embedding_source="model2vec"` downloads the model from Hugging Face on
    first use (cached after that); README tip and the model2vec guide now call this out.
- Fixed a data-corruption bug in `makevectordatabase`'s document pipeline: `ProcessDocumentsSegment`
  shingled chunks across file boundaries (no per-document grouping), so two small input files could
  be merged into a single indexed row with the content of both but the source/title of only the last
  one, and RAG citations would then point at the wrong file. `ShingleText` is now grouped by `source`
  so shingles never cross a file boundary.
- Fixed config key lookups being case-sensitive despite mixed casing conventions across the codebase
  (`OLLAMA_SERVER_URL` vs. `default_model_name`, etc.): `TALKPIPE_*` environment variables now match
  TOML config keys case-insensitively, so `TALKPIPE_default_model_name` and
  `TALKPIPE_DEFAULT_MODEL_NAME` both work. Corrected config key names that had drifted from the
  code in `configuration.md`, `model-and-source-configuration.md` (removed a fictional `DEFAULT_*`
  key layer for `serverag`/`makevectordatabase` that doesn't exist), and
  `makevectordatabase-and-serverag.md`.
- Fixed a self-contradictory compiler error: a segment/source declared via a `talkpipe.segments` /
  `talkpipe.sources` entry point that failed to import was reported as simply "not found," with a
  "did you mean" suggestion pointing at the very name that just failed. `HybridRegistry` now
  captures the underlying import error and the compiler reports it directly (e.g. "was declared by
  a plugin but failed to load: `<error>`") instead of suggesting the broken name as its own fix.
  Also invalidate import caches before entry-point discovery to reduce staleness right after an
  editable install.
- `chatterlang_script` now catches `CompileError` and prints just the error message instead of a
  full Python traceback; pass `--verbose` to see the traceback for debugging.
- Ollama "model not found" (404) responses are now wrapped with an actionable message suggesting
  `ollama pull <model>`, matching the existing treatment of connection errors.
- `talkpipe_plugins` with no arguments now defaults to `--list` instead of silently printing
  nothing.
- Missing `robots.txt` (404) now logs at debug/info instead of warning, since it's a normal,
  expected condition, not an error.
- `LlmBinaryAnswer.Answer` (used by `ragToBinaryAnswer` / `llmBinaryAnswer`) now has a friendly
  `__str__` ("Yes: ..." / "No: ...") instead of printing as a raw Pydantic repr.
- README: added a concrete example value for `TALKPIPE_OLLAMA_SERVER_URL`, and labeled Example 4's
  sample scored output as illustrative/model-dependent (LLM scores vary by model and run).
- Fixed `OllamaPromptAdapter.is_available()` checking the wrong server: it called the `ollama`
  package's module-level `ollama.chat()`, which always targets a `Client` instance created once at
  `import ollama` time (defaulting to `http://127.0.0.1:11434` unless `OLLAMA_HOST` happened to be
  set at that moment) and never re-reads any env var afterward. This ignored TalkPipe's own
  `server_url` / `OLLAMA_SERVER_URL` config entirely, so on machines running a local Ollama without
  the configured model (but with a working remote Ollama server configured), `is_available()` — and
  therefore the `requires_ollama` test fixture and any code checking availability — would report the
  model unavailable even though it was reachable and correctly used everywhere else. It now routes
  through the same `_chat_completion()` helper `execute()` uses, which builds an `ollama.Client`
  pointed at the configured server.
- Added a local `eliza` prompt-adapter source for `llmPrompt` and guided-generation
  segments. The adapter is deterministic (no external API keys), uses the configured
  model name as ELIZA's self-reference, supports multi-turn memory/fact callbacks,
  and provides generic structured outputs for score/binary/term extraction schemas.
  Added a matching ChatterLang example to model/source configuration docs.
- Fixed single-turn (`multi_turn=False`) prompt-adapter state handling so `_summary_message`
  is cleared after each response and does not leak conversation memory between calls.
- Fixed a CI import failure in `talkpipe.chatterlang.registry` by importing `List`
  for the `available_names` return annotation, preventing `NameError` during module import.

## 0.12.2
- Added batch embedding support: embedding adapters expose `execute_one` and `execute_batch`;
  `execute` remains as a deprecated alias for `execute_one` (removed in 1.0). `llmEmbed` extends
  `AbstractFieldSegment`, uses `batch_size` for internal provider batching only (one stream item
  in and one out per document), and rejects list-shaped stream items with `TypeError`.
  When the provider rejects input as too long, `on_token_overflow` controls recovery (default
  `error`): `truncate` shortens by 20% per retry (`truncate_side`), or `chunk_pool` splits into
  `num_chunks` segments and mean-pools. Applied reactively after embed failure; size text upstream
  with `splitText` / `processDocuments` when possible. Batch failures fall back per item so the
  offending chunk can be identified. `max_estimated_tokens` can now pre-truncate inputs with a
  lightweight estimate before embedding, including an intentionally conservative estimate for
  non-ASCII-heavy multilingual text and a denser estimate for encoded-looking PDF extraction artifacts;
  `truncate_side` controls both estimated pre-truncation and reactive `on_token_overflow="truncate"`
  retries.
- Added model2vec embedding support via `Model2VecEmbeddingAdapter` and `llmEmbed`
  source `model2vec`, using in-process static embeddings with offline-ready HF cache
  precaching. Install with `pip install talkpipe[model2vec]` or `talkpipe[all]`. Added
  `talkpipe_precache_model2vec` CLI for build-time model download. Revision pinning
  (`revision=` / `--revision` / `MODEL2VEC_REVISION`) and cache overrides
  (`cache_folder=` / `--cache-dir` / `MODEL2VEC_CACHE_DIR`) are resolved through
  `huggingface_hub.snapshot_download`, since `model2vec.StaticModel.from_pretrained`
  itself does not accept those kwargs.
- Added an "Image Examples" category to `chatterlang_workbench` containing a "Describe the
  TalkPipe Logo" example that pulls a logo image (`/static/talkpipe_logo.png`) from the
  workbench's own HTTP server and feeds it to `llmVisionPrompt`. The workbench now publishes
  its logo URL as the `workbench_logo_url` configuration value (derived from `--host` and
  `--port`) so example scripts can reference it via `$workbench_logo_url`.
- Added a "Day-to-day usage" section to [model and source configuration](docs/guides/model-and-source-configuration.md)
  showing the recommended pattern: set provider credentials in the environment, set `default_*`
  keys once for the main model and embedding source, and override `model`/`source` per segment only
  when a specific call needs something different. Also documented that `llmVisionPrompt` shares the
  chat `default_model_name` / `default_model_source` keys (no separate vision default) and added it
  to the supported-sources table, segment-parameters reference, and troubleshooting guide.

## 0.12.1
- Added vision model support via `loadImage`, `downloadImageURL`, and `llmVisionPrompt`
  segments, `talkpipe.data.image` for loading images from paths, URLs, or bytes, and
  multimodal adapter hooks for Ollama, OpenAI, and Anthropic. `llmVisionPrompt` defaults
  to single-turn mode with prompt "Explains the contents of this image."
- CI security scan uses `safety scan` with `SAFETY_API_KEY` (GitHub Actions secret) instead of deprecated `safety check`.
- Added OpenAI embedding support via `OpenAIEmbeddingAdapter` and `llmEmbed` source `openai`.

## 0.12.0
- Fixed Bandit security scan false positive on the LLM memory default
  `context_token_trigger`.
- Fixed `makevectordatabase` document indexing so stored LanceDB `content` contains the
  shingled text that was embedded, rather than only the final split chunk.
- Added LLM memory controls to prompt adapters, `llmPrompt`, and guided-generation
  segments: `memory_mode`, `unsummarized_message_count`, `context_token_trigger`,
  and `memory_size`. `memory_mode` supports `full`, `recent_only`, `summary_llm`,
  `summary_deterministic`, and `summary_truncate`; `context_token_trigger` uses an
  approximate absolute token budget (`>=1`) and ignores values `<1`.
- Propagated `memory_mode`, `unsummarized_message_count`, `context_token_trigger`,
  `memory_size`, and `debug_messages` through RAG pipeline segments and `serverag`
  CLI flags so `RAGToText` completions can use the same memory controls.
- Added `debug_messages` on `llmPrompt` and guided-generation prompt adapters to log
  outbound payload content, including summary updates, at DEBUG level.
- Added ChatterLang docs and a quickstart cross-link for LLM memory controls,
  clarifying when compaction triggers, how compaction works, how unsummarized
  messages are counted, and how summary target size is configured.
- Added deterministic fallback summarization with
  `talkpipe.data.text.englishnormalize.summarize(iterable[str])`, a reusable
  model-free text summarizer with deterministic scoring, ranking, and budget-aware
  trimming.
- Updated summary LLM support to use a shared memory-mixin implementation. Adapters
  implement `complete_text_without_context(...)` only when they support `summary_llm`.
- Preserved compatibility for older registered prompt adapters that do not accept
  memory constructor options when default memory settings are used, with a warning
  that memory summarization is unsupported. Explicit memory requests now raise a
  clear error for those adapters.
- Refactored prompt-adapter tests into a shared contract suite with per-provider
  files. Added `tests/prompt_adapter_contract_suite.py` and split adapter checks
  into `test_prompt_adapters_ollama.py`, `test_prompt_adapters_openai.py`, and
  `test_prompt_adapters_anthropic.py` with offline mocked transport and live
  provider-gated contract checks.
- Expanded prompt-adapter contract coverage for execute-path memory hooks
  (`_compact_context_if_needed`, `_record_assistant_response`) and
  `complete_text_without_context(...)` in both offline and live test paths.
- Added focused unit tests for prompt adapter internals. `test_prompt_adapters_base.py`
  covers `prompt_adapter_base.py`, and `test_prompt_adapters_memory.py` covers
  `prompt_adapter_memory.py` using dummy `AbstractLLMPromptAdapter` implementations.
- Updated `tests/talkpipe/llm/test_chat.py` to reduce redundant adapter-basic checks
  and keep integration coverage centered on `LLMPrompt`, guided-generation segments,
  and ChatterLang pipeline behavior.
- Rewrote [extending TalkPipe](docs/architecture/extending-talkpipe.md) to open with
  a minimal `@segment` + `@register_segment` example, clarify registry, entry points,
  and plugins, and fix examples for `compile` imports, ChatterLang `INPUT FROM`, and
  pipe `|` usage.
- Documented [container images](docs/guides/container-images.md): GitHub Container
  Registry package URL, multi-platform release builds (linux/amd64, linux/arm64),
  tags (`latest`, version, `experimental`), pull and auth notes, and links from the
  README and docs hub.
- Expanded container image docs with example `docker` and `podman run` commands for
  common CLIs, `--host` / `-o 0.0.0.0` for HTTP services, and `localhost` vs
  `127.0.0.1` guidance when port-forwarding.

## 0.11.7
- Added extractors and default registry support for html/htm (`readhtml`), json (`readjson`),
  tsv (`readtsv`), and rst file types. `ReadFile` / `fileToText` now handles these automatically.
- Fixed `extract_html` so it yields an `ExtractionResult` with readable `content`, preserved `raw_html`, and the same metadata as `extract_text`; added unit test.
- Updated `.github/copilot-instructions.md`: fixed broken references (CLAUDE.md, compiler.py, pyproject.toml), aligned with AGENTS.md (pytest coverage, entry points script, doc examples), simplified component registration example, added Cursor cross-reference.
- Added skills for changelog updates, test-driven development, and doc example formatting.
- Streamlined doc examples testing: added `talkpipe.app.doc_examples` module, `pytest tests/test_doc_examples.py` for standard test output, and `run-doc-examples` CLI. Doc examples marked with `requires_ollama`; skip with `-m "not requires_ollama"` when Ollama unavailable.
- Doc examples tests now use `pytest_generate_tests` so new examples are picked up immediately after documentation edits (no stale collection).
- Doc examples tests clean up artifacts (e.g. `my_knowledge_base` from RAG examples) after each test.
- Doc examples test IDs use shell/IDE-safe format (e.g. `README_md-278`) to avoid parser errors when running from Cursor/VSCode.
- Doc examples cleanup validates paths before deletion to prevent path traversal (only deletes strict children of project root).
- Added skill for checking documentation examples.
- Added skill for updating pyproject.toml when a new source or segment is added to the repository.
- Updated AGENTS.md, consolidating different coding assistant configuration files.
- Documentation: fixed internal link and config overview ordering; developer handbook grammar, `$var_name`
  explanation, and `default_embedding_model_source` key; pip install examples; RAG/config notes on
  `DEFAULT_*` vs `default_*` keys for `serverag` vs segments; minor README and workbench markdown fixes.
- README: stronger opening (audience, fit, differentiation), badges and Python version note, shorter
  architecture section, documentation map table, tightened Quick Start and config pointer, RAG “at a
  glance” under Quick Start, per-example problem/result blurbs, and status note on what is stable;
  contributor glossary/conventions moved to [docs/contributing/developer-handbook.md](docs/contributing/developer-handbook.md)
  with links from the README and [docs/README.md](docs/README.md).

## 0.11.6
- Fixed chatterlang_serve stream UI duplicate output: response items are no longer added to the
  SSE output queue when returned in the /process response, eliminating duplicate display in the
  browser when both the HTTP response and SSE deliver the same content.
- Fixed a bug that caused all RagToText output to be a complex object.  If set_as is false, you
  (again) only get the text of the response.
- Added an option to embeddings to skip on error.  This can happen when a text chunk is turned
  into too many tokens.

## 0.11.5
- CI/CD: build multi-architecture Docker images (linux/amd64, linux/arm64) on release only; push/PR
  builds use single-platform (linux/amd64) for faster CI.
- chatterlang_serve stream UI: response and error messages are now rendered as markdown (using
  marked and DOMPurify); user messages remain plain text. Copy button still copies raw text.
  CSP updated to allow script-src from cdn.jsdelivr.net so markdown libraries load.
- Added **makevectordatabase** command to create a LanceDB vector database from documents.
  Usage: `makevectordatabase "docs/*.md" --path ./mydb` (default doc_id_field=None for unique chunk IDs).
- Added **serverag** command to run a RAG pipeline as a web server or interactive CLI.
  Usage: `serverag --path ./mydb` (web UI) or `serverag --path ./mydb --interactive` (CLI).
- Added [makevectordatabase and serverag](docs/guides/makevectordatabase-and-serverag.md) documentation guide.
  Web UI: single-line prompt field that clears after submit; Enter key submits.
  Guide now includes Docker and Podman examples: separate Dockerfiles for serverag and
  makevectordatabase, and end-to-end container workflow.
- RAG source citation: ProcessDocumentsSegment preserves title and source (path) as separate
  metadata fields; construct_background prioritizes them in prompts; default system prompt and
  prompt_directive instruct the LLM to cite sources; RAGToText appends source file paths to
  answers by default (append_sources_to_output=True).
- RAG AppendRAGSources: now modifies the item in place (assigns answer to set_as field) instead of
  yielding a string; preserves dict structure so output format is consistent regardless of
  append_sources_to_output.
- Improved tutorial documentation: condensed main tutorials README with learning path diagram,
  linked to quickstart for installation; added navigation links, expected outputs, and
  troubleshooting sections to all three tutorials; added chatterlang language tags and
  snippet intent labels; fixed file_structure.md header and documented step3_extras naming.
- Clarified tutorial docs: "Get Started in 5 Minutes" now lists all three steps (search UI
  requires Step 3); Key Concepts and Beyond the Web Interface no longer imply Elasticsearch
  or Pinecone are built-in—they are custom segments or plugins you can add.
- Rewrote quickstart.md: added non-LLM examples (echo, cast, formatItem) so users can run
  pipelines without Ollama/OpenAI; documented all pip install extras (ollama, openai,
  anthropic, pypdf, all); reordered content with no-LLM examples first.

## 0.11.4
- Documentation example fixes: added missing imports and stubs to extending-talkpipe.md,
  metadata-stream.md, pipe-api.md; introduced `# skip-extract` for blocks that cannot run
  standalone (setup.py, relative imports, illustrative fragments); updated
  documentation-formatting.md with skip-extract guidance.
- Improved Tutorial 1 (Document Indexing), Tutorial 2 (Search by Example and RAG), and Tutorial 3
  (Report Generation) documentation: clearer structure, prerequisites and quick-start section,
  value-focused intro, and step-by-step guidance for running the tutorials.
- Fixed documentation examples: corrected lazy-loading.md ChatterLang syntax (range as source
  needs INPUT FROM, uses lower/upper not start/stop; scale uses multiplier not factor);
  corrected protocol.md assign_property example (nested paths require direct assignment).
  Replaced optional-dependency examples (tensorflow, pandas) in lazy-loading.md with stdlib
  equivalents (csv, sqlite3) so all snippets run out of the box.
- Fixed ReadFile segment naming discrepency.
- Internal simplifications: removed unreachable code, extracted shared hash validation logic,
  consolidated boolean filter segments (isIn/isNotIn/isTrue/isFalse) with common helper.
- Additional simplifications: consolidated imports and simplified firstN (itertools.islice),
  removed verbose per-item debug logging in FilterExpression, factored comparison segments
  (eq/neq/gt/gte/lt/lte) via factory, fixed hash_data to parse string field_list, removed
  redundant empty __init__ from DescribeData/ToList/ToDataFrame.
- chatterlang_generate_entry_points now discovers factory-created segments (e.g. gt, eq, lt).
  Fixed pyproject.toml entry points for comparison segments to reference correct object names
  (GT, EQ, etc.) instead of lowercase.

## 0.11.3
- Fixed chatterlang_serve stream interface so search results display reliably. The UI now
  shows results from the `/process` response directly instead of relying solely on
  Server-Sent Events, avoiding a race where SSE sometimes did not deliver all items before
  the next interaction. SSE events received during a request are buffered and discarded
  when the response arrives, preventing duplicate display of results.
- Added optional PDF extraction via `pypdf`. Install with `pip install talkpipe[pypdf]` or 
  `talkpipe[all]` to enable reading PDF files with readFile and the new readpdf segment. 
  Without the optional dependency, if no other pdf hander is registered, PDF extraction 
  fails with a clear ImportError directing users to install the pypdf extra.

## 0.11.2
- Fix for prompt segment error that would display an error message if history_file is none.

## 0.11.1
- Updated system_prompt behavior in the llmPrompt segment and associated classes so that
  if it is None, that message is simply not sent to the underlying LLM at all.
- Added default support for csv and jsonl files in readFile.
- Added a backward compatible metadata capability.  By default metadata information
  passes through the stream without being passed to segments.  But if a segment wants
  to process metadata, it can so declare when being defined and metadata will be passed
  to it during processing.  This capability will support things like issuing period flush
  commands during processing.
- Added `AdaptiveBuffer` in `talkpipe.util.collections` for rate-aware buffering that
  returns buffered batches when it decides to flush, adjusting between single-item and
  batch handling.
- Updated `addToLanceDB` to use `AdaptiveBuffer` for adaptive batching instead of a
  fixed-size cache.  If documents are coming slowly, they will get added one by one,
  scaling up to batch_size as the rate increases.
- Updated lance and whoose segments to be responsive to Flush metadata.
- Added new arrow-based forking syntax in ChatterLang for connecting pipelines to forks.
  Pipelines can now use `-> fork_name` to feed into a fork and `fork_name ->` to read from
  a fork, providing a more intuitive way to express producer-consumer relationships in
  complex workflows. The implementation uses `networkx` for graph structure management,
  replacing manual adjacency list tracking with a cleaner `DiGraph` representation.
- Improved documentation consistency and accuracy:
  - Added metadata stream documentation to architecture index for better discoverability
  - Removed references to non-existent `unwrap_metadata()` function from metadata-stream.md
  - Enhanced RuntimeComponent documentation to include `add_constants()` method

## 0.11.0

### New Features
- Added fileDelete segment for deleting files in a pipline after they have been processed.
- Added fileExistsFilter segment for filtering out paths that can't be resolved.
- Added debounce segment.  This is a filter that looks for a key and emits one item with
  that key after it stops seeing the key for a specified time.  Originally written for 
  emitting file events after a file is done changing.
- Added a diagPrint segment that prints information about items passing through the pipline
  This can be placed between segments and sources to help debug more complex pipelines.
- Added diagPrint segments among each step in the pipelines package with output set to
  None by default.

### Improvements
- Significant, API breaking refactor to `extraction.py` and how file extraction is done.
  Added `ExtractorRegistry` class for managing file text extractors.
  The registry maps file extensions to extractor callables and supports a default extractor
  for unregistered extensions. Extractors are now generators that yield strings, allowing
  multi-record file formats (CSV, JSONL) to emit multiple items per file. `ReadFile` is now
  a multi-emit segment using `global_extractor_registry` by default. Unsupported files are
  skipped (yield nothing) by default; pass `skip_unsupported=False` to raise exceptions.
  Added standalone extractor functions (`extract_text`, `extract_docx`, `skip_file`),
  `get_default_registry()` factory, and `global_extractor_registry` instance.
- Added `role_map` parameter to LLM prompt adapters (Ollama, OpenAI, Anthropic) for setting up
  initial conversation context with pre-defined role messages.
- Added `ExtractionResult` Pydantic model with `content`, `source`, `id`, and `title` fields.
  `ExtractorFunc` now yields `ExtractionResult` objects instead of raw strings, giving
  extractors full control over metadata. `ReadFile`, `readtxt`, and `readdocx` yield
  `ExtractionResult` objects. For multi-emit extractions, extractors should include an
  index suffix in the `id` field (e.g., `source:1`, `source:2`) to ensure uniqueness,
  and should set descriptive `title` values (e.g., `filename:line1`). The model uses
  `extra="allow"` to permit additional fields to be added by downstream segments.
- Allow for silently failing (with a log message) when an embedding fails. Fixed a bug where
  `embedder.execute()` was called twice, once inside a try-except block and once outside,
  causing errors to be raised even when `fail_on_error=False`.  
- Improved documentation and added github copilot instructions
- Removed `memory://` support from LanceDB integrations. Use `tmp://<name>` for process-scoped 
  temporary databases or filesystem paths for persistence. Updated `parse_db_path` to reject 
  `memory://`, refreshed docstrings, and migrated tests to `tmp://` URIs.

## 0.10.2

### Improvements
- Added `system_prompt` parameter to RAG pipeline segments (**ragToText**, **ragToBinaryAnswer**, **ragToScore**).
  Users can now customize the system prompt sent to the completion LLM. Each segment type has an
  appropriate default: **ragToText** uses a prompt that emphasizes grounding responses in provided context,
  while **ragToBinaryAnswer** and **ragToScore** use prompts tailored to their respective output formats.
- Added `table_name` parameter to **ragToText**, **ragToBinaryAnswer**, and **ragToScore** segments.
  Users can now specify which LanceDB table to search, enabling multiple knowledge bases within the same database.
  Defaults to "docs" for backward compatibility.
- Added optional paragraph number tracking to **shingleText** segment via `emit_detail` parameter.
  When enabled, returns dictionaries with `text`, `first_paragraph`, and `last_paragraph` keys instead of just text strings.
  This enables tracking of which source paragraphs contributed to each shingle. Defaults to False for backward compatibility.
- Extended **flatten** to be a multi-emit field segment so it can flatten fields in an object and return the whole object
  with individual components.
- Made **readJsonl** a field segment so it can get the filename from a field and assign each read line back into another field.
- Added `embedding_prompt` parameter to basic RAG pipelines for custom embedding prompts.
- Added `history` parameter to **prompt** source to support saving/loading command history from a file. Set to None by default for backward compatibility.
- Fixed bug in **shingleText** where incomplete shingles would not be emitted when `overlap > 0` if no complete
  shingle was ever produced for a given key. Now ensures that documents with only incomplete data still produce output,
  and that all chunks are properly covered when using count mode with overlap.
- Fixed incorrect name in default embedding model configuration key. Moved constants to the constants module.
- Reviewed, condensed, and improved documentation.

## 0.10.1
### New Features
- Added get_process_temp_dir() utility to allow creation of temporary directories that are removed
  when the process exists using `atexit`, but are consistent withing. aprocess. 
- Added array parameter support in ChatterLang syntax. Segments and sources can now accept array
  parameters using bracket notation, e.g., `my_segment[arr=[1, "str", MY_CONST]]`. Arrays support
  mixed types (strings, numbers, booleans, identifiers), nested arrays, and constant resolution
  within array elements.

### Improvements
- Fixed discrepencies in documentation
- Added upsert support to **addToLanceDB** segment. By default, documents with the same ID are now
  updated instead of raising an error, matching the behavior of **indexWhoosh**. Set `upsert=False`
  to restore the previous behavior of raising an error on duplicate IDs. Also added `upsert_vector()`
  method to `LanceDBDocumentStore` class.
- Added `assign_property()` utility function to `data_manipulation.py` that provides a unified interface
  for assigning values to both dictionary-like objects (using bracket notation) and regular objects
  including pydantic models (using setattr). This mirrors the existing `extract_property()` function
  for reading values.
- Updated **setAs** segment and all segments with `set_as` parameter to support pydantic models and
  other objects in addition to dictionaries. This includes segments across the codebase: basic.py
  (assign, concat, longestStr, isIn, isNotIn, isTrue, isFalse, Hash), core.py (AbstractFieldSegment),
  search modules (whoosh.py, lancedb.py), llm modules (chat.py, embedding.py), data modules
  (mongo.py, text/chunking_units.py), and pipelines (basic_rag.py, vector_databases.py).
- Added support for `tmp://name` URI scheme in LanceDB path parameters. This enables process-scoped
  temporary databases that are automatically cleaned up on exit. Temporary databases with the same name
  share state within a process, making them ideal for testing or ephemeral workflows. Implemented via
  `get_process_temp_dir()`.
- Added initial claude code commands for reviewing documentation.

## 0.10.0
### New Features
- Added **splitText** segment to split strings either by length or by delimiter. Now available as an entry point.
- Added **shingleText** segment for creating overlapping n-grams (shingles) from text with support for key-based grouping and configurable overlap. Now available as an entry point.
- Added **extractProperty** segment that extracts properties using the same methodology as a the
  property designator in a field list.
- Added **makeVectorDatabase** segment to create vector databases in LanceDB by embedding documents
  and storing them with their metadata. Supports custom embedding models, table names, document IDs,
  and overwrite options.
- Added **searchVectorDatabase** segment to search vector databases in LanceDB. Accepts either string
  queries or dictionary inputs with a query field. Search results can be yielded directly or attached
  to the input item. Supports custom embedding models, result limits, and read consistency intervals.
- Added **ragToText** end-to-end RAG pipeline convenience segment that combines vector database search,
  prompt construction, and LLM completion into a single pipeline. Automatically retrieves relevant
  documents from a vector database, constructs a RAG prompt with background context, and generates
  completions using the specified LLM. Supports configurable prompt directives, result limits, and
  field assignments.
- Added **ragToBinaryAnswer** RAG pipeline segment that outputs structured binary (yes/no) answers
  with explanations from an LLM. Similar to ragToText but uses guided generation to ensure responses
  follow a boolean answer format with justification.
- Added **ragToScore** RAG pipeline segment that outputs structured integer scores with explanations
  from an LLM. Useful for relevance scoring, quality assessment, and other evaluation tasks where
  numeric ratings are needed along with reasoning.
- Added comprehensive unit tests for RAGToBinaryAnswer and RAGToScore segments, covering basic
  functionality, field operations, multiple queries, and edge cases.

### Breaking Changes
- Removed deprecated **simplevectordb** module. Users should migrate to **LanceDBDocumentStore** from
  `talkpipe.search.lancedb`, which provides equivalent functionality with improved performance.
- Removed deprecated **reduceUMAP** segment and `umap-learn` dependency. Users should migrate to
  **reduceTSNE** or other dimensionality reduction methods.
- Removed `numba` dependency as it was only required by the removed `umap-learn` package.

### Improvements
- Updated README.md Example 5 (RAG Pipeline with Vector Database) to use standalone data instead
  of relying on external txt files. The example now defines documents as inline strings and uses
  **toDict** to convert them to dictionaries, making it fully self-contained and easier to run.
- Added an option n to sleep so that it can be configured to sleep every n items rather than
  every item.
- Extended AbstractFieldSegment and the field_segment decorator to support segments that return
  more than one item per input item.  If set_as is specified, the outer object is shallow copied
  for each output and the output is set appropriately.
- Added a new registry system with configurable lazy loading via `LAZY_IMPORT` setting. When enabled,
  provides an 18-fold performance improvement (from 2.9s to 0.16s in testing) by deferring module
  imports until needed. The default behavior remains unchanged for compatibility. Added comprehensive
  documentation for the lazy loading feature in `docs/api-reference/lazy-loading.md`,
  covering configuration, performance characteristics, usage examples, and best practices for module
  organization and plugin development.
- Fixed security issue in `src/talkpipe/chatterlang/registry.py` where exceptions were being silently
  ignored (Bandit B110). Replaced bare `except Exception: pass` blocks with proper logging statements
  to aid in debugging and follow security best practices.
- Added `requires_package_installed` pytest fixture to gracefully skip entry point tests when the
  package is not installed (e.g., before running `pip install -e .`). Tests now provide clear skip
  messages instead of failing with confusing errors. This makes the test suite more developer-friendly
  for new contributors and CI environments.
- Updated README.md section 2 (ChatterLang External DSL) to demonstrate how to register custom
  components using `@registry.register_segment()`. The example shows how to take the `uppercase`
  segment from section 1 (Pipe API) and make it available in ChatterLang scripts, with working
  code that demonstrates compilation and execution.
- Added documentation links to all built-in application commands in README.md "Key Applications"
  and "Built-in Applications" sections, making it easier for users to find detailed documentation
  for each command-line tool.
- Enhanced `extract_property` to support `_` as a passthrough/no-op in dotted property paths. The `_`
  character now acts as an identity operation when used within a path. For example, `"X._"` is
  equivalent to `"X"`, `"X._.1"` is equivalent to `"X.1"`, and `"_.1"` is equivalent to `"1"`. This
  makes it easier to construct dynamic property paths where some components may need to reference the
  current object without changing the navigation level.

## 0.9.4
### Improvements
- Changes several logging statements to make the consistent with the rest of the code
- Refactored **lambda** to use AbstractFieldSegment for consistency
- Removed fail_on_error parameter in **lambda** and **lambdaFilter**.  This is an API breaking change.
  The segments will now always fail on an error and there is no option to silently fail.
- Changed chatterlang_serve so that it raises and exception an exits if given a script that can't be
  compiled.  The previous behavior was that it would issue a log message and fall back to the default
  script.
- Added unit test for parse_unknown_args and expanded it to support boolean flag parameters
- Marked UMAP as deprecated.  It will be removed in 1.0.  It requires additional dependencies that no
  other core modules need.
- Updated the ollama embedding and chat connector so that it uses the OLLAMA_SERVER_URL configuration
  variable as the host where ollama is installed.  So OLLAMA_SERVER_URL can be set in the TOML configuration
  file or TALKPIPE_OLLAMA_SERVER_URL can be set as an environment variable.
- Implemented better compile errors for when sources or segments are not found.  It had been a key error.
  It will now be a compile error.
- Added batch files for the tutorials so it is easier to run them on Windows
- Enhanced **prompt** source to catch downstream pipeline errors and continue prompting instead of
  crashing. When a user enters invalid input that causes an exception in downstream segments, the error
  is displayed with a full traceback, and the prompt continues accepting input. This makes interactive
  pipelines more robust and user-friendly. The error-resilient behavior is enabled by default but can
  be disabled by setting `error_resilient=False`.
- Updated **chatterlang_serve** to support API key configuration via the configuration system. When
  `--api-key` is not specified on the command line, it will check for `API_KEY` in the configuration,
  which automatically checks the `TALKPIPE_API_KEY` environment variable. This makes it easier to
  deploy chatterlang_serve in Docker and CI/CD environments without exposing API keys in command history.
- Added support for single-quoted strings in ChatterLang scripts. Single quotes work identically to
  double quotes, including support for escaping quotes by doubling them (`''` → `'`). This provides
  more flexibility when writing scripts, especially when the string content contains double quotes.
- Enhanced **echo** source with an `n` parameter to repeat the output data multiple times. For example,
  `echo[data='a,b', n=3]` will emit: a, b, a, b, a, b. This is useful for testing pipelines and
  generating repeated test data.
- Improved **chatterlang_serve** startup output to clearly distinguish between the user interface URL
  and the API endpoint URL. The server now displays a formatted message showing both URLs with clear
  labels when it starts.
- Updated tutorial 1, step 1 to show more feedback to the user so it doesn't just seem to be hanging

## 0.9.3 
### Improvements
- Updated tutorials to use lancedb.  
- Moved tutorial scripts out of shell scripts into their own files
- Fixed issue with Docker container not including all optional installation components
- Fixed string encoding issue with web page downloads
- Updated documentation for plugins to fix error
- Removed invalid script in pyproject.toml

## 0.9.2
### Improvements
- Added ability for sources and segments to have multiple names in chatterlang.
- Removed signature segments.
- Added Anthropic as a chat provider.
- Updated the install options so that not all the providers have to be installed. Include the provider
you want as a parameter (e.g. pip install talkpipe[anthropic]). Current options are anthropic, openai,
and ollama. Use "all" to install all three.

## 0.9.1
Forgot to import the lancedb module in talkpipe/__init__.py, so it wasn't registering the segments.

## 0.9.0
### New and Updated Segments and Sources
- Added **set**, which simply assigns some constant to a key.
- Added **isTrue** and **isFalse** segments that can function as both a filter or an evaluation of a field.
- Added **llmBinaryAnswer** segment for coercing true/false answers from an LLM.
- Added **searchLanceDB** and **addToLanceDB** for creating and searching LanceDB vector databases. This 
  involved creating a **LanceDBDocumentStore** class that operates in ways compatible with simplevectordb and
  whoosh.
- Renamed **extractor** to **readFile**.

### Improvements
- Configured CI/CD system for GitHub to run tests, security checks, and container builds.
- Fixed identified security vulnerabilities.
- Renamed append_as to set_as and appendAs to setAs throughout the codebase. "Set" is more accurate than "append" for the associated behavior.
- Changed asFunction to as_function.
- Added a check and throw an exception in simplevectordb if the user has clustered and then tries to use cosine for search.
- Added a plugin system so it is easier for external whl files to add commands to chatterlang.
- Refactored the documentation system:
  - Pulls from the registry in real time. This ensures that plugin commands are 
    included in the documentation system. It also reduces potential problems from bad parsing of source code.
  - Pulls "Annotated" typing from parameter names to create the Parameters section of the documentation.
    Makes for cleaner, more consistently up-to-date documentation. The use of Annotated is optional.
- Updated **isIn** and **isNotIn** to function like **isTrue** so that they need not always be filters.
- Created an AbstractFieldSegment class and changed the field_segment decorator to use it. This makes it easier
  to create segments with consistent "field_segment" behavior but require additional initialization.
- Renamed ExtractFile to ReadFile and refactored it to be descended from AbstractFieldSegment.
- Renamed **extract** to **readFile** in chatterlang for consistency.
- Deprecated simplevectordb classes and segments. These will be removed in 1.0.0. The lancedb vector database
  provides equivalent functionality and doesn't require all the data to be in memory at once.
- Added an **AbstractFieldSegment** class and refactored **field_segment** to use it. This is so classes can be
  implemented with field_segment functionality that also need some one-time initialization.

## 0.8.1
### Improvements
- change --env to --script in Dockerfile.  This was a change in 0.8.0.
- updated Dockerfile so that the app will not run as root.

## 0.8.0
### New Segments and Sources
- **listFiles** – Takes a path (optionally with wildcards) and emits a stream of file paths (and optionally directory paths).

### Improvements

Note that this release introduces significant API-breaking changes compared with 0.7.x and earlier releases. The software is largely feature-complete for 1.0.0; these releases focus on making the API self-consistent.

- chatterlang_serve
  - Added a `--display-property` parameter to display a specified property as the user message in the stream interface, rather than printing a string version of the whole input JSON (still the default).
  - Fixed a bug causing `/stream` to not respect position directives.
  - The default form now issues a single text item with the property `prompt`.
  - Added a "persist" option to the UI configuration form to specify fields that will not be cleared after each query.
  - Added multi-session support so multiple people can use it at the same time.
  - Added the ability to specify configuration values on the command line that are available to the script (also noted below).
- Added the ability to pass parameters to `chatterlang_script`, `chatterlang_workbench`, and `chatterlang_serve` using the `--` syntax. For example, `--PATH /my/path` will add the value to the configuration at `/my/path`. Example: `python -m talkpipe.app.chatterlang_script --script "INPUT FROM echo[data=$MYPATH] | listFiles | print" --MYPATH "~"`
- Updated the tutorial scripts and the script names in Tutorial 3; moved the examples to the docs directory.
- Updated the unit documentation analyzer to ignore `item` and `items` parameters. These terms are reserved for the data passed into a segment and should not be used as parameters otherwise.
- Updated `chatterlang_workbench` to return a 413 error when a script is longer than 10,000 characters (hard-coded limit).
- Added more comprehensive documentation.
- Removed the `chatcli` application; its functionality is easy to reproduce with `chatterlang_script`.
- Added a `load_script` function in `talkpipe.util.config`, which provides a common way to specify scripts (directly, in a file, in a configuration entry, or via an environment variable) for a consistent experience across applications.
- Across all apps, changed the `--load_module` parameter to `--load-module` for consistency.
- Standardized parameters that refer to model names to `model` rather than `name` or `model_name`.
- Renamed applications for consistency.
- Added the command `chatterlang_reference_browser`, which provides an interactive way to browse the ChatterLang sources and segments.
- Deleted the Jupyter widgets because they were not useful.
- Removed `accelerate` and `pypdf` as dependencies. `accelerate` was left over from an earlier version and is no longer necessary; it added unnecessary bulk.
- When not specified, use default temperature values, and pass the temperature parameter only when explicitly provided; not all models accept a temperature.
- Changed `readtxt` and `readdocx` to `field_segments`.
- Improved unit-test coverage.

## 0.7.1
### New Segments and Sources
 - Added **formatItem** to produce a human-readable text representation of various properties of an item, and added relevant methods to data_manipulation.
 - Added **copy** and **deepcopy** segments for making copies of data in a pipeline. This is important in situations where you 
   don't want the original input data to be modified during processing.

### Improvements
 - Added an "examples" directory with three tutorials, each of which builds on the previous one and contains multiple steps.
 - Updates to **chatterlang_serve**:
  - Changed the default port.
  - Fixed a bug causing it to be unable to load a script from a file.
 - Added metric and method options to vector_search in the SimpleVectorDB class and propagated those through to searchVector.
 - Updated **progressTicks** so it writes to stderr rather than stdout.
 - Updated **searchWhoosh** so the user can specify fields to use as the query and whether to attach results or pass them all along.

## 0.7.0
### New Segments and Sources
 - **progressTicks** – Prints out a tick for every n items seen and a new line for every m ticks.  
  Especially useful for debugging and marking progress in logs.
 - **indexWhoosh** and **searchWhoosh** – Added segments for creating and searching Whoosh
  indices. This provides built-in full-text support in TalkPipe.
 - **addVector** and **searchVector** – Added segments for creating and searching the simple
  built-in vector store.

### Improvements
 - Rewrote firstN to use decorator syntax (making it shorter) and to not throw an exception
  when there are fewer than N items.
 - Created a set of protocols for search engines, both full-text and vector DB-based.  
  These protocols can be used to write wrappers around different search engines and 
  vector databases, providing a common API that can then be used in different segments
  and sources.
 - Integrated the Whoosh pure-Python, stand-alone search engine. This is intended for testing,
  debugging, and smaller stand-alone scenarios. It allows a programmer to work on pipelines that 
  use full-text search engines without setting up a full search engine server. It can support
  tens of thousands of smaller documents. A Python class wrapping Whoosh in a TalkPipe-like
  design pattern is included, as well as segments for indexing and searching.
 - Added SimpleVectorDB, a pure Python, simple vector database. It allows a programmer to build
  and debug pipelines requiring simple vector databases. It supports smaller-scale databases
  that can later be replaced with a separate server.
 - Added a default option to extract_property and propagated the option to several segments.
 - Wrote a conceptual diagram for the library and wrote short descriptions to orient people to 
  how the library can be used.

## 0.6.0
### New Segments and Sources
 - **writeString** – writes items to a file, casting each into a string. Optionally, specify the field to write.
 - **longestStr** – chooses the longest string from among the fields specified. This could be done with a lambda expression,
  but it is needed often enough, and is awkward enough as a lambda expression, that a separate command was written.
 - **sleep** – yields each item and then sleeps for the specified number of seconds.

### Improvements
 - Fixed a bug preventing the OpenAI adapter from working. Removed the OpenAI mockup test and replaced it with a unit test that
  communicates with OpenAI when the unit test environment is properly configured.
 - Updated chatterlang_serve to include a user-facing web app. Allows the user to specify a YAML file to define the format expected by 
  the endpoint. The user can then go to /stream with their browser and get a form where they can enter the data that will be
  converted into JSON and sent to the endpoint. This is in addition to the ability to post to the endpoint directly as before.   
 - Updated writePickle so that it always passes along every item. Also, 
  if writing all items, they are not written to a list, but written
  one by one into the file.
 - Replaced the mocked OpenAI unit test with an actual call to OpenAI, contingent
  upon it being accessible. Fixed the OpenAI prompt adapter.
 - Added an optional field specifier to writePickle.
 - Added the ability for chatterlang_serve and chatterlang_workbench to load custom modules.
 - Removed **call_func**. This is superseded by the more flexible lambda.

## 0.5.0
### New Segments and Sources
 - lambda expression integration
   - **lambda** - lets one write lambda expressions with limited, but common data manipulation segments.  This will
  eliminate the need for most small, simple segments, even gt, lt, etc.
   - **lambdaFilter** - filters based on a lambda expression.  Uses the same syntax as lambda.
  - **readEmail** - source for reading email from an IMAP server, along with helper functions
  - **sign** and **verify** for signing and verifying data.  Also added utility functions for creating keys and associated 
   functions.
 - **jsonReceiver** - both a source and an app for opening an endpoint that can receive json and pass it through a 
 chatterlang script

### Improvements
 - Broad support for configuration and environment variables.  When a parameter to a segment or source starts with a dollar sign (e.g. $myval),
 the system will look first in the current configuration for the key "myval" and then in the OS' environment variables for TALKPIPE_myval.
 - Added a safe lambda expression compiler to data_manipulation.  Enables only basic data manipulation functionality
 - Use can specify custom user-agent strings via a configuration file or environment variable for web page
 downloader.
 - Renamed threading.py to thread_ops.py to avoid name collision
 - Renamed scriptendpoint.py to chatterlang_workbench.py for clarity
 - Documentation improvements
 - Moved code closing mongo connections to the end of the internal loop and out of the del code.  It was causing 
error when being disposed as python was exiting.
 - Changed n_iter to max_iter to resolve warning with tsne.
 - Adjust n_neighbors in umap when larger than the number of points to resolve warning
 - Added chatterlang_scipt to the package installer so the user can run talkpipe.app.chatterlang_script from the commandline

## 0.4.2 
### New Segments
 - snippet - lets the script writer either load chatterlang code from a file or provide it as a parameter. 
 - Abstracted the comparison filter used for gt and lt
 - Added filters for gte (greater than or equal), lte (less than or equal), eq (equal) and neq (not equal)
### Improvements
 - Reconfigured the Docker containers so that there is a base container with the pre-requisites and one for talkpipe.
 This reduces the time needed to build a talkpipe container if the base already exists.
 - Retooled unit tests to eliminate the "online" fixture, replacing it with something that checks if ollama and mongo are
 available locally and skipping tests that require them if they are not available.
### Bug Fixes
 - Fixed error in rss.py causing a crash if the URL was specified in the configuration file or environment variable
 - Handled code where robots.txt response is returned compressed.  It now decompresses it rather than erroring out.

## 0.4.1
- Updated syntax so that pipelines in forks can contain more than one segment.  This was an oversight in the original design.
- Added the mongoInsert and mongoSearch segments
- Generalized LLM source so that new ones can be registered and used without modifying TalkPipe
- Updated the Embedding API to match the chat api (with sources, etc)
- Added ability to create and reduce matrices using UMAP and t-SNE
- Added template segment for populating a string template
- Update chatterlang so that a double-double quote ("") gets resolved to one double quote
- Fixed bug in extract_property that would cause it to fail seeing some properties
- Improved unit testing and coverage
- Updated the guided generation classes to make it easier to do guided generations problems in talkpipe
- Split the talkpipe.util module into a talkpipe.util subpackage with different modules for different types of utilities.
- Updated the logo
- Improved and refined the wording in the README
- Move the documentation script into apps and added a script so you can generate documentation files when talkpipe is installed

## 0.3.1
- jupyter notebook widgets
- a hash segment

## 0.3.0
- Basic web app for writing and executing ChatterLang scripts, along with endpoints for the underlying functionality.  Includes the ability to:
  - write scripts in a text area and compile/execute them.
  - interactive provide text input to the script if the script requires it.
  - the ability to see logging statements emitted.
  - run the server using a command "chatterlang_workbench" that is included in the whl file.
  - view documentation for the include sources and segments.  Note that the documentation is rebuilt
  everytime a whl file is generated.
  - view and load various example scripts.
installed.  This works on at least windows and linux
- Added comment support for ChatterLang, anything from a hash mark (#) until the end of the line.
- Added configureLogging segment for configuring logging levels and files from within a script.  This is probably temporary and will be removed before 0.3.0 as a better solution is written.
- Consolidated the logic around configuring logging, migrating the various ways of specifying the configuration strings from chatterlang_script into the configure_logging method itself.

## 0.2.2 (2025-02-21)
- The rss segment can get the url to download from the rss_url configuration setting.
- Updated OpenAI source so that it can support guided generation (and thus the llmScore segment)

## 0.2.1 (2025-02-21)
- Catch all ConnectionErrors when downloading the robots.txt file.
