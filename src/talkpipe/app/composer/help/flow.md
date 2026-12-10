# Forks, loops and variables

These three are part of the language itself. They are under **Flow** at the
top of the component list.

## Variable

A variable holds items under a name, written `@name`. Linked after a step it
stores what passes through and passes it on. As the first step of a pipeline
it emits what it holds. This is how one pipeline hands its items to a later
one.

## Fork

A fork sends each item down several branches at once. Every link out of a
fork starts a branch: select the fork and double-click a component for each.
To bring the branches back together, link the last step of each branch to
one common step.

Set the fork's **mode** to `round_robin` to deal items out one branch at a
time instead of sending each item to all of them.

## Loop

A loop is a frame drawn around pipelines. Those whose first step is inside
the frame run the number of times set in the Selected step panel. Drag the
frame's title to move it and its bottom right corner to resize it.

Items do not carry over from one pass to the next on their own. Use a
variable: read it at the start of the pipeline in the frame and store into
it at the end.

The recipes *Two branches side by side* and *Double in a loop* show a fork
and a loop with a variable; *Two prompts side by side* and *Refine in a
loop* do the same with a model.
