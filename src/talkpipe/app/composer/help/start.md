# Start here

The composer builds TalkPipe workflows by drag and drop. A workflow is a
**pipeline**: a *source* produces items, and each *segment* after it changes
them, one item at a time. The composer writes the script for you and shows it
at the bottom of the window.

## A first pipeline, in a minute

1. In **Components** (left), open *Sources* and drag **echo** onto the canvas.
2. In **Selected step** (right), type `hello,world` into **data**.
3. Double-click **print** under *Segments*. It is added after echo.
4. Press **Run** (F5). The Output tab shows `hello` and `world`.

Nothing here needs a language model, and neither do the first recipes in
the **Recipes** tab on the right: add one and press Run. For a workflow that
does use a model, add *Ask a model*; if it complains about a model, see
[Models and settings](topic:models).

## What to read next

- Five minutes: [The window](topic:window), then
  [Building a workflow](topic:building).
- New to TalkPipe itself: [TalkPipe in brief](topic:talkpipe) and
  [Items and fields](topic:data).
- Looking for a component: [Components worth knowing](topic:components).
- Taking the result elsewhere: [Using a workflow from Python](topic:python).

Two things explain themselves as you go: click any component in the list to
read what it does before using it, and hover over a parameter in the
Selected step panel to read what it is for.
