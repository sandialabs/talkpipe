# ChatterLang Script

**`chatterlang_script`** - Command-line utility for executing ChatterLang pipeline scripts from the terminal or as batch processes.

## Overview

`chatterlang_script` compiles and executes scripts written in TalkPipe's external DSL, which makes it useful for automation, batch data processing, and integration into shell scripts or CI/CD pipelines. A script can come from a file, a configuration key, or inline text, and custom modules can be loaded alongside it.

## Usage

### Command Line Interface

```bash
chatterlang_script --script "script_content" [options]
```

### Command Line Options

| Option | Type | Description |
|--------|------|-------------|
| `--script` | string | **Required.** The ChatterLang script to execute. Can be a file path, configuration key, or inline script content |
| `--load-module` | string | Path to custom module file to import before execution (can be specified multiple times) |
| `--logger_levels` | string | Logger level configuration in format 'logger:level,logger:level,...' |
| `--logger_files` | string | Logger file output configuration in format 'logger:file,logger:file,...' |
| `--verbose` | flag | Show the full Python traceback on compile and runtime errors instead of just the one-line `Error: ...` message |
| `--stdin` | flag | Feed each line of standard input (trailing newline stripped) to the script as one input item. The script must start with `\|` (no `INPUT FROM` source); see [Reading standard input](#reading-standard-input) |
| `--<key>` | any | Any additional argument (`--key value` or `--key=value`) becomes a configuration value accessible via `$key` syntax in the script |

## Script Sources

The `--script` parameter supports three input methods, checked in this order:

### 1. File Path
If the script value is an existing file path, the file contents will be loaded and executed:

```bash
chatterlang_script --script "/path/to/my_pipeline.txt"
```

### 2. Configuration Key
If the script value exists as a key in your TalkPipe configuration (`~/.talkpipe.toml`), that configuration value will be used:

**~/.talkpipe.toml:**
```toml
data_processor = "INPUT FROM echo[data=\"1,2,3,4,5\"] | cast[cast_type=\"int\"] | scale[multiplier=2] | print"
web_scraper = "INPUT FROM \"http://www.example.com\" | downloadURL | htmlToText | print"
```

```bash
chatterlang_script --script data_processor
```

### 3. Inline Script
If neither file nor configuration key exists, the value is treated as inline script content:

```bash
chatterlang_script --script 'INPUT FROM "Hello World" | print'
```

## Reading standard input

A script that starts with `INPUT FROM <source>` supplies its own input. A script that starts with `|` has no source: its input comes from whoever runs it. `chatterlang_script` runs such a script over nothing unless you pass `--stdin`, which feeds it standard input one line per item (the trailing newline is stripped):

```bash
printf 'hello\nworld\n' | chatterlang_script --stdin --script '| print'
# hello
# world

cat notes.txt | chatterlang_script --stdin --script '| llmPrompt[model="llama3.2", source="ollama", system_prompt="Summarize"] | print'
```

(The second example uses Ollama; any provider works with its own `model` and `source`, or leave both out once `default_model_name` and `default_model_source` are configured.)

Without `--stdin`, standard input is not read. Passing `--stdin` with a script that has its own `INPUT FROM` source is an error (exit status 1), since one of the two inputs would otherwise be silently ignored.

## Dynamic Configuration Values

You can pass configuration values directly from the command line using additional arguments. These values become accessible in your script using the `$key` syntax:

```bash
chatterlang_script \
    --script 'INPUT FROM echo[data=$my_data] | cast[cast_type="int"] | scale[multiplier=$factor] | print' \
    --my_data "1,2,3,4,5" \
    --factor 10
```

This feature is useful for parameterizing scripts without editing configuration files or script content. You can use `$key` for `model` and `source` on LLM segments (for example `llmPrompt[model=$default_model_name, source=$default_model_source]`). See [Model and source configuration](../guides/model-and-source-configuration.md).

## Steps that ask and show

A step such as `askFile`, `askText`, `askChoice` or `saveAs` asks its question as a typed line, and `showGauge`, `showProgress`, `showTable` and `showImage` show what they show as text. Both use standard error, so standard output stays the pipeline's (a gauge or a progress count is redrawn on one line, and left out when standard error is not a terminal). With no terminal to type in (a scheduled job, a pipe into standard input), a step that asks takes its answer from its `key`, which can be given on the command line like any other configuration value, or uses its `default`; with neither, the run fails naming the key to set:

```bash
chatterlang_script --script 'INPUT FROM askText[label="Your name", key="name"] | print' --name Alice
# Alice
```

See [What a run asks and shows](chatterlang-composer.md#what-a-run-asks-and-shows) for the same steps in the Composer.

## Troubleshooting

### Common Issues

**Script not found:**
- Verify file path exists and is readable
- Check configuration key spelling in `~/.talkpipe.toml`
- Ensure inline script has proper syntax
- A value that is neither an existing file nor a configuration key is run as an
  inline script, so a mistyped path shows up as a syntax error in the file name;
  the error then adds that the value "is not an existing file or a configuration
  key". Check the path and the current directory

**Module import failures:**
- Verify Python module syntax is correct
- Check that required dependencies are installed
- Ensure custom segments/sources use `@registry.register_segment()` or `@registry.register_source()` decorators

**Runtime errors:**
- Check input data format matches expected types
- Verify external service connectivity (APIs, URLs)
- Review ChatterLang syntax for typos
- Errors are reported as a single `Error: ...` line; add `--verbose` for the full
  Python traceback

**Performance issues:**
- Monitor memory usage with large datasets
- Consider data chunking strategies
- Profile LLM API response times

### Debug Mode

Enable detailed logging:

```bash
chatterlang_script \
    --logger_levels "root:DEBUG" \
    --script 'your_script_here'
```

---

*For building and running workflows interactively, see [ChatterLang Composer](chatterlang-composer.md). For web API integration, see [ChatterLang Server](chatterlang-server.md).*

---
Last Reviewed: 20251128