# Building a workflow

## Adding and linking

- **Start** with a source dragged onto empty canvas.
- **Add after a step**: select the step, then double-click a component (or
  press Enter on it). Or drag the component onto the step.
- **Insert between** two steps: drop the component on the link between them.
- **Link by hand**: drag from the dot on a step's right edge to another step.
- **Remove**: select a step or a link and press Delete. Removing a step from
  the middle joins its neighbours.
- **Undo** is Ctrl+Z, and it covers moving steps too.

A step has one input and one output, so a new link replaces the old one.
The exception is a fork: see [Forks, loops and variables](topic:flow).

## Parameters

Select a step and fill in the form on the right. There is nothing to confirm:
the script follows each keystroke.

- An **empty field** keeps the component's default, shown in grey. Type
  `""` for an empty text value (echo's `delimiter=""`: do not split).
- **(required)** marks a parameter the step cannot run without.
- `$name` reads a configuration value, `@name` a variable. Anything else is
  taken as text, a number or true/false according to the parameter's type.
- The **⤢** button opens a large editor, for prompts and other long values.
- The **…** button, on a parameter that is a file's path or a web address,
  chooses a file or folder, or has the value asked each time you press Run.
  See [Running and serving](topic:running).
- When you attach a segment, the composer fills in `field` for you if the
  item has an obvious part to read (after `readFile`, `field="content"`).
  See [Items and fields](topic:data).

## Starting from a script

**Paste Script** (Ctrl+Shift+V) turns ChatterLang text into steps on the
canvas, replacing or adding to what is there. **File ▸ Import Script** does
the same from a file. Paste the script alone, without the
`chatterlang_script --script '...'` around it.
