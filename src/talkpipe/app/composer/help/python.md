# Using a workflow from Python

A workflow built here is a ChatterLang script, and any Python program can
compile and call it.

```python
from talkpipe.chatterlang import compile

double = compile('| cast[cast_type="int"] | scale[multiplier=2]').as_function(
    single_in=True, single_out=True
)
print(double("21"))   # 42
```

- **`compile(script)`** returns the pipeline.
- **`.as_function()`** makes it an ordinary function. Pipelines work on
  streams, so by default the function takes a list of items and returns a
  list of results.
- **`single_in=True`**: the argument is one item, not a list of them.
- **`single_out=True`**: return the one result itself rather than a list of
  one. It raises if the pipeline produced any other number.
- A script that starts with `INPUT FROM` brings its own input: call the
  function with no argument.

The **Export** tab writes this for the open workflow, as a script, as Python
or as a function with these two switches chosen.

## Without Python

- `chatterlang_script --script workflow.script` runs a script.
- `chatterlang_script --stdin --script '| ...'` feeds it standard input, one
  line per item.
- `chatterlang_serve --script workflow.script` serves it as a web form and a
  JSON endpoint, as the Serve button does.

## Installing

`pip install talkpipe` is the library. Extras add what you use:
`talkpipe[ollama]`, `talkpipe[openai]`, `talkpipe[anthropic]`,
`talkpipe[composer]` for this application, `talkpipe[all]` for everything,
and `talkpipe[libraries]` for everything but this application.
