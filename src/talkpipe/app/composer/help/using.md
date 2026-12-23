# Taking it with you

The composer is where you work a workflow out, not where it lives. What you
take is the workflow itself, as code for your own application.
**Export…** (Ctrl+E) opens the **Export** tab, beside Selected step. Choose a
form, then **Copy** or **Save…**. *How to use it* shows the lines that run it.

| Form | For |
|---|---|
| ChatterLang script | anything that has talkpipe |
| Python function | your program or notebook: call `run` |
| Python (pipe API) | reading and changing it as Python |
| Shell command | a terminal or a scheduler |
| Compose service | a container |
| Python module (folder) | your program with the next file or DataFrame, or a colleague without code |

Only want the items of a run? **Save as CSV…** is above them, on the Items tab.

After a good run a bar suggests exporting. Untick *Show this next time* to
stop it; *Edit ▸ Settings ▸ Composer* brings it back.

More on calling it: [Using a workflow from Python](topic:python).

## The folder

It holds the workflow as an ordinary function, which takes a file name, a list of
items or a pandas DataFrame. Leave out the steps you do not want, and tick what
may be different the next time.

<!-- doc-example: skip -->
```python
from strong_mean import strong_mean

items = strong_mean("friday.csv", limit=950)
```

It also has a small window to double-click: choose a file, press Run, save the
table. **Make a .zip to send** leaves your data out; *Open data ▸ A step someone
sent me* opens it. **Try the copy** runs every step again outside the
composer and compares the items.

## Changing it later

What you export is a copy. After a change, export again. The folder keeps
its name and settings, and asks first if you edited it. **Save** keeps the
drawing.
