# The window

**Components** (left) lists every source and segment your TalkPipe install
has, plus *Flow* (Variable, Fork, Loop). Search narrows it. Click one to
read about it underneath; drag it to the canvas, or double-click to add it.

**Canvas** (centre) is the workflow: a box per step, a line per link.
Bottom right: **Tidy** (lay the steps out), **−** and **+** (zoom), **Fit**.

**Selected step** (right) shows what the selected step receives and emits and
a form for its parameters. Hover over a parameter to read what it is for.
Plugin panels such as **Recipes** and **Export** are tabs beside it; clicking
a step brings Selected step back to the front.

**Workflow** (bottom) has three tabs: the **Script** the canvas stands for,
the **Problems** found in it (click one to go to the step), and the
**Output** of a run.

## The colours in the component list

Every segment is marked for the position after the selected step (the last
step, when none is selected). These marks are the type check.

- **Green, bold**: made for what the selected step emits. `print`, `diagPrint` and
  `firstN` always are.
- **Pale green**: takes anything, so it fits here too.
- **Amber**: may fit. A plain string may be the path a reader wants:
  `cast[cast_type="path"]` before it says so.
- **Grey**: cannot tell: undeclared types, or types that wait on a
  parameter (`cast` before its `cast_type`).
- **Red, struck through**: does not fit.

Nothing is blocked: a link the types say is wrong is drawn red and listed
under Problems, but still runs.

**What can come before** turns the list round: it marks what emits the
items the selected segment needs, and a double click puts one in front.

A step with a red ! on its corner has a required parameter still to set;
the step names it.

Panels can be closed, moved and floated. The **View** menu brings them back.
