# From a table to something you use

The Composer is where you work an analysis out. Your application, a scheduler
or a colleague's computer is where it runs. This page explains the way from one
to the other, then follows an example through it in pictures. Why work this way
at all is argued in [Why TalkPipe](../why-talkpipe.md).

## The workflow at a glance

```mermaid
flowchart LR
    O["<b>1. Open</b><br/>your data"] --> B["<b>2. Build and look</b><br/>add a step, Run,<br/>read the items"]
    B -- "not right yet" --> B
    B --> K["<b>3. Keep</b><br/>steps you would<br/>want again"]
    B --> E["<b>4. Export</b><br/>the workflow<br/>as code"]
    K --> E
    K -. "My steps" .-> B
    E --> U["<b>Use it</b><br/>outside the Composer"]
    U -. "something to change" .-> B
```

| | What you do | You are done when | What you have |
|---|---|---|---|
| **1. Open** | Choose a table, documents or text | The items look like your data | The first card on the canvas |
| **2. Build and look** | Add one step, press **Run**, read the items before and after it; repeat | The items after the last step answer your question | A workflow, and the items of its last run |
| **3. Keep** (when it is worth it) | Name a few steps that work together, and say what may differ next time | You would trust it on the next file | A step of your own: one Python file |
| **4. Export** | Choose the form your application needs | It runs outside the Composer | The workflow as code |

Three things to know before you start:

- **Nothing runs until you press Run.** Steps can write files, send requests or
  cost money, so the Composer does not try them out by itself.
- **Add one step at a time.** With one new step per run you always know which
  one changed the items.
- **Three things can be saved, and they differ.** *Save* keeps the drawing
  (`.tpflow`), to open here again. *Export…* gives the workflow as code, to use
  elsewhere. *Save as CSV…*, above the items, keeps the items of the last run.

The example below takes a file off a testing machine to a function in
someone's program. The first example on the Composer's empty canvas is close to
it: its table is open already, and its steps have other settings, so its numbers
differ from the ones here.

```bash
chatterlang_composer
```

## 1. Open your data

![The empty canvas asks "What do you have?" and offers a table, documents, text to paste, lines typed while it runs, something someone sent, and two examples.](images/composer-1-start.png)

The canvas asks what you have. A table is shown the way it was read, before
anything is done to it; no step runs until you press **Run**. This one has four lines from the machine above the
column names, which the Composer noticed; if it guesses wrong, click the right
line. Each row becomes an **item** and each column a **field** of it, the words
used from here on.

![The window "Open a table": the first lines of the file with line 5 marked as the column names, and the table it gives.](images/composer-2-table.png)

## 2. Build, and look at the items

Choose a step by what it does and fill in the form; it offers your own
fields. Run, then click a step to see the items before and after it.

![Three cards: Open a table, Keep items where, Average by group, each with the number of items that left it, and the items of the selected step below.](images/composer-3-rows.png)

Look at the items rather than at the drawing. A wrong step shows there: too
few items, a field that is not what you thought. Steps for tables stop when
they would have to guess, so a word among numbers ends the run instead of
bending the average.

## 3. Keep what works as one step

The second file is the reason to do this. Without it you set the same steps up
again and check them again.

![The window "Keep as a step": a name, a sentence, and the settings with one ticked as different the next time.](images/composer-4-keep.png)

Say what it is called, what it does, and what may be different next time. The
steps fold into one card, and it is in **My steps** from then on.

What you have is a small Python file, and that is what makes it worth keeping:

- **You** open it again as a drawing, change it, and each analysis in the
  Composer that uses it is corrected. So are scripts and functions you exported:
  they load it from your steps folder. An exported folder has its own copy and
  stays as it was until you export it again.
- **A colleague** gets a step that has been checked, by name.
- **Your own code** imports it.
- **An AI assistant** finds it with its description and settings. Building
  from steps that work leaves an assistant fewer ways to go wrong than writing
  the analysis afresh, and leaves you something you can read:

<!-- doc-example: skip -->
```python
import strong_specimens  # the file in your steps folder
from talkpipe import catalog

found = catalog.can_follow('INPUT FROM readTable[path="friday.csv"]')
print([c.name for c in found if c.name == "strong_specimens"])
```

## 4. Take it with you

The Composer is where you work the workflow out; your application is where it
runs. **Export…** opens the **Export** tab: the workflow as code, in the form your
application needs. **How to use it** shows the lines that load and run it.

![The Export tab beside the canvas: six forms to choose from, the ChatterLang script of the workflow, Copy and Save, and a second view with the lines that use it.](images/composer-5-use.png)

What you export is the workflow, not the items of the run you just looked at
(those are saved from the **Items** tab). The script is a few lines of text that any
program with talkpipe can run:

<!-- doc-example: skip -->
```python
from pathlib import Path
from talkpipe.chatterlang import compile as compile_

pipeline = compile_(Path("strong_mean.script").read_text(encoding="utf-8"))
items = list(pipeline())
```

If the workflow uses a step of your own, the script needs its file as well:
**How to use it** has the line that loads it.

Or choose **Python function** and import `run`, or **Python (pipe API)** to go on
building in Python.

**Python module** packs the workflow as a Python module with typed
settings, for a colleague or for other data. It takes a file name, a list of items or a
pandas DataFrame:

<!-- doc-example: skip -->
```python
import pandas as pd
from strong_mean import strong_mean

table = pd.DataFrame(strong_mean(pd.read_csv("friday.csv")))
```

**If it is the whole answer**, talkpipe runs it: the folder's small window to
choose a file and save the table, a command for a scheduler, or a web page when
it takes what someone types.

## 5. Come back when something changes

What you exported is a copy, so the application keeps working while you change
the workflow. When it gets a case wrong, or the data changes:

1. Open the drawing (**File ▸ Open**), or paste the script (**Paste Script**).
2. Open the data that went wrong, run, and look for the first step whose items
   are not what you expect.
3. Change that step and run again. If it is one of your own, double-click its
   card to see inside. Saving asks whether to update it for every analysis that
   uses it or to keep both versions.
4. **Export…** again, to the same place. The code that calls it stays as it is,
   unless you change what goes in, what comes out or the settings.

## When a step asks a language model

The way is the same, with one thing added: how often the model is right has to be
measured.

The second example has a model sort support messages into groups that a person
has already sorted. Its last step, **Compare with known answers**, counts how
often the two agree:

![Three cards: Open a table, Sort into my groups, Compare with known answers, and the result: how many of 40 are right, and how many always giving the most common answer would get.](images/composer-6-compare.png)

Without known answers a model's results look equally good whether they are
right or not, so label a few dozen items by hand first, and let the model's
step read only the text. Change the instructions, run again, and compare; keep
a few labelled items aside for a last check, since instructions tuned on the
same items flatter the result. Set `show` to `wrong` to see the items it got
wrong. It is a step like any other, so it also works in a script or in a program.

## Next

- Every detail: [ChatterLang Composer](../api-reference/chatterlang-composer.md)
- Why it works this way: [The design of the Composer](../architecture/composer-design.md)
- Writing steps in code: [Extending TalkPipe](../architecture/extending-talkpipe.md)
