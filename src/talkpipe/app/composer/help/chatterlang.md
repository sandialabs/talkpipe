# ChatterLang on one page

The Script tab always shows the ChatterLang for the canvas, so the composer
is also a way to learn it.

```
# A comment runs to the end of the line.
CONST n = 2;

INPUT FROM echo[data="1,2,3"]
| cast[cast_type="int"]
| firstN[n=n]
| @kept;

INPUT FROM @kept
| scale[multiplier=10]
| toList
| print
```

This prints `[10, 20]`.

- **`INPUT FROM source`** starts a pipeline. A pipeline that starts with `|`
  has no source: its input comes from whoever calls it.
- **`| segment`** adds a step. **`[name=value, ...]`** sets its parameters;
  leave them out to keep the defaults.
- **`;`** ends a statement. A new line does not, so a pipeline can span
  lines.
- **`@name`** is a variable: after a `|` it stores the items passing
  through, after `INPUT FROM` it emits them.
- **`$key`** as a parameter value reads the configuration
  (`~/.talkpipe.toml` or the environment variable `TALKPIPE_key`).
- **`CONST name = value`** names a value used in several places.
- **`fork(a | b, c)`** sends each item down every branch.
- **`LOOP 3 TIMES { ... }`** runs the pipelines inside it three times.

Values are strings in double or single quotes, numbers, `true` and
`false`; leave a parameter out to keep its default. A quote inside a string
is doubled (`"say ""hi"""`); there are no backslash escapes. Keywords are
capitals, and `LOOP` takes a number written in the script.

Run a script from a terminal with
`chatterlang_script --script 'INPUT FROM echo[data="hi"] | print'`, or give
it a file name instead of the text.
