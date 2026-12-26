# The design of the Composer

Why the [Composer](../api-reference/chatterlang-composer.md) works the way it
does, for people who will change it.

## Whom it is for

Three people were kept in mind, and their needs pull in different directions:

- a **software engineer** who builds analytic tools from modular code,
- a **materials scientist** who is expert in their field, has no background
  in software, and leans on AI assistants to build tools,
- a **data scientist** who is new to language models and doubts their value.

The three were played by AI agents working separately. Each did two jobs of
its own in the earlier version and wrote a report without seeing the others';
then they argued about a proposal until none had an objection left. They
stand in for users and do not replace them: try changes on real ones.

## What was wrong

All three met the same things first: an empty canvas, a list of about a
hundred components named for programmers, and a run that finished "without
printing anything". Beyond that they differed:

- **Engineer**: nothing on screen said what you would *end up with*; the
  export and the modules, which are the product, were behind other things.
- **Materials scientist**: got wrong numbers and was not told. Fields of a
  CSV were text, so 872 passed a filter for "greater than 1000".
- **Data scientist**: a model scored 40 of 40 because the composer had put the
  known answer in the prompt. The honest score was 29.

## The three ideas

### 1. The data leads

You start with your data, and see it at every step. The next thing to do is
visible because the last thing you did is: a table in front of you suggests
"keep the strong ones" in a way an empty canvas never does.

So: the empty canvas asks what you have; steps are grouped by purpose and
named by what they do; forms offer your fields; each run keeps the items at
every step.

**Wrong must not look right.** What is known to be wrong stops the run (text
compared with a number, a field that does not exist). What needs judgement is
said beside the items (empty values, a model that was given the known answers, a
score no better than guessing). The guards are in the steps, not in the
window, so they are still there after export.

### 2. A step you kept is a unit you can use again

A talkpipe pipeline is already made of units that recombine. The Composer
makes it cheap to add your own, at the moment it is worth it: after a run
that worked, it offers to export them, or to keep the steps as one.

- **For a person**, a kept step is checked once and used many times. The
  second file takes a minute, and a correction reaches every analysis.
- **For an agent**, it is a component with a name, a sentence, typed settings
  and example items, found through `talkpipe.catalog` like any other. An agent
  that assembles tested steps has less to get wrong than one that writes the
  analysis afresh each time, and what it did can be read.

One Python file is the whole of it. There is no second format that could
disagree with the code: the Composer reads the drawing back out of the file.

### 3. The Composer is a means to an end

The product is what leaves it, and that is the workflow as code, not the items
of a run. *Export…* opens a panel beside the canvas that always shows the
workflow in the form chosen, and the lines that put it to use:

- **Is it part of something larger?** Then it is a script, a Python function
  or pipe-API Python to build into that.
- **Is it the whole answer?** Then talkpipe runs it: a command, a container, a
  web page, or a folder with a small window for other files.

*Export…* first opened a window that made only the folder. That hid the other
forms, and read as saving a result. The folder is now one form among six. It can run
its copy in a process of its own and compare the items, and waits to be asked:
like Run, that may save, send or delete something.

A second visit by the same three kinds of person showed that saying so there is
too late: all of them understood what they would leave with only once the
export was open, and nothing on the way led to it. So it is said at the three
places they do look: the empty canvas lists what one ends up with, the bar
after a good run offers *Export…* first, and the script has its own *Copy* and
*Save…*. Exporting is also something one does twice. The drawing remembers the
name and the settings chosen for a folder, so the second export changes the same function
instead of making another, or one that lost a parameter.

## Where they disagreed

| Question | Views | Settled as |
|---|---|---|
| What to call it | data scientist: a kept step is a *piece*; the others: a *step* like any other | *step*, under *My steps* |
| Show the script and the code? | engineer and data scientist: it is why they trust the canvas; scientist: never make it my question | a tab beside the items |
| What a kept step is | engineer: one Python file; data scientist: a folder with the drawing, examples and scores | one Python file, with example items in it |
| Is checking answers part of this? | engineer: a second product; data scientist: belongs in front | a step, `compareAnswers`, and nothing in the window: it was a view beside the items first, which stood there for workflows with nothing to check, and stayed behind on export |
| How to state a score | data scientist: against a baseline; scientist: lost at that word | both counts: 29 of 40 right, 12 for always answering 'bug' |
| Correct a kept step for everyone? | engineer: yes, and say so; the others: not my old results without asking | ask, naming the analyses open here that use it |
| Which way out comes first | program, other files or a colleague, one each | all shown, under two questions: part of something, or the whole job |

## What they found in the result

The three then used what was built, and each found ways it could still
mislead. All are closed, and there is a test for each:

- **Engineer**: saving a kept step dropped comments written by hand; two
  exports in one program shared a version of a step; an exported analysis
  could not be opened again.
- **Materials scientist**: "1,012" was emptied as "not a number"; a file with
  one more line at the top did not work with the export; a step that failed to
  load stood in the way of its own correction.
- **Data scientist**: the score saved with a step could be that of another
  field. Scores are no longer saved with steps.

## Left for later

Scores for each label, plots, joining two
tables, forks and loops inside a kept step, dropping one
card on another to swap it.

## Where things are

| Module (`talkpipe.app.composer`) | What it does |
|---|---|
| `keep`, `pipe_form` | write a kept step, and read it back |
| `use` | write the analytic's folder |
| `watch`, `items` | keep and hand back the items at each step of a run |
| `purposes` | groups and finds steps by the category, title and words each [declares](extending-talkpipe.md#what-a-component-is-for) |
| `ui.workbench` | what ties a run, its items and the kept steps to the window |
| `ui.start`, `ui.items`, `ui.items_table`, `ui.keep`, `ui.using` | the start page, the items, and the two windows |

The steps for tables are in `talkpipe.pipe.tables` and `read_table`, and what runs an exported
function as a command or a window is in `talkpipe.app.items_app` and
`items_window`. Neither needs the Composer.
