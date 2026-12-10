# Running and serving

## Run (F5)

Run executes the whole workflow in a separate process and shows what it
prints under **Output**. Only a `print` step shows items: a pipeline without
one runs silently.

- Several pipelines run one after another, top of the canvas first. The
  Script tab shows the order.
- A pipeline that **starts with a segment** takes its input from the box
  under the output, one item per line. Each line is plain text, so a first
  step that reads a form field gets nothing: test that with Serve.
- A pipeline that starts with the **prompt** source is a conversation: type a
  line under the output and press Enter, as often as you like. *End input*
  finishes it.
- **Stop** (Shift+F5) ends a run.

## What a run asks and shows

Some steps talk to you while the workflow runs.

- **Questions.** `askFile`, `askUrl`, `askText`, `askChoice` and `saveAs`
  open a dialog when their turn comes. Cancel ends that step's part of the
  run without an error.
- **Displays.** `gauge`, `progress`, `showTable` and `showImage` draw on the
  **Dashboard** tab, beside Output, and pass their items on. Each display
  has a title (the step's `title` parameter) and is updated in place; give
  two gauges different titles to see both. The Dashboard keeps the last
  run's displays until the next run starts.
- **Ask each run.** A parameter that is a file's path or a web address has a
  **…** button: choose a file or folder now, or pick *Ask each run* to be
  asked every time you press Run. The value becomes a `$ask_…`
  configuration key, so the same script still runs outside the composer
  with that key set.

The same steps work from a command line, where a question is a typed line
and a display is text.

## Serve (F6)

Serve turns the workflow into a small web application: a form in the browser
and a JSON endpoint, each submission going through the pipeline as one item.
*Open in Browser* opens the page.

A served workflow is a single pipeline that starts with a segment, because
the submitted form is its input. Nobody is at this window to answer a served
workflow's questions: a step that asks uses its `default` or its `key`. The first step reads a form field by name,
for example `llmPrompt[field="prompt"]`. **Serve Settings** (the arrow beside
Serve) chooses the form's fields and title.

After changing the canvas, Stop and Serve again: the server keeps the
workflow it was started with.

## When a run fails

Read the last lines of the Output tab first: an error names the step that
failed.
The Problems tab lists what the composer could tell before running, type
check mismatches included. The most
common first failure is a model step with no model: see
[Models and settings](topic:models).
