# Why TalkPipe

*The case for working an AI analysis out in a place of its own, from parts you
can use again, and handing it to your application as it is.*

## The short version

The part of an application that uses a language model is different from the
rest. You cannot decide in advance what will work. You find out by trying:
another prompt, another order of steps, another cut-off, and a look at what
comes out.

That calls for software that does three things:

1. **It gives the trying a place**, where an attempt takes seconds and you see
   what happened at every step.
2. **It keeps what worked as a part**, so that the next analysis, a colleague
   or an AI agent starts from it instead of from nothing.
3. **It hands over the thing itself**, not a description that someone has to
   program again.

TalkPipe is built for these three. Its components are the parts, ChatterLang
and the Pipe API join them, and the
[Composer](api-reference/chatterlang-composer.md) is the place to try things.

```mermaid
flowchart LR
    T["<b>Work it out</b><br/>your data, a few steps,<br/>the items at each one"] --> K["<b>Keep a part</b><br/>steps that work become<br/>one step with a name"] --> H["<b>Hand it over</b><br/>the same workflow,<br/>as code"] --> A["<b>Your application</b><br/>calls a function"]
    K -. "used in the next analysis" .-> T
    A -. "a case it gets wrong" .-> T
```

## AI features are found, not specified

With an ordinary feature you know the right answer before you start. The tax
is 8%, so you write the code, and a test says whether it is right.

Now take "show us the messages that report a problem". What counts as a
problem? Is a list of words enough, or does it take a model? Which model, and
told what? Nobody can answer from a chair. You answer by running it on some
messages and reading what comes out.

| | An ordinary feature | An AI analysis |
|---|---|---|
| The right answer | Known at the start | Recognized when you see it |
| What decides the behavior | Code | Prompts, models, cut-offs, and the order of the steps |
| Most attempts | Are kept | Are thrown away |
| What you look at | Whether the tests pass | The items, at each step |
| Who can judge the result | The developer | Often someone who knows the subject and does not write code |

The quicker and clearer each attempt is, the better the result. That makes
*where you do the trying* a real decision.

## What the usual places cost

| Place | Good at | What it costs |
|---|---|---|
| **Inside the application** | Nothing to hand over | Every attempt means a restart and a hunt in the logs. The analysis ends up spread over the code, and nobody can see it whole. |
| **A notebook** | Quick to try, data at hand | The result is usually written again as application code, so what ships is not what you tested. |
| **A chat window** | The quickest way to try a prompt | It tests one prompt, not the steps around it. |
| **Code an AI assistant writes** | Fast, and needs no programming | Each analysis is new code. If you cannot read it, you cannot tell whether it is right, and the next one starts from nothing again. |
| **A hosted workflow tool** | Visual, many ready connections | The workflow usually runs on that tool's server, so your application depends on a service instead of a piece of code. |

Each lacks one of the three things above: a clear view of the steps, parts that
last, or a result you can take away as it stands.

## How TalkPipe meets the need

| What it takes | What TalkPipe does |
|---|---|
| **The whole analysis is one thing you can hold** | It is a short ChatterLang script: text you can read, compare, review and keep in version control. |
| **Seeing between the steps** | The Composer keeps the items before and after every step of a run. That the answer is wrong does not help much; that step two dropped the message does. |
| **Wrong does not look right** | Components declare what they take and give, so a step that cannot work where it stands is pointed out [before anything runs](architecture/types.md). The steps for tables stop at a word among numbers instead of bending an average. |
| **Knowing how good a model is** | `compareAnswers` is a step like any other. It counts how many answers agree with known ones, and how many you would get by always giving the most common answer. |
| **Parts that last** | Steps that work together become one step with a name, a sentence and typed settings: a small Python file, found like the built-in ones. |
| **Nothing is translated** | The step you try is the component that runs in your application, with the same settings. |
| **You can leave** | You take away a script or Python. Your application needs the `talkpipe` package, as it would any library, but not the Composer, a server or an account. |

You can have most of this without ever drawing anything: write the script or
the Python by hand. The Composer adds the view of your data and makes the rest
quick to reach.

## What it looks like

An application receives messages from its users, and we want to see the ones
that report a problem. The application's side is small:

<!-- doc-example: skip -->
```python
# app.py
from triage import triage

inbox = [
    "The app is slow today",
    "I love the new colours",
    "It crashes when I print",
    "I was charged twice this month",
]
print(triage(inbox))
```

`triage` is a function made of the workflow, which has a file of its own:

<!-- doc-example: skip -->
```python
# triage.py
from pathlib import Path
from talkpipe.chatterlang import compile

script = Path(__file__).with_name("triage.script").read_text(encoding="utf-8")
triage = compile(script).as_function(single_in=False, single_out=False)
```

**The first version is a rule**, in `triage.script`:

```
# Keep the messages that report a problem
| lambdaFilter[expression="'slow' in item or 'crashes' in item"]
```

```
['The app is slow today', 'It crashes when I print']
```

It needs no model, and the application can be built around it today. It also
misses the customer who was charged twice. You see that at once when the items
that went into the step stand beside those that came out.

**The second version asks a model:**

```
# Name the text, so that the label can travel with it
| toDict[field_list="_:message"]
# Ask a model which messages someone has to act on
| classify[field="message", labels="problem,other", instructions="A problem is anything that went wrong for the customer."]
# Keep those, and hand back the text alone
| keepWhere[field="label", value="problem"]
| lambda[expression="item['message']"]
```

```
['The app is slow today', 'It crashes when I print', 'I was charged twice this month']
```

**`app.py` and `triage.py` did not change.** Only the script did. It does not
name a model either: which one to use is
[configuration](guides/model-and-source-configuration.md), so you can work with
a small model on your own machine and run with another.

**Then you find out how good it is.** Four messages prove nothing. The
Composer comes with forty support messages that a person has sorted into four
groups. In our runs a small model (`llama3.2`) agreed with the person on 29 or
30 of them. Always answering "bug" would have got 12. Those two numbers are what
you need to decide whether it is good enough, whether to change the
instructions, or whether to try a larger model.

## Parts you can use again

A script that works solves one problem. A part that works makes the next one
smaller. Suppose the average strength of the specimens that passed is something
you work out for every batch. Kept as a step, it is one line:

```
| strong_specimens[limit=950]
```

- **For you**, the next file takes a minute, with only what is different to fill
  in. A correction in one place reaches every analysis that loads the step.
- **For a colleague**, it is a checked step with a name, not a page of
  instructions.
- **For a developer**, it is a Python function with a docstring and typed
  parameters, to import, test and review.
- **For an AI agent**, it is a component that `talkpipe.catalog` lists with its
  description, its settings and where it fits. An agent that joins tested parts
  has less to get wrong than one that writes the analysis afresh, and what
  it built is a few lines that a person can read.

## Who gains

- **An expert without a programming background** can build the analysis, see
  whether each step is right, and hand it on without asking someone to write it
  again.
- **A software engineer** gets one function with a known input and output, and
  reviews a change to it as a few changed lines.
- **A skeptic about language models** gets a number to argue with, beside what
  guessing would score.

## Fair questions

**Is this not one more thing to learn?**
A small one: sources, segments and `|`. In the Composer you can start without
even that; it shows each step's real name beside its description, so the
language comes along. If you would rather stay in Python, the
[Pipe API](architecture/pipe-api.md) joins the same components as Python objects.

**Am I tied to TalkPipe afterwards?**
Your application needs the `talkpipe` package to run the workflow. It works
with models from
[several providers](guides/model-and-source-configuration.md), including ones on
your own machine.

**Does something drawn on a canvas hold up in real use?**
The canvas is a view. What runs is a TalkPipe pipeline, the same as one written
by hand: items stream through it, it can be tested like any function, and you
can [write your own steps](architecture/extending-talkpipe.md) in Python.

**Is looking at a few items the same as testing?**
No. It shows whether the idea works and where it breaks. Before you rely on it,
run the exported function over a larger set of cases with known answers, in your
ordinary test suite.

## When not to use it

- **It is a single model call.** With no steps before or after it, call the
  model.
- **The logic is mostly your application's own.** Transactions, permissions and
  screens belong in the application. Take over the part that turns inputs into
  judgements, not everything around it.
- **You mainly need to connect services to each other.** A tool with ready
  connections gets you there sooner.
- **You need every part to have years behind it.** The Composer, the type
  check and `talkpipe.catalog` were first released in 1.5.0. The library,
  ChatterLang and the Pipe API beneath them are older.

## Try it on one question

1. Choose one question about data you have, and collect some real inputs, one of
   them awkward.
2. Open them in the Composer, add a step, press **Run** and look at the items.
   Go on until they are right.
3. Keep the steps you would want again.
4. Export it, call it from your application, and keep the script in version
   control.

If the workflow then changes three times and your application does not, the
argument has made itself.

**Next:** [work through an example in pictures](guides/composer-from-data-to-code.md),
or [write your first pipeline by hand](quickstart.md).
