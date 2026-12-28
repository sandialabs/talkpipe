# The window

**Components** (left) lists the steps by what they are for, *My steps* first.
Search in your own words. Click one to read about it; double-click to add it
after the selected step, or drag it.

**Canvas** (centre): a card per step, with its settings and the number of
items that left it. Bottom right: **Tidy**, zoom, **Fit** (a workflow wider
than the canvas is wrapped onto rows). Right-click a card
to run from it or replace it.

**Selected step** (right) is a form for the step's parameters, with **▾** to
choose a field or a value. **Recipes** and **Export** are tabs beside it.

**Workflow** (bottom): the **Items** at the selected step, the **Script** the
canvas stands for, the **Problems** found (click one to go to its step), and
the **Output** of a run.

## The colours in the component list

Every step is marked for the position after the selected step (the last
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

The **⋯** button beside the search lists what can come *before* the
selected step instead, and hides what does not fit.

A step with a red ! on its corner has a required parameter still to set;
the step names it.

The **View** menu brings back a closed panel.
