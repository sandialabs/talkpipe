# Recipes, files and plugins

## Recipes

The **Recipes** tab holds small working workflows. The first thirteen need
no model: filter numbers, tidy text, count words, find and search files, a
fork, a loop, and five that [ask and show](topic:asking). The rest use one: ask a model, chat, summarize files, score
items, index documents and ask questions of them, a fork, a loop.
*Add to workflow* puts one beside what is on the canvas,
*Replace workflow* starts over with it. Either is one Undo step.

## Saving

**File ▸ Save** writes a `.tpflow` file: the steps, their parameters, where
they sit, and the serve settings. That is the file the composer opens again.

## Export

**Export…** opens the **Export** tab: the workflow as code, kept up to date
as you edit. See [Taking it with you](topic:using). The forms:

- **ChatterLang script**, for `chatterlang_script --script file`.
- **Python (pipe API)**, the same pipeline built with TalkPipe's classes.
- **Python function**, the script compiled, followed by `run`, a function made of
  it, with an example of calling it. *Takes one item* and *Returns one
  item* choose whether `run` works on single values or lists.
- **Shell command**, ready to paste into a terminal.
- **Compose service**, to run or serve it in a container.
- **Python module (folder)**, with a small window.

Copy it or save it to a file. See
[Using a workflow from Python](topic:python) for what the Python forms mean.

Relative paths (files a step reads, module files) are kept as written. Run
resolves them from the folder the composer was started in, an export from
the folder it runs in, so use full paths in a workflow you will move.

## Plugins

Recipes and Export are plugins, and other packages can add their own panels
and menu entries. A closed panel comes back from the **Plugins** or **View**
menu. `chatterlang_composer --no-plugins` starts without any.
