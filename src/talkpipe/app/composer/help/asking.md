# What a run asks and shows

Some steps talk to you while the workflow runs.

- **Questions.** `askFile`, `askUrl`, `askText`, `askChoice` and `saveAs`
  open a dialog when their turn comes. Cancel ends that step's part of the
  run without an error.
- **Displays.** `showGauge`, `showProgress`, `showTable` and `showImage` draw on the
  **Dashboard** tab, beside Output, and pass their items on. Each display
  has a title (the step's `title` parameter) and is updated in place; give
  two gauges different titles to see both. The Dashboard keeps them until
  the next run; a served workflow's are text in Output.
- **Ask each run.** A parameter that is a file's path or a web address has a
  **…** button: choose a file or folder now, or pick *Ask each run* to be
  asked every time you press Run or Serve. The value becomes a `$ask_…`
  configuration key, so the same script still runs outside the composer
  with that key set.

The same steps work from a command line, where a question is a typed line
and a display is text.

## Try it

Five recipes in the **Recipes** tab ask or show, and need no model:

- *Greet by name* and *Pick from a list*: a question in a dialog.
- *Count the words of a file you choose*: a file dialog, then a table.
- *Watch a gauge and a progress bar*: displays that move as items arrive.
- *Fill a table and save it*: a table, then a save dialog.

## Without anybody there

A step that asks takes a `key` and a `default`. A configuration value under
the key answers in place of a person; the default is used when nobody can be
asked, as in a served workflow or a scheduled run. With neither, the run
fails and names the key to set.

To write your own step that asks or shows, see
[Components of your own](topic:extending).
