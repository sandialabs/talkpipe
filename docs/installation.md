# Installation

**Requirements:** Python 3.11 or newer (3.11 to 3.15 are the versions tested in CI). Check yours with `python3 --version` before installing.

> **Windows on ARM** (a Snapdragon PC, for example): use the Intel (x64) build of
> Python, which Windows runs in emulation. LanceDB, which TalkPipe needs, has no
> build for Windows on ARM, so an ARM Python cannot install it. With uv:
> `uv python install cpython-3.13-windows-x86_64`, then add
> `--python cpython-3.13-windows-x86_64` to `uv tool install`, `uv venv` or
> `uv sync`.

## Install

```bash
pip install talkpipe
```

That one package is the whole core: the ChatterLang language and the Pipe API, the built-in sources and segments, and the command-line applications — `chatterlang_script` to run a script, `chatterlang_serve` to put one behind a web form and API, `makevectordatabase` and `serverag` for document search and question answering (these two need an LLM provider), the `chatterlang_reference_browser` and `chatterlang_reference_generator` component references, and `talkpipe_plugins`. Everything in the README's "Try it in a minute" works with it.

LLM providers, in-process embeddings, PDF, image and Excel support, and the Composer are optional extras. To get all of them at once:

```bash
pip install "talkpipe[all]"
```

The Composer's desktop toolkit (Qt) is a few hundred megabytes. For a server, a container or an application built on TalkPipe, `talkpipe[libraries]` installs everything but the Composer.

Quote the brackets: in zsh an unquoted `[...]` is a glob. Each extra can also be installed on its own (`talkpipe[ollama]`, `talkpipe[composer]`, …).

> **The Composer, the type check and `talkpipe.catalog` need TalkPipe 1.5.0 or later,** as do the `composer` and `libraries` extras. On an older install, `pip install --upgrade "talkpipe[all]"` or `uv tool upgrade talkpipe` brings them in.

## Just trying it out? Install the commands with uv

If you want to play with TalkPipe from the command line without creating or activating a virtual environment, install it as a [uv](https://docs.astral.sh/uv/getting-started/installation/) tool. uv puts TalkPipe in an environment of its own and its commands on your `PATH`, so nothing touches your system Python or your projects, and one command removes it all again:

```bash
uv tool install "talkpipe[all]"   # talkpipe[libraries] for the commands without the Composer
```

Then every TalkPipe command works from any directory: `chatterlang_script`, `chatterlang_serve`, `chatterlang_composer` and the rest. `uv tool upgrade talkpipe` updates it and `uv tool uninstall talkpipe` removes it; if the commands are not found, `uv tool update-shell` adds uv's tool directory to your `PATH`. For a pre-release, add `--prerelease allow` to the install.

A tool install is for the commands. To `import talkpipe` in your own Python code or notebook, `pip install` it into that project's environment instead.

## Add an LLM

TalkPipe is provider-neutral: it works with Ollama (local or remote), OpenAI, and Anthropic for chat, and with Ollama, OpenAI, and model2vec (in-process, no server) for embeddings. `talkpipe[all]` (and the uv tool install above) includes all of them; otherwise install just the provider(s) you need:

```bash
pip install "talkpipe[openai]"    # OpenAI
pip install "talkpipe[ollama]"    # Ollama
pip install "talkpipe[anthropic]" # Anthropic Claude
pip install "talkpipe[model2vec]" # In-process static embeddings
```

What each provider needs before its examples run:

- **OpenAI / Anthropic:** an API key in the environment (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`). The providers' own SDKs read it; it does not go in `~/.talkpipe.toml`.
- **Ollama on this machine:** Ollama running (a separate application: https://ollama.com/download), with the model pulled (`ollama pull llama3.2`).
- **Ollama on another machine:** also set `TALKPIPE_OLLAMA_SERVER_URL`, e.g. `export TALKPIPE_OLLAMA_SERVER_URL="http://<ollama host ip>:11434"` (a bare host/IP with no scheme or port, like `"myollamahost"`, also works). The model must be pulled **on that server** — run `ollama pull llama3.2` there, or `OLLAMA_HOST=http://<ollama host ip>:11434 ollama pull llama3.2` from your machine.

Then it is still one line:

```bash
chatterlang_script --script 'INPUT FROM echo[data="Write a haiku about pipes"] | llmPrompt[model="llama3.2", source="ollama"] | print'
```

With OpenAI, use `model="gpt-4o-mini", source="openai"`; with Anthropic, `model="claude-haiku-4-5", source="anthropic"`.

> **Any provider works in any example.** The examples in this README mostly show `source="ollama"`, but that is just a per-segment parameter: swap in `source="openai"` or `source="anthropic"` (with a matching `model`) on any LLM segment — the RAG helpers take the same choice as `embedding_source`/`completion_source`. Different segments in one pipeline can even use different providers. To stop repeating `model` and `source`, set defaults in `~/.talkpipe.toml`; see **[LLM providers](guides/model-and-source-configuration.md#llm-providers)** and **[Configuration](architecture/configuration.md)** (which also covers `$key` substitution in scripts).

## TalkPipe with the other packages

The packages built on TalkPipe install into the same environment as TalkPipe, and their sources and segments then appear in scripts, in Python and in the Composer beside the built-in ones.

```bash
pip install talkpipe-agents                      # agent steps; brings TalkPipe with it
pip install "talkpipe[all]" talkpipe-agents      # with the Composer, where it adds the Agent pane
uv tool install "talkpipe[all]" --with talkpipe-agents   # the same, as commands in an environment of their own
```

[TalkPipe Vault](https://github.com/sandialabs/talkpipe-vault) (chat with and search your own documents) and [TalkPipe Writing Assistant](https://github.com/sandialabs/talkpipe-writing-assistant) are applications. Install each as a command with uv:

| Application | Install | Run |
|---|---|---|
| TalkPipe Vault | `uv tool install talkpipe-vault` | `vault-server` |
| TalkPipe Writing Assistant | `uv tool install talkpipe-writing-assistant` | `writing-assistant` |
| ChatterLang Composer and the other TalkPipe commands | `uv tool install "talkpipe[all]"` | `chatterlang_composer` |

`uv tool upgrade <package>` upgrades one, `uv tool uninstall <package>` removes it, and `uv tool update-shell` puts the commands on your `PATH` if they are not found. For a pre-release, add `--prerelease allow` to the install; to go back to the latest release afterwards, reinstall with `--reinstall` (`uv tool install --upgrade` never moves a package backwards).

---
*Back to the [README](../README.md).*
