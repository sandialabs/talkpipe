# Components of your own

A segment is a Python function that takes the items and yields results.

```python
from talkpipe import register_segment, segment


@register_segment("shout")
@segment()
def shout(items, suffix: str = "!"):
    """Upper-case each item."""
    for item in items:
        yield str(item).upper() + suffix
```

- `@segment()` makes the function a segment. Its other arguments become the
  step's parameters, with their types and defaults.
- `@register_segment("shout")` gives it a ChatterLang name:
  `| shout[suffix="?"]`.
- The docstring is what the component list and the parameter hints show, so
  write one.

A source is the same with `@source()` and `@register_source("name")`, and a
function that takes no items and yields them.

## Using it in the composer

Save the code in a `.py` file and **Attach…** it in the **Modules** panel
(beside Workflow), or let **New…** write one.

Edit the file in your own editor, save, and come back: the composer loads
it again. A file that stops loading is **out of sync**: its last good
components stay, but Run fails until it is fixed. The composer asks before
loading a module that came with a workflow.

Outside the composer the same file goes to
`chatterlang_script --load-module my_segments.py`.

A component that relies on an outside service can say how to test it with
`@declare_check`: the composer then shows the test mark on its steps. The
extending guide has an example.

A component can ask or show something with `ask` and `show` from
`talkpipe.pipe.interact`: a dialog and the Dashboard here, text in a
terminal. A parameter annotated `PathStr` or `UrlStr` gets the **…** button.
The extending guide has examples.

## Sharing it

To ship components in a package, declare them as `talkpipe.segments` and
`talkpipe.sources` entry points. They then appear wherever the package is
installed, with nothing to load by hand. Declaring input and output types
lets the composer mark where your component fits. Both are covered in the
extending guide: see [Where to read more](topic:more).
