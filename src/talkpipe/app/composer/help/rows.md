# Rows and checking

Each run keeps the rows at every step. Click a step and look at **Rows**
under the canvas. A row is an *item* and a column is a *field* in the
steps' settings and messages.

- **Before** is what the step was given, **After** what it passed on. The
  card shows how many rows left it.
- Rows shown as *from before the last change* are older than the settings.
  Run again to renew them.
- **Run from This Step** (F8) starts with the rows already there, so a slow
  step before it is not repeated.
- **Try 20 Rows** (beside Run) uses twenty rows picked from the whole table,
  the same ones each time. Good for trying out a prompt.

## Is a model right?

A model gives an answer for every row, right or wrong. If some rows have an
answer you already know:

1. Open **Check** and choose the column with the right answer, and the one
   to check.
2. Read the result: *29 of 40 right. Always answering 'bug' would get 12.*
   The second number is what guessing earns. Rows with no known answer are
   not counted, and it says how many. Other columns that answer the same
   question are counted on the same rows.
3. The rows it got wrong are listed underneath. Change the instructions, run
   again, and the earlier counts stay for comparison.

The composer stops a run that would show a model the column with the right
answer.

If you improve the instructions on the same rows again and again, they come
to fit those rows. Hold some back for a last check.

## What stops a run

*Open a table*, *Keep rows where…* and *Average by group* stop rather than
guess: a field that is not there, a word among numbers. Empty cells are left
out and counted in a column of their own, `blanks`.
