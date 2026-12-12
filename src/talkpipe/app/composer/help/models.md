# Models and settings

Steps that call a language model (`llmPrompt`, `llmScore`, `llmEmbed`,
`ragToText` and others) need to know **which model** and **which provider**.
Set `model` and `source` on the step, or set the defaults once and leave
them empty. A step's form shows what the settings give an empty field, as
"llama3.2 (from settings)". The **▾** beside either field lists providers
or models to choose from; typing a name still works.

## Setting the defaults

Open **Edit ▸ Settings** (on a Mac, the application menu). The *TalkPipe
configuration* page lists every setting with what it is for and values to
try. The ones that matter first:

- `default_model_source`: `ollama`, `openai` or `anthropic`
- `default_model_name`: for example `llama3.2`
- `default_embedding_model_source` and `default_embedding_model_name`, for
  search and RAG

*Save to file* writes `~/.talkpipe.toml`. *Set for this session*
lasts until the composer is closed.

## What each provider needs

- **Ollama**: Ollama running, and the model pulled (`ollama pull llama3.2`).
  If it runs on another machine, set `OLLAMA_SERVER_URL` in Settings.
- **OpenAI** and **Anthropic**: the provider's API key in the environment
  (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) before the composer starts, or
  set for this session in Settings.

Each provider is an install extra, for example
`pip install "talkpipe[ollama]"`.

## Is it set up right?

A model step has a yellow caution mark until it is tested. Click the mark
(or **Run ▸ Test All Steps**) to ask the provider whether the model answers:
a green tick, or a red mark with the reason under Problems.

## No model yet?

Set a step's `source` to `eliza` and its `model` to `Dr. Eliza`. It is a
scripted stand-in that needs nothing installed: use it to try a workflow's
shape, not to judge answers.

## Values of your own

Any key in the configuration can be used as a parameter value by writing
`$key`. Settings lists the keys the open workflow reads first, and marks the
ones nothing provides.
