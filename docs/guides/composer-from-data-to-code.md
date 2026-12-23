# From a table to something you use

The Composer is where you work an analysis out. This page follows one from a
file off a testing machine to a function in someone's program, in four moves:
open the data, build and look, keep what works, take it with you. The first
example on the Composer's empty canvas is close to it: its table is open
already, and its steps have other settings, so its numbers differ from the
ones here.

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

## When a step asks a language model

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
