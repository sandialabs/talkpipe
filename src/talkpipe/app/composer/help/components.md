# Components worth knowing

There are about a hundred. These are the ones most workflows are made of.
Click any of them in the component list for its parameters.

## Where items come from

- **echo**: the text you give it, split at commas. The usual way to start.
- **prompt**: lines typed while the workflow runs. For chat.
- **listFiles** then **readFile**: file names from a pattern, then their
  text (plain text, Markdown, PDF, Word).
- **rss**, **readEmail**: new entries of a feed, new mail.
- **downloadURL** then **htmlToText**: a web page as text.
- **readJsonl**, **readcsv**: records from a file.

## Language models

- **llmPrompt**: send each item to a model, get the reply. Set
  `system_prompt` to say what to do with it.
- **llmScore**: a score and an explanation for each item.
- **llmBinaryAnswer**: yes or no, with an explanation.
- **llmExtractTerms**: key terms from text.

## Search and RAG

- **makeVectorDatabase**: embed items and store them in an index.
- **ragToText**: answer a question from that index.
- **llmEmbed**, **addToLanceDB**, **searchLanceDB**: the same in separate
  steps, when you need to change one of them.

## Shaping items

- **toDict**, **setAs**, **extractProperty**: wrap an item in a dictionary,
  add fields, take one out.
- **fillTemplate**, **concat**, **formatItem**: build text from fields.
- **cast**, **lambda**: convert a type, or apply a
  [Python expression](topic:expressions).

## Choosing and collecting

- **firstN**, **everyN**: the first few, or a sample.
- **gt**, **isIn** and their relatives: keep items by a field's value.
- **toList**: gather everything into one list.

## Seeing and saving

- **print**: show each item and pass it on. **diagPrint** shows its type and
  fields as well.
- **writeString**, **dumpsJsonl**: write to a file, turn items into JSON
  lines.
