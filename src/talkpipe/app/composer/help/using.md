# Taking it with you

The composer is where you work an analysis out, not where it lives. **Use
It…** (Ctrl+E) writes it to a folder as a Python file, with the steps of your
own that it needs. **Try the copy** runs it outside the composer and compares
the items. That runs every step again, also one that saves or sends.

Before saving, leave out the steps you do not want (a `print`, the file it
starts from), and tick what may be different the next time.

## Use it in something else

Most analyses are one part of something larger.

- **In your code**: an ordinary function. Give it a file name, a list of
  items or a pandas DataFrame; it returns a list of items.

  <!-- doc-example: skip -->
  ```python
  from strong_mean import strong_mean

  items = strong_mean("friday.csv", limit=950)
  ```

- **For a colleague**: a .zip with everything it needs and a page that says
  how to run it. Your data is not in it. *Open data ▸ A step someone sent
  me* opens it in their composer.

## It does the whole job

If the analysis is all there is to it, talkpipe runs it as it is.

- **On other files**: a small window. Choose a file, press Run, save the
  table. Double-click it in the folder.
- **Every day**: one command, for a scheduler or a script.
- **As a web page**: *Serve it*, for a workflow that takes what someone types.

The **Export** panel (View menu) has the other forms: the ChatterLang script,
Python, a shell command, a compose service. More on calling it from code:
[Using a workflow from Python](topic:python).

## Changing it later

The drawing and the copy are separate. Change the drawing, then *Use It…*
again to write the copy anew; it asks first if you edited the copy. **Save**
keeps the drawing, and the folder has one as well.
