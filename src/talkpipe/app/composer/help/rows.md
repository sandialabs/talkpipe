# Items at every step

Each run keeps the items at every step. Click a step and look at **Items**
under the canvas. From a table, each row becomes an item and each column a
field; from a folder, each document is an item.

- **Before** is what the step was given, **After** what it passed on. The
  card shows how many items left it.
- Items shown as *from before the last change* are older than the settings.
  Run again to renew them.
- **Run from This Step** (F8) starts with the items already there, so a slow
  step before it is not repeated.
- **Try 20 Items** (beside Run) uses twenty items picked from all of them,
  the same ones each time. Good for trying out a prompt.

## Is a model right?

A model gives an answer for every item, right or wrong. To see how good the
answers are, write the right one for a few dozen items yourself, in a field
of their own. After the model's step add **Compare with known answers**
(`compareAnswers`): `answer` is your field, `given` the model's.

It counts how many agree, and how many you would get by always giving the
most common answer. The second is what guessing earns. The example *Sort
support tickets* ends with this step. Make sure the model's step reads only
the text, not the field with your answers.

## What stops a run

*Open a table*, *Keep items where…* and *Average by group* stop rather than
guess: a field that is not there, a word among numbers. Empty values are left
out and counted in a field of their own, `blanks`.
