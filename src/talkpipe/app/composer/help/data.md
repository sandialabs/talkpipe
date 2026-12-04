# Items and fields

Most problems in a first workflow are a step reading the wrong part of an
item. Two parameters, shared by most segments, control that.

## field: what the step reads

Many items have parts. `readFile` emits a document with `content`, `source`
and more; a dictionary has keys. **`field`** says which part a step works
on:

- `field="content"` reads that field.
- `field="rating.score"` follows a path into nested parts.
- Empty, or `_`, means the whole item.

## set_as: where the result goes

Without `set_as`, a step emits **its result alone** and the rest of the item
is gone. With `set_as="summary"`, it stores the result in that field of the
incoming item and passes the **whole item** on:

```
| toDict[field_list="_:text"]
| llmPrompt[field="text", set_as="reply"]
```

emits `{"text": ..., "reply": ...}`. `set_as` needs an item that can hold
fields. A plain string cannot, which is why the example wraps it with
`toDict` first (`_:text` means "the whole item, stored as text").

## What the composer does for you

Components declare what they need and what they emit. The composer uses that
to colour the component list, to outline in red a step that cannot work with
what it receives, and to fill in `field` when you attach or link a segment:
the main text for a model, the field that is a file path for a file reader.

Each step on the canvas shows what it emits. The Selected step panel shows
the fields, and which are **content** (the text or data itself) and which
are **metadata** (where it came from, when).

When in doubt, put a `print` step after the one you are unsure about and run
it: you see the items exactly as the next step receives them.
