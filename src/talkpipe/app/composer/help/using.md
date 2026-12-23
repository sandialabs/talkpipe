# Taking it with you

The composer is where you work an analysis out, not where it lives.
**Export…** (Ctrl+E) writes it to a folder: a Python file, and the steps of
your own that it needs. **Try the copy** runs it outside the composer, every step
again, and compares the items.

First leave out the steps you do not want (a `print`, the file it starts
from), and tick what may be different the next time.

## Use it in something else

- **In your code**: copy the folder into your project, or beside your
  notebook. It has an ordinary function, which takes a file name, a list of
  items or a pandas DataFrame, and returns a list of items.

  <!-- doc-example: skip -->
  ```python
  from strong_mean import strong_mean

  items = strong_mean("friday.csv", limit=950)
  ```

- **For a colleague**: a .zip with your steps and a page that says how to run
  them, without your data. It needs Python and talkpipe. *Open data ▸ A step
  someone sent me* opens it in their composer.

## It does the whole job

Then talkpipe runs it as it is.

- **On other files**: a small window. Choose a file, press Run, save the
  table. Double-click it in the folder.
- **Every day**: one command, for a scheduler.
- **As a web page**: *Serve it*, for a workflow that takes what someone types.
- **As a script**: the workflow as text, also under the **Script** tab.

The **Code** panel (View menu) has more forms, such as a compose service. More
on calling it: [Using a workflow from Python](topic:python).

Only want the items? **Save as CSV…** is above them.

## Changing it later

The drawing and the copy are separate. Change the drawing, then *Export…*
again: it remembers the name and what you ticked, writes the copy anew, and
asks first if you edited it. **Save** keeps
the drawing.
