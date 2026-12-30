# The Composer, step by step

This guide builds workflows in the ChatterLang Composer, click by click:

- [Part 1: Hello, world](#part-1-hello-world). Two steps, no language model, five
  minutes.
- [Part 2: Set up a model, and test it](#part-2-set-up-a-model-and-test-it). At the end
  you chat with the model from a workflow of three steps.
- [Part 3: Sort a folder of messages](#part-3-sort-a-folder-of-messages). A language
  model summarizes each message, sorts it into a group, and you get a table.

Along the way it points out how the Composer shows **what can come next**, so
you do not have to know the steps by heart.

For Part 1 you need Python 3.11 or newer, and TalkPipe 1.5 or later with the
`composer` extra (a download of a few hundred megabytes). If `pip` is not found or
refuses to install, [Installation](../installation.md) shows the way with uv.

```bash
pip install "talkpipe[composer]"
chatterlang_composer
```

> **Parts 2 and 3 also need a language model, which TalkPipe does not include.**
> Use either of these:
>
> - **Ollama**, which the guide uses. It is a separate application that runs models
>   on your own computer, and you install it yourself:
>   [what to install](#before-you-start-install-ollama).
> - **Another endpoint**: OpenAI or Anthropic with an API key, or an Ollama that
>   already runs on another computer. You then do not install Ollama here:
>   [what to set instead](#another-provider).

## Part 1: Hello, world

### 1. Start with an empty canvas

The Composer opens by asking what you have. For this part, click the link framed
in red:

![The Composer as it opens, asking "What do you have?" with a button for each kind of data and two examples. Under them, "Start with an empty canvas" is framed in red.](images/composer-steps-0-start.png)

You now have an empty canvas with a panel on each side and one underneath:

![The Composer with an empty canvas: Components on the left, the canvas in the middle, Selected step on the right, and the Workflow tabs underneath. The Recipes tab at the bottom right is framed in red.](images/composer-steps-1-empty.png)

| Where | What it is for |
|---|---|
| **Components** (left) | The steps you can add, grouped by what they do |
| **Canvas** (middle) | Your workflow |
| **Selected step** (right) | The settings of the step you clicked |
| **Workflow** (bottom) | The items of the last run, the script, problems and output |
| **Recipes** (tab at the bottom right, framed in red) | Ready-made workflows to start from |

**Recipes** is worth a look when you would rather change something that works than
start from nothing. Click a recipe to read what it does and see its script; **Add to
workflow** puts it on the canvas. The first ones need no model. For now just look:
this guide builds its workflows by hand. If you did add one, **File ▸ New** gives
you an empty canvas again.

### 2. Add something to start from

Under **Start with**, double-click **Fixed values**. A card appears, and its
settings open on the right. The red mark on the card says that a required setting is
missing. Type `Hello,world` into **data**, and it goes away.

![One card, Fixed values, with data set to Hello,world. The component list now says "After Fixed values: double-click a step to add it."](images/composer-steps-2-echo.png)

The component list has changed already. It says **After Fixed values**, and each
step has a coloured dot: this is the Composer telling you what can follow. Part 3
makes use of it.

### 3. Add a step and run

Type `print` into the search box above the list and double-click **Print**. It is
linked to the first card for you. Clear the search box, or the list keeps showing
only what matches. Press **▶ Run** (F5) and open the **Output** tab.

![Two linked cards, Fixed values and Print, each marked "2 items". The Output tab shows Hello and world on two lines.](images/composer-steps-3-run.png)

That is a complete workflow. `Hello` and `world` are on two lines because
**Fixed values** splits its text at commas, so two **items** went through, one
after the other. The cards count them. The green bar above the canvas suggests what
you could do with a workflow that works; ignore it for now.

Two more places to look:

- **Items** shows the items *Before* and *After* the card you click. It works for
  every step, so you rarely need **Print** in the Composer.
- **Script** shows the same workflow as ChatterLang text:

  ```
  INPUT FROM echo[data="Hello,world"]
  | print
  ```

## Part 2: Set up a model, and test it

A step that asks a language model needs to know two things: the **source** (the
provider, such as `ollama`) and the **model** (such as `llama3.2`). Set them once
and every step uses them.

### Before you start: install Ollama

Skip this if you use [another endpoint](#another-provider).

This guide uses [Ollama](https://ollama.com/download), which runs models on your
own computer. Ollama is a separate application: **installing TalkPipe does not
install it.** You need two things:

1. **Ollama itself.** Download it from
   [ollama.com/download](https://ollama.com/download), install it and start it.
2. **A model.** Ollama comes without one. This downloads `llama3.2`:

   ```bash
   ollama pull llama3.2
   ```

The Composer can stay open meanwhile. It already has what it needs to talk to
Ollama.

### 1. Enter the model and its source

Open **Edit ▸ Settings…** (on a Mac, the application menu). On the **TalkPipe
configuration** page, do this for each row below: click the setting in the list, click
the **Value** box *under* the list, enter the value there, and press **Save to file**.

| Setting | Value |
|---|---|
| `default_model_source` | `ollama` |
| `default_model_name` | `llama3.2` |
| `OLLAMA_SERVER_URL` | Leave it empty when Ollama runs on this computer. Otherwise its address, for example `http://<server>:11434` |

![The Settings window: default_model_source is ollama, default_model_name is llama3.2, each marked "(file)". The Value box and the Save to file button are under the list.](images/composer-steps-4-settings.png)

The **In effect** column shows each value and where it comes from. **Save to
file** keeps it in `~/.talkpipe.toml`, which scripts outside the Composer read
too. **Set for this session** lasts until you close the Composer. Close the window
with **OK**.

### 2. Build the smallest workflow that asks the model

Try the model on its own before you build on it:

1. Choose **Open data ▸ Text…**, type `Say hello in five words.` and press **Use
   this text**. It opens in a tab of its own, so your first workflow stays as it is.
2. In the component list, scroll down to **Ask a language model** and double-click
   **Ask a model**. This is `llmPrompt`, the name it has in scripts.

![Fixed values linked to Ask a model, which has a yellow caution sign on its corner. On the right, source shows "ollama (from settings)" and model "llama3.2 (from settings)".](images/composer-steps-5-untested.png)

On the right, **source** and **model** are empty and show *(from settings)* in
grey, so there is nothing to fill in. To use another model for one step only,
type its name there or choose it with **▾**.

### 3. Test the step

The **yellow sign** on the card means: everything is set, but nobody has asked the
model yet. Click the sign, or press **F7**. The Composer checks whether the model
answers, without running the workflow.

| On the card | Meaning |
|---|---|
| Yellow caution sign | Not tested yet |
| Green tick | The model answered |
| Red exclamation mark | The test failed, or a required setting is missing: see **Problems** |

To see what a failure looks like, type a model you do not have, such as `llama9`,
into **model**, test again and open the **Problems** tab:

![The card has a red mark, and the Problems tab says that model llama9 is not available on the Ollama server and to run "ollama pull llama9".](images/composer-steps-6-failed.png)

**Problems** says what is wrong and, here, how to fix it. A wrong address or a
missing key is reported in the same place. Clear **model** to go back to your
settings and test once more.

### 4. Run it

With a green tick on the card, press **▶ Run**. The **Items** tab shows the reply:

![Ask a model with a green tick. The Items tab shows one item, a short greeting.](images/composer-steps-7-passed.png)

Your reply will be worded differently. What matters is that there is one: the
model works, so from here on any trouble is in the workflow.

### 5. Talk to the model

So far the question was fixed. Change where the text comes from, and you can type to
the model while the workflow runs:

1. Right-click **Fixed values** and choose **Replace with ▸ Type lines while it runs**.
   The rest of the workflow stays as it is.

   ![The right-click menu of Fixed values, open at "Replace with". In the list beside it, "Type lines while it runs" is framed in red.](images/composer-steps-7-chat-replace.png)

2. Click **Ask a model** and set **multi_turn** to `True`. The Composer had set it to
   `False`, which is right for separate items: the model forgets each one before the
   next. In a conversation it should remember.
3. With **Ask a model** still selected, double-click **Print** in the component list,
   under **Show and save**. The replies appear while the workflow runs only if a step
   prints them.
4. Press **▶ Run**. The **Output** tab opens with a line to type in underneath.

Type `My name is Maria and I grow tomatoes. Reply in one sentence.`, press **Enter**,
and wait for the reply. Then ask something that depends on it: `What do I grow?`

![Three cards: Type lines while it runs, Ask a model, Print. The Output tab shows a conversation: a line saying "My name is Maria and I grow tomatoes", the reply, the question "What do I grow?" and a reply that mentions tomatoes. Under it are a box to type in, Send and End input.](images/composer-steps-7-chat.png)

The model knows the answer because it remembers the line before.

The workflow runs until you press **End input**, so do that before you go on. To see
the difference, set **multi_turn** back to `False`, run again and type the same two
lines: now it cannot know.

### Another provider

**An Ollama on another computer.** There is nothing to install here. Follow
[step 1](#1-enter-the-model-and-its-source) with all three settings, then go on with
[step 2](#2-build-the-smallest-workflow-that-asks-the-model). On the other computer,
the model has to be pulled, and Ollama has to accept connections from the network,
which it does not do unless it is set up to (`OLLAMA_HOST` in Ollama's own
documentation).

**OpenAI or Anthropic.**

1. Close the Composer, install the provider's extra, and start the Composer again:

   ```bash
   pip install "talkpipe[composer,openai]"      # or
   pip install "talkpipe[composer,anthropic]"
   ```

2. Follow [step 1](#1-enter-the-model-and-its-source) with these values instead:

   | Setting | OpenAI | Anthropic |
   |---|---|---|
   | `default_model_source` | `openai` | `anthropic` |
   | `default_model_name` | a model of theirs, such as `gpt-4o-mini` | a model of theirs, such as `claude-haiku-4-5` |

3. In the same window, choose `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`, enter your key
   and press **Set for this session**. A key is never saved to the file, so you enter
   it again each time you start the Composer, unless it is set as an environment
   variable before you start it. A script you run outside the Composer always needs
   the environment variable.
4. Go on with [step 2](#2-build-the-smallest-workflow-that-asks-the-model).

The text your steps read is sent to that company. More in
[Model and source configuration](model-and-source-configuration.md).

## Part 3: Sort a folder of messages

Now something useful: a folder of messages, each summarized and marked as a
problem, a question or praise.

Make a folder called `notes` with these four text files:

| File | Text |
|---|---|
| `anna.txt` | The new release is great, but the export button does nothing on my laptop. I click it and no file appears. I need the report by Friday. |
| `ben.txt` | Is there a way to share a project with a colleague who does not have an account? I could not find it in the manual. |
| `carla.txt` | Just wanted to say thank you. Setting this up took ten minutes and the whole team is using it already. |
| `dmitri.txt` | Since yesterday I am logged out every few minutes and lose what I typed. It happens in two different browsers. |

### 1. Open the folder

Choose **Open data ▸ A Folder of Papers or Reports…**, pick `notes`, and press
**▶ Run**. The **Items** tab shows four items. Each has the **fields** `content`
(the text), `source`, `id` and `title`.

### 2. Let the Composer show what can come next

Click **⋯** beside the search box and tick **Explain the colours**. With the card
selected, scroll to **Ask a language model** and click **Ask a model** once:

![The component list after Open a folder of documents, with dots in different colours, a legend, and "Multiply by a number" struck through. The help under the list says that Ask a model is "Made for this" and suggests field="content".](images/composer-steps-8-next.png)

| Dot | Meaning |
|---|---|
| Dark green, bold | **Made for this**: it wants the kind of item you have |
| Pale green | **Takes anything**: works on any item |
| Amber | **May fit**: depends on what turns up in the items |
| Grey | **Cannot tell** |
| Hollow | A source: it starts a workflow, so it does not follow a step |
| Red, struck through | **Does not fit** |

The Composer works this out from what each step says it takes and gives. *Multiply
by a number* is struck out because a document is not a number.

The pane under the list explains the step before you add it: what it needs, what
it emits and, for this position, a suggestion: `field="content"`. Nobody has to
tell you that the text is in `content`.

The same **⋯** menu has two more helpers:

- **Hide what does not fit** shortens the list.
- **Mark what can come before the step** turns the question round, for when you
  know the step you want but not what should feed it. It is greyed out here,
  because the selected card is the first step and has nothing before it.

### 3. See what happens if you ignore it

You can skip this, but it is worth seeing once. Search for `list files` and
double-click **List files**, although it is struck through. Then open the
**Problems** tab:

![A red link from Open a folder of documents to List files, which says "does not fit what it receives". The panel on the right and the Problems tab say what it needs and what it receives.](images/composer-steps-9-misfit.png)

Nothing had to run to find this out. The link is red, and both the panel on the
right and **Problems** say why: it needs text and receives a document. The
Composer advises and does not forbid, so the step stays until you remove it.
Press **Delete**, clear the search box, and click the first card again.

### 4. Summarize each message

Double-click **Ask a model**. Look at the form: **field** already says `content`.
The Composer filled in its own suggestion, and set **multi_turn** to `False` so
that the model does not remember one message while reading the next. Fill in two
more:

| Setting | Value |
|---|---|
| `system_prompt` | `Summarize the message in one short sentence.` |
| `set_as` | `summary` |

**set_as** names a new field for the reply. Look at **Emits** near the top of the
panel while you type it: with `set_as` the item keeps all its fields and gains
`summary`. Without it, **Emits** says `str`: only the reply goes on, the document
is gone, and the list on the left changes to what can follow plain text.

Press **▶ Run** and open the **Items** tab:

![Ask a model selected, with field set to content and set_as to summary. The Items table has a new column, summary, in which the text for ben.txt begins "You can share a project with a colleague".](images/composer-steps-10-answered.png)

The new column is marked *(new)*. Now read it; double-click a cell to see all of its
text. Ben *asked* how to share a project,
and the model **answered him** instead of summarizing. The workflow ran without
an error, and it is still wrong. This is why you look at the items after every
step. (Models vary: yours may get this right the first time.)

### 5. Fix the step and run only that step

Change **system_prompt** to say what you mean:

```
State in one short sentence what the writer reports or wants. Do not answer the writer.
```

Press **Run from this step** above the items (F8). It uses the items already read
and runs from the selected step on, which saves time when earlier steps are slow.

![The same table after the change: each summary now says what the writer reports or wants, and Ben is no longer answered.](images/composer-steps-11-summary.png)

### 6. Sort the messages, and keep the fields you want

Look at the list again: under **Ask a language model**, **Sort into my groups** is
dark green. Double-click it. Its **field** is `content` already. Fill in:

| Setting | Value |
|---|---|
| `labels` | `problem,question,praise` |
| `instructions` | `problem: something does not work. question: asks how to do something. praise: only thanks.` |

It answers only with one of your labels, or with nothing when none applies, in a
new field called `label`. Press **▶ Run**.

Then, under **Choose items and fields**, double-click **Keep some fields**. The
**▾** beside **field_list** offers the fields your items have by now, `summary` and
`label` included. Tick them one at a time (the menu closes after each), or type
`title,label,summary`. Run again, and press **Fit** at the bottom right of the canvas to
see all four cards:

![Four cards: Open a folder of documents, Ask a model, Sort into my groups, Keep some fields. The Items table has title, label and summary: anna.txt problem, ben.txt question, carla.txt praise, dmitri.txt problem.](images/composer-steps-12-table.png)

Click each card in turn to see what it did to the items.

Four messages are enough to see that it works, not how often the model is right.
Before you rely on it, [compare it with known answers](composer-from-data-to-code.md#when-a-step-asks-a-language-model).

### 7. Take it with you

- **Save** keeps the drawing as a `.tpflow` file, to open here again.
- **Save as CSV…**, above the items, saves a table for a spreadsheet. It saves the
  items of the card you selected, so click the last one, **Keep some fields**, first.
- The **Script** tab has the workflow as text, and **Export…** offers it in more forms,
  such as a Python function.

![The Export tab with the choice of ChatterLang script, Python module, Python function, Python (pipe API), shell command and compose service. The Script tab shows the four lines of the workflow.](images/composer-steps-13-export.png)

The script is the whole workflow:

```
INPUT FROM readDocuments[path="notes"]
| llmPrompt[multi_turn=False, field="content", system_prompt="State in one short sentence what the writer reports or wants. Do not answer the writer.", set_as="summary"]
| classify[field="content", labels="problem,question,praise", instructions="problem: something does not work. question: asks how to do something. praise: only thanks."]
| toDict[field_list="title,label,summary"]
```

Yours has the full path of your folder. To run it without the Composer:

1. On the **Script** tab, press **Save…** and call the file `notes.script`.
2. In the same folder, make a file `sort_notes.py` with these lines:

   <!-- doc-example: skip -->
   ```python
   from pathlib import Path

   from talkpipe.chatterlang import compile as compile_

   pipeline = compile_(Path("notes.script").read_text(encoding="utf-8"))
   for item in pipeline():
       print(item["title"], item["label"], item["summary"], sep=" | ")
   ```

3. In a terminal, go to that folder and run it with the Python you installed TalkPipe
   into:

   ```bash
   python sort_notes.py
   ```

It asks the model from your settings. The files that **Export…** saves name the model
in the script itself, so they keep using that one when your settings change.

## When you do not know what to do next

| You are wondering | Look at |
|---|---|
| Which step can follow this one? | Click the card: in **Components**, dark green is made for it and pale green works on anything |
| What does a step do? | Click it once in **Components** and read the pane underneath |
| I know what I want, not what it is called | Type it into the search box in everyday words: `average`, `filter`, `csv` |
| What should feed this step? | **⋯ ▸ Mark what can come before the step** |
| Which field do I enter? | **▾** beside the setting, after a run |
| Does the model answer? | The sign on the card's corner; **F7** tests it |
| Why is something red? | The **Problems** tab; click a line to go to its step |
| Which step went wrong? | **Items**: the first card whose items are not what you expect |

## Next

- [From a table to something you use](composer-from-data-to-code.md): the way from
  data to code, including steps of your own
- [ChatterLang Composer](../api-reference/chatterlang-composer.md): every detail
- [Model and source configuration](model-and-source-configuration.md): all
  providers and settings
