# Items and checking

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

A model gives an answer for every item, right or wrong. If some items have an
answer you already know:

1. Open **Check** and choose the field with the right answer, and the one
   to check.
2. Read the result: *29 of 40 right. Always answering 'bug' would get 12.*
   The second number is what guessing earns. Items with no known answer are
   not counted, and it says how many. Other fields that answer the same
   question are counted on the same items.
3. The items it got wrong are listed underneath. Change the instructions, run
   again, and the earlier counts stay for comparison.

The composer stops a run that would show a model the field with the right
answer.

Instructions improved again and again on the same items come to fit those
items. Hold some back for a last check.

## What stops a run

*Open a table*, *Keep items where…* and *Average by group* stop rather than
guess: a field that is not there, a word among numbers. Empty values are left
out and counted in a field of their own, `blanks`.
