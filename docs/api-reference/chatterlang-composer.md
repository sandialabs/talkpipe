# ChatterLang Composer

**`chatterlang_composer`** - A desktop application for working out an analytic
and taking it with you. You open your data, add steps, and see the items at
every step until they are right. Steps that work are kept as steps of your
own, to use again. The finished analytic leaves the composer as a Python
function for your application, or runs as it is through one of talkpipe's
applications. The ChatterLang script is always shown, so it also works as a
way to learn the language.

To start it: `pip install "talkpipe[composer]"`, then `chatterlang_composer`
(details under [Install](#install)), and follow [A first pipeline](#a-first-pipeline).

![The composer with a table opened, filtered and averaged. Each card shows its settings and how many items left it; the items after the selected step are underneath, and a bar offers to keep the two steps as one.](images/chatterlang-composer.png)

*A table of tensile tests is opened, filtered and averaged by heat
treatment. The cards say what each step does and how many items left it, the
items themselves are underneath, and since the run went well the composer
offers to keep the two steps as one.*

New here? [The Composer, step by step](../guides/composer-step-by-step.md) builds
two workflows click by click, and sets up a language model on the way.
[From a table to something you use](../guides/composer-from-data-to-code.md)
explains the workflow (open, build and look, keep, export, come back) and
follows an example in pictures. This page is the reference. Why to work this way is
in [Why TalkPipe](../why-talkpipe.md), and the reasons behind the design are in
[The design of the Composer](../architecture/composer-design.md).

## From data to something you use

1. **Open data.** *Open data* on the toolbar, or a button on the empty
   canvas, takes a table (CSV, TSV, JSON, JSON lines, and Excel when
   the `excel` extra is installed, which `composer` brings), a folder of documents, text you paste, lines
   you type while it runs (the `prompt` source), a step someone sent, a
   script, or an example. A table is shown first as it was read: the row that holds the column names (lines above it are common in
   files from instruments), a line of units under them, which can be left out,
   which columns are numbers, which have empty cells. Each row becomes an
   item, and each column a field. Names that are not on
   the first line are found by one of them, so the next file may have a line
   more above them.
2. **Add steps.** The component list is grouped by purpose and searched in
   everyday words. *▾* beside a parameter offers the fields there are.
3. **Run and look.** The **Items** tab shows the selected step's items *Before*
   and *After*. Items from before a change are marked as such. *Run from This
   Step* (F8) reuses the items before it, and *Try 20 Items* takes the same
   random twenty each time. A run that would mislead does not start: a
   required setting is missing, or a filter compares text with a number.
4. **Measure a model.** When a field holds answers known to be right, the step
   *Compare with known answers* (`compareAnswers`) after the model's counts how
   many agree, and how many the most common answer alone would get.
5. **Keep steps.** *Keep as a Step…* (Ctrl+K) makes one step of several. See
   [Steps of your own](#steps-of-your-own).
6. **Export it.** *Export…* (Ctrl+E) shows the workflow as code for your own
   application. See
   [Taking it with you](#taking-it-with-you).

A step no component covers can be written with an AI assistant: *Copy a
request for your AI assistant…*, shown when a search finds nothing, copies a
request with the fields there are, the steps that exist and the form an
answer must have. The answer is pasted into the same window, and the step
joins *My steps*. **Paste Script** takes the script out of an assistant's
answer, with or without the talk around it.

### Steps of your own

A kept step is a file in your steps folder (`~/my_steps` unless you change
it): one function with a docstring, whose settings are its parameters.
*Delete this step…*, on its right-click menu under *My steps*, moves the file to
the trash. Whatever uses the step stops working, except folders you exported,
which hold their own copy.

```python
from collections.abc import Iterable, Iterator
from talkpipe.chatterlang.registry import register_segment
from talkpipe.pipe.core import segment
from talkpipe.pipe.tables import keepWhere, summarizeBy
from typing import Annotated, Any


@register_segment("strong_specimens")
@segment()
def strong_specimens(
    items: Iterable[Any],
    limit: Annotated[int, "The least yield, in MPa"] = 900,
) -> Iterator[dict[str, Any]]:
    """Mean yield of the strong specimens, by heat treatment."""
    steps = (
        keepWhere(field="Yield MPa", compare=">", value=limit)
        | summarizeBy(by="Heat treatment", value="Yield MPa")
    )
    yield from steps(items)
```

The Python is the drawing: double-clicking the card opens these steps on a
canvas, with the items the step was given, and saving writes the file. A file
edited beyond this form still works, and opens as code. Because it is an
ordinary registered segment, the same file serves the composer, a script
(`--load-module`), another Python program (`import`) and an assistant that
looks for components with `talkpipe.catalog`.

Saving a changed step
names the analyses open here that use it, and offers a new name instead, so
an older analysis can stay as it was. *Replace with* on a card's menu lists
steps that take and give the same kind of item; settings of the same name are
kept.

A step of your own inside another is imported from its file, not copied.
Saving changes the steps and settings in the file and leaves the rest as you
wrote it; it is refused when the file was changed elsewhere in the meantime.

A step with a fork, a loop or a source inside it cannot be kept yet.

### Taking it with you

*Export…* opens the **Export** tab beside Selected step. It shows the workflow,
not the items of a run, as code in the form you choose: a ChatterLang script, a
Python function, pipe-API Python, a shell command or a compose service, each
with the lines that use it. [The plugins it comes with](#the-plugins-it-comes-with) describes
the forms.

After a good run, the bar above the canvas suggests exporting. Untick **Show this
next time** to stop it, or use **Edit ▸ Settings ▸ Composer**, which also
turns it back on.

**Python module** writes a folder (under `~/my_analyses`
unless you change it):

| File | What it is |
|------|------------|
| `strong_mean.py` | the analytic as a function; run as a program, it reads a file and writes a table |
| `__init__.py` | makes the folder a Python module: copied into a project or beside a notebook, `from strong_mean import strong_mean` works |
| `strong_mean_steps/` | the steps of your own that it uses, as they are now: two analyses in one program each keep their own version |
| `strong_mean.tpflow` | the drawing, to open in the composer again |
| `README.md`, launchers | how to run it, and files to double-click that open the small window |

**Try the copy** runs it in a process of its own on the same data, and the
window says whether it gave the same items. It runs every step again, so it is
not done unasked. The function takes a file
name, a list of items, or a pandas DataFrame, and returns a list of items.

The name, the steps left out and the settings chosen are saved with the
drawing, so exporting again to the same place updates the folder with the same
function. The place itself is a setting of your computer.
After a run with changed steps, the bar above the canvas says that the folder
does not have them yet. To take the items themselves, use *Save as CSV…* above
them, or copy them (Ctrl+C) into a spreadsheet.

When the analytic is the whole solution, talkpipe runs it: `python
strong_mean.py data.csv` for a scheduler, `python
strong_mean.py --window` for a small window (choose a file, Run, save the table), or
`chatterlang_serve` for a web page, when the workflow takes what someone types.

*Open data ▸ Something Sent to Me…* takes the folder's `.py` or the `.zip`
back, drawing and steps. The `.zip` has neither your data nor the example
items kept in your steps. Saving into the folder again asks first when a file
in it was edited.

A workflow with a fork or a loop is written to the folder as a script only.

What makes it more than a diagram editor: talkpipe components declare what
they require and what they emit, and the composer uses that to show **what
can validly come next**. The same declarations are available in code through
`talkpipe.catalog`, so a script or an AI agent can ask the questions the
composer answers on screen; see
[Declared input and output types](../architecture/types.md).

## What you see

- **Components** (left): every source and segment registered with your
  talkpipe, plugins included, and under **Flow** ChatterLang's own
  constructs: Variable, Fork and Loop (see
  [Loops, forks and variables](#loops-forks-and-variables)). Select a step on the canvas and each segment is
  marked for that position:

  | Marker | Meaning |
  |--------|---------|
  | green, bold | made for this: it asks for the kind of item the selected step emits (text after a step that emits text, a path after `listFiles`). `print`, `diagPrint` and `firstN` are always marked this way, since they are useful after any step |
  | pale green | takes anything: it fits because it works on any item (`log`, the filters) |
  | amber | may fit: it depends on which kind of item turns up, on a field that may not be there, or on whether a plain string is the path or web address the segment wants (put `cast[cast_type="path"]` before it to say so) |
  | grey | cannot tell: the segment does not declare its types, its types depend on a required parameter not set yet (`cast` before its `cast_type`), or what the selected step emits is not known, so nothing rules it out |
  | red, struck through | does not fit what the selected step emits |

  With no step selected the list is about the last step of the pipeline
  (the last pipeline, when there are several), so a double click carries on
  from its end.

  **What can come before / What can follow** switches the list round. When
  you know the step you want (`readFile`) but not what should feed it,
  select it and choose *What can come before*: sources and segments are
  then marked by what they emit, bold green for the ones that emit what the
  step asks for (`listFiles`), amber for the ones that may (`echo`: a plain
  string may be a path), red for the ones it cannot take. A component whose
  output depends on its own input (`print`, `firstN`) is grey. A double
  click puts the component in front of the step, between it and whatever
  fed it; a source goes at the head of the pipeline. With no step selected
  this list is about the first step. A source has nothing before it, so
  with a source selected the switch is disabled and the list is of what
  can follow.

  Segments made for the item are listed first, then the ones that take anything, and "Hide what does not fit" removes the
  red ones. **Click a component to read about it before using it**: the pane
  under the list shows what it does, what it needs and emits, how it fits
  here, and every parameter with its type, default and description. Hovering
  shows the short version. Dragging adds it where you drop it;
  double-clicking it, or pressing Enter on it, adds it right after the
  selected step.
- **Canvas** (centre): drag a source in to start a pipeline. Drag a segment
  onto or next to a step to add it after that step; dropped between two
  linked steps it goes in between. While you drag, the step it would attach
  to is outlined in the colour of the fit, so a bad match shows red before
  you let go. You can also drag from a step's right-hand dot to another step
  to link them, and select a link or a step and press Delete. Deleting a
  step from the middle of a pipeline links its neighbours to each other.
  Outside a fork a step has one input and one output, so linking a step
  that already had a link replaces it (the status bar says which). Edit ▸
  Undo (Ctrl+Z) takes back a change to the workflow, moving a step
  included.

  **Tidy**, **−**, **+** and **Fit** sit in the bottom right corner of the
  canvas. It zooms from 30% to 250%: with **+** and **−**, View ▸
  Zoom In and Zoom Out (Ctrl++ or Ctrl+=, and Ctrl+-), Ctrl with the mouse
  wheel, or a pinch on a trackpad. View ▸ Actual Size (Ctrl+0) goes back to
  100% and **Fit** (Ctrl+9) shows the whole workflow. A workflow wider
  than the canvas is first laid out again to fit it: a long pipeline goes
  on under itself, row after row, and the link from the end of a row
  curves round to the start of the next, so that nothing runs off the edge
  or shrinks until it cannot be read. A fork stays with its branches.
  **Tidy** (Ctrl+L) lines every pipeline up in one row again, and Edit ▸
  Undo takes either back. On a Mac, Ctrl in these is the Command key.

  Every step shows what it emits. A step that cannot work with what it
  receives is outlined in red, as is the link into it.
- **Tabs** (above the canvas): each tab is a workflow of its own, with its
  own canvas, file, undo history, input and output. See
  [Several workflows at once](#several-workflows-at-once).
- **Selected step** (right): what the step receives, needs and emits, any
  problem with it, and a form for its parameters (for a variable its name,
  for a loop frame how many times it runs). Leave a field empty to
  keep the component's default; type `""` for an empty text value (echo's
  `delimiter=""`, which emits the text without splitting it). `@name` and `$name` are written as
  ChatterLang variables and configuration values rather than as text. A
  parameter the component does not take (a misspelling in a pasted script,
  say) is shown in red and listed as a problem; clear its field to remove
  it.

  Hover over a parameter, its name or its field, to read what it is for,
  with its type and default.

  A parameter the step cannot run without is labelled "(required)", and a
  step missing one has a light red border, a small red ! on its corner and
  "! needs …" naming the parameters, and is listed under Problems until
  each has a value.

  The script, the fit marks and the problem list follow each keystroke;
  there is nothing to confirm. A run of typing in one field is undone as one
  change. Parameters that usually hold several lines (prompts, templates)
  get a taller box, and the ⤢ button beside any text field opens it in a
  large window; a value may span lines.

  When a segment is attached, or linked to a step by hand, the composer
  fills in the parameters that point it at the right part of its input:
  after `readFile`, `llmPrompt` gets `field="content"`, the primary content
  field, and a file reader such as `readcsv` gets `field="source"`, the
  field that is a path. A parameter you have set is left alone, and the
  status bar says what was set. If you clear it, a button offers it again.

  A parameter talkpipe reads from its configuration when it is left empty
  (the model and provider of `llmPrompt`, for one) shows the configured
  value in the empty field, "llama3.2 (from settings)". A line above the
  form says which parameters your settings already cover, so there is
  nothing to enter, and which could be set once in Edit ▸ Settings.

  A model or provider field (`model` and `source`, and the
  `embedding_model` and `embedding_source` of the RAG and vector database
  segments) has a **▾** button beside it that opens a list to choose from:
  the registered providers, or the models of the step's provider (the one
  set on the step, else the one in your settings; every provider's models
  when neither is set, and choosing one then sets the provider too). The
  models are asked of the provider the first time the list is opened, and
  *Look again* asks once more. When a provider cannot say what it has (no
  API key, the server is not running, it has no way to list models), the
  list says why. The list of every provider's models has only the providers
  that answered: set the step's provider to see why another is missing.
  The field always takes a name you type, listed or not.
- **Workflow** (bottom): the items before and after the selected step, the
  generated ChatterLang script, the list of problems (click one to go to the
  step), and the output of a run.

- **Modules** (a tab beside Workflow): the Python files of your own
  components in use, and whether each is loaded. See
  [Components of your own](#components-of-your-own).

On a small screen, the View menu hides and shows each panel (Ctrl+1
Components, Ctrl+2 Selected step, Ctrl+3 Workflow, Ctrl+4 Modules) to give the canvas the
room; a panel's close button does the same. A plugin's panel that was
closed comes back from the View menu or the Plugins menu.

The composer is drawn in light colours whatever the desktop's theme is.

Nothing is ever blocked. A link the types say is wrong is drawn red and
listed as a problem, but you can still make it and run it: a declaration can
be wrong, and undeclared components can do anything.

## A first pipeline

1. Double-click **Fixed values** (`echo`) under *Start with*. It is the
   simplest source: it emits the text you give it, split at commas.
2. With the step selected, type `hello,world` into **data** on the right.
3. Search for `print` and double-click **Print** (`print`). A link joins the
   two, and the *Script* tab now reads `INPUT FROM echo[data="hello,world"]` and
   `| print`.
4. Press **Run** (F5). The *Items* tab shows the items at the selected step,
   and the *Output* tab what `print` wrote: `hello` and `world`.
5. Press **Export…** for the Export tab (beside Selected step) and choose the form your
   application needs (the ChatterLang script, Python code, or a shell
   command that runs it with `chatterlang_script`), then **Copy** or
   **Save…** it.

The Composer does not need the `print`: the *Items* tab shows every step's items.
`chatterlang_script` does: it writes out only what a step such as `print` does.
From here, select a step and look at the component list: it shows what can
follow it.

## Loops, forks and variables

The **Flow** group at the top of the component list holds three things that
are part of ChatterLang itself. They are added like any component.

**Variable** (`@name`, drawn as a capsule). Linked after a step it keeps the
items that pass through it and passes them on: `| @name`. As the first step
of a pipeline it emits what the variable holds: `INPUT FROM @name`. Its name
is set in the Selected step panel. Variables are how one pipeline hands its
items to a later one.

**Fork** (drawn with cut corners). Every link out of a fork starts a
*branch*, and every item the fork receives goes down each branch. Drag from
the fork's right-hand dot to a step for each branch, or select the fork and
double-click a component: after a fork, a new step starts a new branch.
The branches either end, or *rejoin*: link the last step of each branch to
one common step, and the pipeline carries on from there with what all the
branches emit (in the order it arrives, which is not fixed, because the
branches run side by side). It is written inline, one step per line:

```
INPUT FROM echo[data="1,2,3"]
| cast[cast_type="int"]
| fork(
  scale[multiplier=10],
  firstN[n=1]
)
| toList
| print
```

Branches are written from the top of the canvas down. Forks can be put
inside a branch of another fork. What keeps the picture writable:

- Only a fork has several links out, and only the step where a fork's
  branches rejoin has several links in. A link that would give some other
  step a second input or output replaces the old link, as before.
- A link from outside a fork into the step where its branches rejoin is
  refused, and so is one straight from the fork to that step (a branch
  needs a step), a second step for the same fork's branches to rejoin at,
  and a link that would lead a step's output back to itself. The status bar
  says why.
- ChatterLang sends *everything* the branches emit to the step after the
  fork. A branch drawn as ending while others rejoin still feeds that step,
  so it is listed under Problems until you link it too.
- Deleting the step where branches rejoin makes them rejoin at the step
  after it. Deleting a fork with several branches leaves each branch as a
  pipeline of its own (the step where they rejoined stays linked to the
  topmost); a fork with one branch is taken out like any other step. A fork
  with no branches yet is left out of the script and listed under Problems.

A fork sends each item down every branch unless its `mode` is set to
`round_robin`, which deals the items out one branch at a time. The fork's
panel also offers `max_queue_size` and `num_threads`; they are written as
`fork([mode="round_robin"] a, b)`.

**Loop** (a titled frame, `LOOP 3 TIMES`). The pipelines whose *first step*
lies inside the frame are the loop's body and run that many times, in order.
Drag the title to move the frame together with what is in it, the
bottom-right corner to resize it; click the title or the border to select
it and set the count in the Selected step panel. With a frame selected,
double-clicking a component puts it inside the frame. Deleting a frame
leaves its pipelines on the canvas, where they run once. Frames can be
nested. Items do not pass from one pass of a loop to the next by
themselves, which is what variables are for:

```
INPUT FROM echo[data="1"]
| cast[cast_type="int"]
| @x;
LOOP 3 TIMES {
  INPUT FROM @x
  | scale[multiplier=2]
  | @x
};
INPUT FROM @x
| print
```

This prints `8`. The types follow all three: a branch is checked against
what its fork receives, the step after a fork against what all its branches
emit, and a pipeline that reads a variable against what the pipelines before
it stored there. After a loop, a variable holds what any pass may have
stored (`int | float` in the example above); one whose type keeps changing
from pass to pass is shown as unknown.

## Starting from a script

**Paste Script** (Ctrl+Shift+V, also on the toolbar) takes ChatterLang text,
from the clipboard or typed, and puts its pipelines on the canvas as rows of
linked steps (a fork's branches stacked between the fork and the step where
they rejoin, a loop as a frame around its pipelines), either replacing what
is there or adding to it. File ▸ Import
Script does the same from a file. Comments are dropped, `CONST` values are
filled in where they are used, and `@variable` and `$config` parameter
values are kept as written. A quoted-text source (`INPUT FROM "a, b"`) or a
`$config` source becomes an `echo` step with `delimiter=""`, so the text is
still emitted whole rather than split at its commas.

Paste the script alone: not the `chatterlang_script --script '...'` command
around it, and not the quotes of a Python string.

A script that uses something the canvas cannot draw is refused with a message
saying which, and the canvas is left alone. That is a *named* fork
(`-> name` at the end of a pipeline, `name ->` at the start of others) and a
fork branch that has a source of its own (`fork(INPUT FROM ...)`).

The script the composer writes back has the same structure as the one it
read, with one exception: after a fork with a single branch, the steps that
follow are drawn (and written) as part of that branch, `fork(a) | b` as
`fork(a | b)`, which does the same.

## Several workflows at once

The window holds any number of workflows, one per tab above the canvas.
Everything else in the window (the component list's marks, the Selected
step form, the script, the problems, the output) is about the tab in
front.

- **File ▸ New** (Ctrl+N) starts a workflow in a new tab; **File ▸ Open**
  (Ctrl+O) opens each file you choose, and you can choose several, in a tab
  of its own. A file that is already open is brought to the front, and an
  empty untitled tab is used rather than left behind. **File ▸ Open
  Recent** lists the last ten workflows and projects opened or saved,
  the latest first (a project appears once, not each of its workflows);
  one that has been moved or deleted is reported and dropped from the
  list, and **Clear Menu** empties it. The × on a tab, or
  **File ▸ Close Tab** (Ctrl+W), closes it, asking first about unsaved
  changes; tabs can be dragged into another order.
- A tab is named after its file, with a `*` while it has unsaved changes.
  **File ▸ Rename Tab**, or a double click on the tab, gives the workflow a
  name of its own, which is saved in its `.tpflow` file; an empty name goes
  back to the file's.
- **Each tab runs on its own.** Run, Serve and Stop act on the tab in
  front, so one workflow can be served while another runs. A tab whose
  workflow is running is marked `▶` (`⇄` when it is served) and its name is
  green, and the right-hand end of the status bar lists everything that is
  running, with the address of each served workflow, whichever tab is in
  front. The Output tab shows the output of the tab in front; a message
  about another tab's run starts with that tab's name. Each tab keeps its
  own port, and Serve refuses a port another tab is serving on.
- **The window holds one project: the open workflows and the project's
  modules.** A [module file](#components-of-your-own) is never attached to
  a single workflow: whatever is loaded works in every open workflow. It is
  either *global* (Settings ▸ Extra modules: loaded whatever project is
  open) or the *project's*. **File ▸ Save Project** writes a `.tpproject`
  file listing the files of the open tabs in order (so every tab holding a
  workflow must have been saved to a file first) and the project's module
  files; the global ones belong to your settings and are left out. Opening
  it, from File ▸ Open or the command line, closes what is open (asking
  about unsaved changes), since one project is open at a time, and opens
  each of its workflows in a tab. The modules are code, so the composer
  asks once before loading any it does not already load. **File ▸ New
  Project** closes everything and starts empty. The window's title names
  the project, and closing a project whose module list has changed asks
  whether to save it first. The workflows stay ordinary `.tpflow` files, so
  each also opens on its own, into the project that is open; it then needs
  the modules to be loaded there. The project is a short JSON file with
  paths relative to its own folder, so a folder of workflows and modules
  can be moved or shared with it as one:

  ```json
  {
    "format": 2,
    "workflows": ["fetch.tpflow", "digest.tpflow"],
    "modules": ["my_segments.py", "feeds.py"]
  }
  ```

  A `.tpgroup` file from an earlier pre-release (workflows only) still
  opens, and a `.tpflow` file from one that names module files of its own
  hands them to the open project when it is opened (after the same
  question); saved again, it no longer names them.

```bash
chatterlang_composer fetch.tpflow digest.tpflow   # one tab each
chatterlang_composer morning.tpproject            # the project: its workflows and modules
```

## Running and serving

- **Run** (F5) executes the workflow with talkpipe's `chatterlang_script` in
  a separate process and streams its output. A workflow that starts with a
  segment instead of a source takes its input from the box under the output,
  one item per line. An empty box means no items. A first pipeline that only
  defines something for the others (a tool for an agent, from a plugin) asks
  for no input, and the box stays away. Each line is plain text, so
  a first step that reads a field (`llmPrompt[field="query"]`, the shape a
  served form needs) finds nothing there: talkpipe logs a warning and the
  model is sent `None`. Test such a workflow with Serve.

  A workflow that starts with the **`prompt`** source is interactive: after
  Run, type in the line under the output and press Enter. Each line goes
  through the pipeline and its result appears above. "End input" tells the
  source you are done, so the workflow can finish; Stop also ends it.
- **Questions and displays.** See
  [What a run asks and shows](#what-a-run-asks-and-shows) below.
- **Test** asks the outside service a step relies on whether it answers,
  without running the workflow. A step that parses and has every parameter
  set may still not work: the model is not pulled, the server is elsewhere,
  the key is missing. A step that can be tested (the model steps `llmPrompt`,
  `llmScore`, `llmExtractTerms`, `llmBinaryAnswer`, `llmVisionPrompt` and
  `llmEmbed`, and any component of yours that
  [declares a check](../architecture/extending-talkpipe.md#checks-for-outside-services))
  carries a mark on its corner:

  - a **red exclamation mark**: a required parameter is missing, or the test
    failed, and the reason is under Problems;
  - a **yellow caution sign**: everything is set, and nothing has been asked
    yet;
  - a **green tick**: the service answered.

  Click the yellow mark to test that step (a click anywhere else on the step
  selects it, as before), press F7 for the selected step, or choose
  **Run ▸ Test All Steps** (Shift+F7), which is greyed out when the workflow
  has nothing to test. Nothing is tested unless you ask: a test of a paid
  provider sends it a very small request. The test runs in a separate
  process with the settings Run would use, and is given up after 90 seconds.
  A result holds until the parameters it depends on (for a model step, the
  model and the provider), the settings or the extra modules change, and
  for as long as the window is open; it is not saved with the workflow,
  since it is about this machine. A step that is untested or failed can
  still be run.
- **Serve** (F6) hands the workflow to talkpipe's `chatterlang_serve` on the
  chosen port: a web form and a JSON endpoint that feed each submission to
  the pipeline. A served workflow must be a single pipeline that starts with
  a segment, because the submitted data is its input. "Open in Browser"
  opens the page. A fork is fine in a served pipeline; a loop frame is not.
  The port cannot be changed while the server runs, and the
  server keeps the workflow it was started with: after changing the canvas,
  Stop and Serve again.

  Each submission arrives as one item with a value per form field, and the
  first step reads a field by name. The form is chosen like this:

  1. **Serve Settings** (the drop-down beside Serve, or the Run menu) lists
     the fields yourself: name, label, type (text, textarea, number, select,
     checkbox, date, email), whether it is required, a placeholder, and the
     options of a select. It also sets the page title and which field the
     page shows as the user's message. These settings are saved with the
     workflow.
  2. With no fields listed there, the form gets the fields the first step
     reads: `llmPrompt[field="query"]` is served a `query` field.
  3. Otherwise it is talkpipe's own form, a single `prompt` field.

  The output says which fields the form has each time you serve, and
  points out a first step that takes a `field` but has none set: Run
  hands it plain lines, but served it is given the whole submission (a
  dictionary of the form's fields), so set `field="prompt"` (or the name
  of your field) on it.
- **Stop** (Shift+F5) ends either.

With several pipelines on the canvas, Run executes all of them, one after
another, from the top of the canvas down (then left to right); the Script
tab shows the order. A loop frame takes its turn where the frame's top edge
is, and its own pipelines run in the same order inside it. Only the first
pipeline can take typed input, and not when it is inside a loop.

### Components of your own

A module is a Python file that registers its own sources and segments (what
`chatterlang_script --load-module` takes). The composer has no editor of its
own: you write the file in the editor you already use, and the composer
loads it again each time you come back to its window.

The **Modules** panel (a tab beside Workflow, Ctrl+4) lists the module files
in use, one row each: the file, its scope (*global*, or *this project*),
its status, and the components it registers. Every module listed works in
every open workflow.

- **New…** (also File ▸ New Module) asks where to save, writes a file with
  one segment and one source to start from (fully annotated: the items
  they take and emit, and a description of each parameter), adds it to
  this project and opens it in your computer's editor for Python files.
- **Attach…** adds module files you already have to this project, several
  at once.
  Dropping `.py` files on the panel does the same.
- **Remove** stops using the selected files; the files themselves stay. The
  components they registered go, and one they had replaced comes back.
- **Edit** opens the selected files in your editor (so does a double-click).
- **Make Global** and **Keep with This Project** move a file between the
  two lists. Global files are kept in your settings and load whatever
  project is open; the project's are saved by
  [File ▸ Save Project](#several-workflows-at-once).
- **Reload** loads changed files now. You rarely need it: coming back to the
  composer's window does the same.

The components appear in the component list with their help and parameters,
which names the file each comes from (click the name to go to its row), and
the files are passed to Run and Serve and written into every Export form
(`--load-module` in the shell command, `load_module_file` in the Python
files). So the loop is: save in your editor, switch back to the composer,
Run. The status bar says what was loaded. A component the file no longer
registers leaves the list, and a step that still uses it is reported under
Problems as an unknown component.

- **A module that replaces an existing component** (it registers a name
  talkpipe, a plugin or another module file already uses) works, and is
  pointed out: a note under Problems, a mark on the component in the list
  and in the panel. Removing the module puts the original back.
- **A module that stops loading** (a typo, an import that fails) is **out of
  sync**: the components from the last time it loaded stay in the list and
  on the canvas so you can keep working, and the panel, Problems, the
  component list, the steps that use them and the status bar all say so.
  Run and Serve read the file itself, so they fail until the file loads
  again.
- **A module is code and runs on your computer**: opening a project that
  names modules asks before loading them. Declined ones are listed as not
  loaded, and **Load** in the panel loads them later.

Two older ways to name module files remain: **Run with Config** (the
drop-down beside Run, Ctrl+F5) for this project, and **Edit ▸ Settings ▸
Extra modules** for the global ones. They edit the same two lists.

**Save…** on the Script tab saves the ChatterLang for use outside the app
(`chatterlang_script --script workflow.script`). Workflows themselves are
saved as `.tpflow` files (JSON: the steps, their parameters, positions and
links, and the loop frames). A workflow that uses a fork, a variable step or
a loop is saved in a newer format that earlier versions of the composer
decline to open; one of straight pipelines is saved as before. File ▸ Open and the command line take `.tpflow` files and
[projects](#several-workflows-at-once) (`.tpproject`) only; a
ChatterLang script comes in through Import Script (in a tab of its own) or
Paste Script.

## Help

**Help ▸ Composer Help** (F1) opens a window of short pages that stays open
beside the composer: ten on the composer itself (a first pipeline, the
window, building, forks and loops, running and serving, what a run asks and
shows, several workflows at
once, models and settings, recipes and export, keyboard shortcuts) and eight on talkpipe (the ideas,
ChatterLang on one page, items and fields, Python expressions in a step,
the components most workflows are made of, calling a workflow from Python,
components of your own, and where the full documentation is). Each is a minute's reading. The search
box narrows the list to the pages that contain every word typed and goes to
the first place the page has it; Enter goes to the next. The Help menu also
opens three of the pages directly.

The pages are Markdown files in `talkpipe/app/composer/help`, listed in
that package's `TOPICS`.

## Settings

**Edit ▸ Settings** (the application menu's Settings on a Mac) has two
pages.

The **TalkPipe configuration** page shows what talkpipe is running with: every
key in `~/.talkpipe.toml`, every `TALKPIPE_…` environment variable, and the
settings talkpipe documents with what each is for and values worth trying.
Keys the workflow reads as `$key` are listed first, marked *not set* when
nothing provides them. Choose a setting (or type a key of your own), give a
value, then:

- **Set for this session** sets the environment variable in the composer
  and in every workflow it runs or serves from then on, until the composer
  closes. Nothing is written to disk.
- **Save to file** writes the key to `~/.talkpipe.toml`, creating the file
  (readable by you only) if there is none. Only that key's line changes;
  comments and the rest of the file stay as they are. A key whose value the
  pane cannot rewrite safely (one spread over several lines, say) is refused
  with a message and the file is left alone.

A key of your own is saved as text: `3` is written as `count = "3"`, which
a number parameter refuses, so write a number into the file by hand (the
command line's `--count 3` is a number). An environment variable wins over
the file, and the list says which one a value comes from. Passwords and keys are listed only as being set. The
provider keys `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are read from the
environment under those names, so they can be set for the session but not
saved to the file.

A change on this page takes effect at once, whether the window is then
closed with OK or Cancel.

The **Extra modules** page names the global module files, loaded whatever
project is open
(see [Components of your own](#components-of-your-own)); those take effect
with OK.

## Install

The composer ships inside talkpipe but its desktop toolkit (PySide6) does
not come with a plain install, since it is a few hundred megabytes. The
`composer` extra adds it, and so does `all`:

```bash
pip install "talkpipe[composer]"   # "talkpipe[all]" adds every provider
chatterlang_composer            # or: chatterlang_composer my.tpflow other.tpflow
```

The composer needs TalkPipe 1.5.0 or later: earlier releases have no
`composer` extra and no `chatterlang_composer` command.

It opens behind a splash screen that stays a couple of seconds (a click
dismisses it); `chatterlang_composer --no-splash` starts without it.

The composer is a desktop application, so it needs a display. In a remote
shell or a container on Linux, where there is none, it says so and exits;
start it from a desktop session, or over SSH with X forwarding (`ssh -X`).
On a Linux desktop that runs X11 rather than Wayland, Qt also needs the
system library `libxcb-cursor0` (`sudo apt install libxcb-cursor0` on Debian
and Ubuntu): without it the composer stops with Qt's message that the "xcb"
platform plugin could not be loaded.

The splash screen is up while talkpipe's sources and segments are read:
importing all of them takes a few seconds, and the bar along its bottom and
the line "Loading sources and segments: n of m" show how far that is. The
window opens when they are all read. A click dismisses the splash only once
reading is done; with `--no-splash` nothing is shown until the window is.

Without the extra the `chatterlang_composer` command is still
installed: it says that talkpipe was installed without its `composer` extra
and which command adds it.

The components offered are whatever the talkpipe in the same environment has
registered, so install the extras and plugins you use alongside it.

Steps that call a language model, such as `llmPrompt`, need to know which
model and which provider. Set the step's `model` and `source` parameters, or
give talkpipe its defaults once (`default_model_name` and
`default_model_source` in `~/.talkpipe.toml`, or the environment variables
`TALKPIPE_default_model_name` and `TALKPIPE_default_model_source`). Each
provider's client library is a talkpipe extra, for example
`pip install 'talkpipe[ollama]'`; a run that lacks one says which to install.

## Plugins

A plugin adds to the composer from a package of its own: a panel, menu
entries, anything that reads or edits the workflow. The composer knows
nothing about a plugin beyond how to start it, so a plugin can depend on
libraries talkpipe does not.

A plugin is a callable that receives the window's `Composer`:

```python
# my_package/composer.py
from PySide6.QtWidgets import QPlainTextEdit


def plugin(composer):
    view = QPlainTextEdit(readOnly=True)

    def show():
        view.setPlainText(
            "\n".join(f"{s['name']} emits {s['emits']}" for s in composer.steps())
        )

    composer.changed.connect(show)
    composer.add_pane("Types", view)  # a tab beside Selected step
    composer.add_action("Tidy and run", lambda: (composer.tidy(), composer.run()))
```

and a package offers it through an entry point:

```toml
[project.entry-points."talkpipe.composer.plugins"]
types = "my_package.composer:plugin"
```

Installed in the same environment, it starts with every composer window.
Help ▸ About lists the plugins that are running. One that cannot be imported
or raises while starting is listed under Problems, and the composer carries
on without it. `chatterlang_composer --no-plugins`, or the environment
variable `TALKPIPE_COMPOSER_NO_PLUGINS=1` (or `composer_no_plugins` in `~/.talkpipe.toml`), starts without any. Whatever the
callable returns is kept for the life of the window, and its `close()`, if
it has one, is called when the window closes. Code that is already running
(a module file listed under Settings, a test) can call
`talkpipe.app.composer.plugins.register(name, plugin)` instead of declaring
an entry point.

A plugin is Python code running inside the composer with your rights:
install only plugins you trust.

### The plugins it comes with

Two plugins ship with the composer. Each is an ordinary plugin, declared
in talkpipe's own entry points and reaching the window only through the
`Composer` object (`talkpipe.app.composer.builtin`), so they are also worked
examples.
They are tabs beside the Selected step panel, which is in front when the
composer opens and when you click a step on the canvas. Close one and it stays
listed in the View menu and the Plugins menu.

**Recipes** lists starter workflows. The first thirteen need no model, no
service and no network, so they run as they are: filter and format numbers,
tidy and deduplicate text, count words as you type, find files that mention
a word, index files for word search and search them (`indexFTS` and
`searchFTS`), a fork, a loop with a variable, and five that
[ask and show](#what-a-run-asks-and-shows): greet by name (`askText`), pick
from a list (`askChoice`), count the words of a file you choose (`askFile`,
`showTable`), watch a gauge and a progress bar (`showProgress`, `showGauge`), fill a
table and save it (`showTable`, `saveAs`). The rest use a language
model: ask a model, chat, summarize files, score and filter, a news feed
digest, indexing documents and asking them questions, a fork, a loop with a
variable. Pick one to read what it does and
its script, then **Add to workflow** (or double-click) to put it below what
is on the canvas, or **Replace workflow** to start from it. Either is one
step for Edit ▸ Undo. A recipe that needs a component this install lacks
says so. A plugin or an installed package can
[add recipes of its own](#recipes-from-a-plugin-or-a-package); they follow
the built-in ones.

**Export** shows the workflow in a form to use elsewhere, kept current as
the workflow changes, with **Copy** and **Save…**. *How to use it* shows the
lines that load and run it:

| Form | What you get |
|---|---|
| ChatterLang script | The script, as on the Script tab |
| Python (pipe API) | A Python file that builds the same pipeline with talkpipe's classes and `\|`, and runs it |
| Python function | The ChatterLang script, compiled, then the optional part: `run`, a function made of it with `as_function`, and an example of calling it |
| Shell command | The `chatterlang_script` command, with `--stdin` when the workflow takes input |
| Compose service | A compose file for talkpipe's container image, tagged with the installed talkpipe's version (`experimental` for a pre-release, `latest` for a development build): `chatterlang_serve` when the workflow takes input, `chatterlang_script` when it does not |
| Python module | A function for the next file, a list or a DataFrame, with a command and a small window: see [Taking it with you](#taking-it-with-you) |

For the Python function, **Takes one item** and **Returns one item** set
`as_function`'s `single_in` and `single_out`: the function then takes one
item instead of an iterable, and returns the one item the workflow emits
instead of a list (raising `ValueError` unless there is exactly one). The
exported code carries a comment on both options, so they can be changed
there as well.

The file has no function wrapped around the workflow. It compiles the
workflow's ChatterLang script into `pipeline`, and then comes the part to
keep only if you want to call it:

```python
from talkpipe.chatterlang import compile as compile_

# The workflow, as its ChatterLang script.
SCRIPT = """\
| cast[cast_type="int"]
| scale[multiplier=2]
"""

pipeline = compile_(SCRIPT)

# Optional, for when you want to call the workflow from Python: ...
run = pipeline.as_function(single_in=True, single_out=True)

# An example of using it:
#
#     result = run("an item")
#     print(result)    # the one item the workflow emits
#
# or from another file: from my_flow import run
```

The pipeline is built once, when the file is imported, so a step that
remembers (a multi-turn `llmPrompt`) remembers from one call of `run` to
the next.

**Relative paths.** A relative path in a workflow — a file or folder a step
reads (`echo[data="docs/*.md"] | listFiles`, `path="./kb"`), or a module
file named under Run with Config — is kept as written, a step's in the saved
workflow and both in every export. Run and Serve resolve it from the directory the
composer was started in, not the folder the `.tpflow` file is in, and an
exported script, shell command or Python file resolves it from wherever it
is run. Use full paths in a workflow that will be run from elsewhere. The
Compose service mounts the module files (a relative one from beside the
compose file) and a file that a source reads by its full path; for other data, add
a volume and use the path inside the container.

**Name** sets what the module in that example, the service and the saved
file are called;
left empty it is the workflow's file name. A workflow with variables, a
loop or several pipelines has no direct pipe API form, so the two Python
forms compile its script instead (`compile(SCRIPT)`) and say why in a
comment. A `$key` becomes `config["key"]` in Python, a note on how to pass
it in the shell command, and an environment entry in the compose file.

### What a run asks and shows

A step can ask you something while the workflow runs, and show you
something that changes as items pass.

- **Questions** open a dialog when the step's turn comes: `askFile` (a file
  or a folder), `askUrl`, `askText`, `askChoice`, and `saveAs`, which asks
  where to save when its first item arrives. Cancel ends that step's part of
  the run without an error.
- **Displays** are drawn on the **Dashboard** tab beside Output: `showGauge`,
  `showProgress`, `showTable` and `showImage`, each passing its items on. A
  display is known by its title (the step's `title` parameter) and is
  updated in place, a few times a second however fast the items come. The
  Dashboard is emptied when the next run starts.
- **Ask each run.** A parameter that is a file's path or a web address has
  a **…** button in the step's form. *Choose a file…* and *Choose a
  folder…* fill it in now; *Ask each run* has the composer ask every time
  Run is pressed (and once when Serve is), offering the last answer again. The parameter then holds a
  configuration key (`$ask_save_fname_n2`), and the run is given the answer
  under that key, so the exported script runs anywhere that key is set.
- **Serve.** Nobody is at the window to answer a served workflow, so a step
  that asks uses its `default` or its `key` there. Serve's output says so
  when the workflow has such a step. A served workflow's displays come out
  as text in Output, not on the Dashboard, and every submission is a run of
  its own: `saveAs` writes its file anew each time, keeping the latest
  submission's items.

These are ordinary sources and segments: from `chatterlang_script` the same
workflow asks with typed lines and shows text, and a `key` parameter lets a
configuration value answer in place of a person. In Python they are
`from talkpipe.pipe.interactive import askFile, showGauge` (and the rest by the
same names). Writing one of your own is
described under
[Asking the user and showing them things](../architecture/extending-talkpipe.md#asking-the-user-and-showing-them-things).

A run reaches the window over a local connection that only that run is
given the address and one-time token of. What crosses is data (a widget's
name and its properties); the composer runs nothing a workflow sends.

### What a plugin can do

Everything is on the `Composer` object (`talkpipe.app.composer.api`). Steps
are named by their id (`"n3"`). Every edit goes through the same code as the
matching action in the window: it is checked the same way, shows on the
canvas at once, and the user can undo it. A call that cannot be carried out
raises `WorkflowError` with the reason and changes nothing.

| | |
|---|---|
| **Read** | `script()`, `path()`, `steps()`, `step(id)`, `workflow()`, `modules()`, `selected()`, `problems()`, `components()`, `component(name, kind)`, `fits_after(id)`, `items(id, limit)`, `my_steps()`, `recipes()` |
| **Edit** | `add_step(name, kind, after, params)`, `set_param(id, name, value)`, `set_params(id, {...})`, `remove_step(id)`, `link(up, down)`, `unlink(up, down)`, `select(id)`, `import_script(text, replace)`, `add_my_step(code, author)`, `clear()`, `tidy()`, `undo()`, `redo()` |
| **Run** | `run()`, `stop()`, `is_running()`, `was_stopped()`, `output()` |
| **Window** | `add_pane(title, widget, area)`, `remove_pane(dock)`, `panes()`, `add_action(text, callback, shortcut, tip)`, `add_widget(name, factory, kind)`, `add_recipe(name, summary, script)`, `step_request(wanted, after)`, `add_assistant(name, ask)`, `open_settings()`, `say(text)` |
| **Signals** | `changed`, `selection_changed(id)`, `run_started(mode)`, `run_output(text)`, `run_finished(mode, code)`, `recipes_changed` |

- `steps()` lists each step with its parameters, the ids of its inputs and
  outputs, what it receives and emits, and its problems; `fits_after(id)`
  says for every segment whether it fits after that step, which
  parameters talkpipe would set to make it fit, what stands in the way
  (`note`), and whether it asks for this kind of item or merely takes
  anything (`specific`, the two shades of the component list).
- `steps()`, `workflow()`, `fits_after()` and `recipes()` return plain
  dictionaries (`step["name"]`). `components()` and `component(name, kind)`
  return `Component` objects, read by attribute: `name`, `kind`, `summary`,
  `doc`, `params`, `requires`, `emits`, `category`, `title` and `words` (what
  it is for and is called in the list) and `module` (the module file one of
  your own comes from). Each method's docstring in
  `talkpipe.app.composer.api` lists what it returns.
- `items(id, limit=20)` gives what a step passed on in the last run: the
  `count`, the first `items`, the error that stopped it (`failed`), what it
  `warned` about, and whether the workflow has changed since (`stale`). They
  are the user's data: a plugin that sends them to a model should say so.
- A plugin that writes steps, as one with a language model can, gives
  `add_my_step(code, author)` the Python code. The user is shown it and
  decides; then it is one of *My steps*. `step_request(wanted, after)` is what
  to tell the model, and `add_assistant(name, ask)` puts a **Send to** button
  in *Ask your AI assistant for a step*, which calls `ask(request)`.
- `add_step(..., after=id)` links the step in exactly as double-clicking a
  component does with that step selected, including the automatic `field`
  suggestion. `kind` may also be `"variable"`, `"fork"` or `"loop"`.
- `add_pane` adds the widget as a tab beside the Selected step panel, which
  stays in front (call `raise_()` on the dock it returns to bring the new
  tab forward). `area="left"` or `"bottom"` adds it beside the Components or
  the Workflow panel instead. `area="column"` gives it a column of its own
  to the right of the Selected step panel, for a pane to keep in view
  beside the step's form; further `"column"` panes share that column as
  tabs. The user can move, float and close a pane like any panel, and show
  it again from the View menu or the Plugins menu.
- `add_widget` draws a widget of a running workflow the plugin's way
  instead of in its text form. For a display, `factory()` returns a
  `QWidget` with a method `show_props(props)`, called with the properties
  at each update; it goes on the Dashboard under its title. With
  `kind="ask"`, `factory(props, parent)` puts the question and returns the
  answer, or `None` when the user declines.
- `add_recipe` and `recipes()` are described under
  [Recipes from a plugin or a package](#recipes-from-a-plugin-or-a-package).
- The window holds a workflow per tab, and all of this is about **the tab
  in front**: when the user changes tab, `changed` and `selection_changed`
  are emitted and every call reads and edits the workflow now shown. The
  three run signals are the exception: they report the runs of every tab,
  since a run goes on when its tab is left.
- Call all of it from the Qt (main) thread. A plugin that works in another
  thread, as one that waits on a language model should, hands its results
  back with a signal.
- `composer.window` is the main window itself, for whatever the list above
  does not cover. It is not part of the stable surface.

### Recipes from a plugin or a package

A package that brings its own sources and segments can offer starter
workflows beside the built-in ones. A plugin adds one with `add_recipe`:

```python
from talkpipe.app.composer.api import Recipe


def plugin(composer):
    composer.add_recipe(
        "Shout",
        "Upper-case each line and print it.",
        'INPUT FROM echo[data="hello,world"] | lambda[expression="item.upper()"] | print',
    )
    # or: composer.add_recipe(Recipe(name, summary, script))
```

It is listed in the Recipes tab after the built-in recipes, whether the
plugin starts before or after the tab does, and returns the `Recipe`
(`name`, `summary`, `script`). A name already in use, or a script that does
not parse or uses what the canvas cannot draw, raises `WorkflowError` and
adds nothing. A recipe may use components that are not installed: like a
built-in one, it then says so in the tab.

A package with no plugin function can name its recipes in an entry point
instead, each pointing at a `Recipe` or at a list or tuple of them:

```toml
[project.entry-points."talkpipe.composer.recipes"]
my_package = "my_package.recipes:RECIPES"
```

These are read when the recipes are first asked for, in the order of the
entry points' names, and come before the recipes plugins add. One that
cannot be imported or listed is logged and left out. Starting without
plugins (`--no-plugins` and the settings above) leaves these out too.

`recipes()` returns every recipe, built-in and added, each as `{"name",
"summary", "script", "missing"}`: `missing` names the sources and segments
the script uses that this install lacks, so a reader can skip the recipes
that would not build here. `recipes_changed` is emitted when one is added.

## Limits

- Named forks (`-> name`) and a fork branch with its own source are not
  drawn; a script that uses them is refused.
- A loop frame is selected with the mouse; the arrow keys move between
  steps only.
- `CONST` values are filled in where they are used when a script is
  imported; the constants themselves are not kept.
- Parameters are edited as text or true/false, and a path or web address
  also has the **…** button; there is no chooser for parameters that take
  one of a fixed list of values.
- Run and Serve use the Python environment the composer itself runs in.

## Development

The code is `talkpipe.app.composer`; nothing else in talkpipe imports it.
Its tests are in `tests/talkpipe/app/composer` and build real Qt widgets
with `QT_QPA_PLATFORM=offscreen`, so they need no display. They are not
collected when PySide6 is not installed: use `uv sync --all-extras`, or
`pip install -e ".[dev,all]"`.

Regenerate the pictures with
`python docs/guides/images/make_composer_pictures.py`.
