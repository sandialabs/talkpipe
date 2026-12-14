# Several workflows at once

The window holds a workflow per **tab**, above the canvas. Each has its own
canvas, file, undo history, input and output; the rest of the window (the
component list, Selected step, Script, Problems, Output) shows the tab in
front.

- **File ▸ New** starts a workflow in a new tab. **File ▸ Open** opens each
  file you choose in a tab of its own; choose several to open them together.
- **File ▸ Open Recent** lists the files you opened or saved lately.
- The × on a tab, or **File ▸ Close Tab** (Ctrl+W), closes it. Drag tabs to
  reorder them.
- A tab is named after its file, with a * while it has unsaved changes.
  Double-click it (or **File ▸ Rename Tab**) to give the workflow a name of
  its own, saved with it.

## What is running

Each tab runs on its own: Run, Serve and Stop act on the tab in front, so
one workflow can be served while you run another.

- A running tab is marked **▶**, a served one **⇄**, and its name is green.
- The right-hand end of the status bar lists everything that is running,
  whichever tab is in front.
- Output shows the tab in front. A status message about another tab starts
  with that tab's name.
- Each tab has its own port; two tabs cannot serve on the same one.

## Projects

The open workflows and the project's module files are one **project**.
**File ▸ Save Project** saves both lists as a `.tpproject` file (save each
workflow first), with paths relative to its folder. Opening one replaces
what is open, asking before loading its modules. **File ▸ New
Project** starts empty.

A module works in every open workflow. It is the project's or *global*
(kept in Settings): see the **Modules** panel.

See also [Running and serving](topic:running) and
[Recipes, saving and export](topic:sharing).
