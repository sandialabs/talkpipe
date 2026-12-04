# The window

**Components** (left) lists every source and segment your TalkPipe install
has, plus *Flow* (Variable, Fork, Loop). Type in Search to narrow it. Click
one to read about it in the pane underneath; drag it to the canvas, or
double-click it to add it after the selected step.

**Canvas** (centre) is the workflow. Each box is a step, each line a link.
The buttons in its bottom right corner are **Tidy** (lay the steps out),
**−** and **+** (zoom) and **Fit** (show everything).

**Selected step** (right) shows what the selected step receives and emits and
a form for its parameters. Hover over a parameter to read what it is for.
Plugin panels such as **Recipes** and **Export** are tabs beside it; clicking
a step brings Selected step back to the front.

**Workflow** (bottom) has three tabs: the **Script** the canvas stands for,
the **Problems** found in it (click one to go to the step), and the
**Output** of a run.

## The colours in the component list

Select a step and every segment is marked for the position after it:

- **Green, bold**: made for this. It asks for what the selected step emits.
- **Pale green**: takes anything, so it fits here too.
- **Amber**: may fit. A plain string may be the path a reader wants:
  `cast[cast_type="path"]` before it says so.
- **Grey**: cannot tell. One of the two does not declare its types.
- **Red, struck through**: does not fit.

Nothing is blocked. A link the types say is wrong is drawn red and listed
under Problems, but you can still make it and run it.

A step with a red ✕ on its corner has a required parameter still to set;
the step names it.

Panels can be closed, moved and floated. The **View** menu brings them back.
