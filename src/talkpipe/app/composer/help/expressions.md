# Python expressions in a step

**lambda** computes a new value from each item and **lambdaFilter** keeps the
items for which the expression is true. Both take one Python expression, in
which the value is called `item`:

```
| lambda[expression="item * 2"]
| lambdaFilter[expression="item.endswith(('.txt', '.md'))"]
```

The second keeps the paths with one of several extensions: `endswith` and
`startswith` accept a tuple. Paths from **listFiles** are plain strings, not
`Path` objects, so `item.stat()` and `item.suffix` do not exist.

## What an expression can use

- `item`, and the keys of a dictionary item as variables.
- The item's own methods, attributes and indexing: `item.lower()`,
  `item.size`, `item["name"]`.
- Operators, `a if c else b`, comprehensions.
- These built-ins only: `abs`, `all`, `any`, `bool`, `dict`, `enumerate`,
  `filter`, `float`, `frozenset`, `int`, `isinstance`, `issubclass`, `len`,
  `list`, `map`, `max`, `min`, `ord`, `pow`, `range`, `repr`, `reversed`,
  `round`, `set`, `slice`, `sorted`, `str`, `sum`, `tuple`, `zip`.

## What it cannot use

- **Modules.** Nothing can be imported; `os`, `re`, `pathlib` and `math` are
  not defined. An expression cannot touch the file system: use a step, such
  as **fileInfo** for a file's size and date or **readFile** for its text.
- **Refused text.** An expression containing any of these is refused, in any
  letter case, even inside a longer name or a quoted string: `__`, `import`,
  `exec`, `eval`, `compile`, `open`, `file`, `input`, `reload`, `vars`,
  `locals`, `globals`, `dir`, `hasattr`, `getattr`, `setattr`, `delattr`,
  `classmethod`, `staticmethod`, `super`, `property`, `.mro`, `.subclasses`,
  `getitem`, `setitem`.

So a field called `filename` or `directory` cannot be named in an
expression. Put it in `field` and use `item`:

```
| lambda[field="filename", expression="item.upper()"]
```

More on `field` in [Items and fields](topic:data).
