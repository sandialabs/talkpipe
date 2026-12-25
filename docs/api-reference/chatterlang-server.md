# ChatterLang Server

ChatterLang Server is TalkPipe's web API system for creating interactive web interfaces and REST APIs that process JSON data through ChatterLang pipelines — a friendly web form for people, and an endpoint other systems can call.

## Overview

ChatterlangServer creates a FastAPI-based web service that:
- Accepts JSON data via HTTP POST requests 
- Processes data through configurable ChatterLang scripts
- Provides real-time streaming output via Server-Sent Events
- Offers customizable web forms for user interaction
- Supports API key authentication for secure access

## Getting Started

### Using chatterlang_serve Command

The `chatterlang_serve` command is the primary way to launch ChatterlangServer:

```bash
# Basic usage - starts server on port 2025
chatterlang_serve

# Custom port and host
chatterlang_serve --port 8080 --host localhost

# With authentication
chatterlang_serve --api-key mysecretkey --require-auth

# With a ChatterLang script
chatterlang_serve --script '| lambda[expression="item.upper()", field="prompt"]'

# With form configuration
chatterlang_serve --form-config config.yaml
```

Without `--form-config`, the web form has a single text field named `prompt`, so a script reads the submitted text with `field="prompt"` and an API client posts `{"prompt": "..."}`. With the `lambda` script above running:

```bash
curl -X POST http://localhost:2025/process \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Hello world"}'
```

```json
{"status":"success","message":"Data processed successfully","data":{"input":{"prompt":"Hello world"},"output":["HELLO WORLD"],"count":1},"timestamp":"..."}
```

The same form is at `http://localhost:2025/stream` in a browser.

## Configuration Options

### Command Line Arguments

| Argument | Description | Default |
|----------|-------------|---------|
| `--script` | ChatterLang script to process data. Can be an inline script, environment variable, or path to a file containing the script. | None — without it the server starts and acknowledges submissions (`Data received: ...`) without processing them |
| `-p, --port` | Port to listen on | 2025 |
| `-o, --host` | Host to bind to | localhost |
| `--api-key` | API key clients must send as `X-API-Key`. Falls back to the `API_KEY` configuration value | None |
| `--require-auth` | Require the API key. A key must be given with `--api-key` or configured as `API_KEY`; the server refuses to start without one (a generated key would never be shown, so nobody could authenticate) — there is no built-in default key | False |
| `--secure-cookies` | Mark the session cookie `Secure` (sent over HTTPS only). Use behind a TLS-terminating proxy; leave off for plain-HTTP localhost | False |
| `--title` | Title for the web interface | "JSON Data Receiver" |
| `--form-config` | Path to form configuration file (YAML or JSON) or config variable ($VAR_NAME) | None (default: single text field named "prompt") |
| `--load-module` | Path to custom module to import (can be specified multiple times) | None |
| `--display-property` | Property name from JSON input to display as user message in stream interface | None (displays entire JSON object) |
| `--<key>` | Any additional argument becomes a configuration value accessible via `$key` syntax in scripts | - |

### Form Configuration YAML/JSON Syntax

The form configuration file defines the web interface layout and form fields. It supports both YAML and JSON formats.

#### Basic Structure

```yaml
title: "My Custom Interface"
position: "bottom"           # bottom, top, left, right
height: "200px"             # CSS height value
theme: "dark"               # dark, light

fields:
  - name: "field_name"      # Required: JSON property name
    type: "text"            # Field type (see below)
    label: "Display Label"  # Optional: display label
    placeholder: "hint..."  # Optional: placeholder text
    required: true          # Optional: required field
    default: "value"        # Optional: default value
```

#### Field Types

**Text Input:**
```yaml
- name: message
  type: text                # Default type
  label: "Message"
  placeholder: "Enter your message"
  required: true
  persist: false            # Don't preserve value after submission
```

**Number Input:**
```yaml
- name: count
  type: number
  label: "Count"
  min: 1
  max: 100
  default: 10
```

**Textarea:**
```yaml
- name: description
  type: textarea
  label: "Description"
  rows: 4
  placeholder: "Enter detailed description"
```

**Select Dropdown:**
```yaml
- name: category
  type: select
  label: "Category"
  required: true
  options:
    - "Option 1"
    - "Option 2"
    - "Option 3"
```

**Checkbox:**
```yaml
- name: enabled
  type: checkbox
  label: "Enable feature"
  default: true
```

A checkbox is always present in the submitted JSON: `true` when checked, `false` when unchecked.

**Other Input Types:**
- `email` - Email input with validation
- `date` - Date picker
- `password` - Password input (hidden text)

#### Field Persistence

**Persistent Fields:**
By default, form fields are cleared after each submission in the streaming interface. Use the `persist` option to preserve field values. Cleared means emptied, not put back to its `default`: a text field with a default is blank and a checkbox with `default: true` is unchecked for the second submission, so give a field `persist: true` when its default should hold for every submission:

```yaml
- name: api_model
  type: select
  label: "AI Model"
  persist: true             # Keep selected value after submission
  options:
    - "gpt-4"
    - "claude-3"
    - "gemini-pro"
    
- name: temperature
  type: number
  label: "Temperature"
  min: 0.0
  max: 2.0
  default: 0.7
  persist: true             # Keep temperature setting
  
- name: prompt
  type: textarea
  label: "Your Prompt"
  persist: false            # Clear prompt after each submission (default)
```

**Use Cases for Persistent Fields:**
- Configuration settings (model selection, parameters)
- User preferences (output format, language)
- Context that remains constant across queries
- API keys or connection settings

**Note:** The regular interface (non-streaming) preserves all field values by default. The `persist` option primarily affects the streaming chat interface.

#### Layout Positions

- `bottom` - Form at bottom, chat above (default)
- `top` - Form at top, chat below  
- `left` - Form on left side, chat on right
- `right` - Form on right side, chat on left

#### Complete Example

```yaml
title: "AI Content Generator"
position: "bottom"
height: "250px"
theme: "dark"

fields:
  - name: topic
    type: textarea
    label: "Content Topic"
    placeholder: "Describe what you want to generate content about"
    required: true
    rows: 3
    persist: false          # Clear topic after each generation
    
  - name: style
    type: select
    label: "Writing Style"
    required: true
    persist: true           # Remember selected style
    options:
      - "Professional"
      - "Casual"
      - "Technical"
      - "Creative"
      
  - name: word_count
    type: number
    label: "Target Word Count"
    min: 50
    max: 2000
    default: 500
    persist: true           # Remember word count preference
    
  - name: include_citations
    type: checkbox
    label: "Include citations"
    default: false
    persist: true           # Remember citation preference
```

## API Usage

### REST API Endpoints

**POST /process** - Submit data for processing
- Content-Type: `application/json`
- Optional Header: `X-API-Key` (if authentication enabled)
- Body: JSON object matching your form fields
- Response: the pipeline's output for this submission, under `data.output` — this
  is where results come back

**GET /history** - Retrieve processing history
- Optional Query: `?limit=10` 
- Optional Header: `X-API-Key`

**DELETE /history** - Clear processing history
- Optional Header: `X-API-Key`

**GET /health** - Health check endpoint

**GET /output-stream** - Server-Sent Events stream the `/stream` page keeps open
for status and error events (plus periodic `: heartbeat` comments). Pipeline
results are *not* pushed over it; read them from the `/process` response.
- Optional Header: `X-API-Key`. When authentication is required, the
  `talkpipe_session_id` cookie of an existing session is accepted instead of
  the header, since a browser `EventSource` cannot send headers. Sessions are
  only created by authenticated requests, so the cookie proves the key was
  presented; the key itself never travels in a cookie or URL.

**GET /docs** - FastAPI's interactive API documentation (linked from the startup banner)

### Sessions and history

Each client gets a `talkpipe_session_id` cookie on its first request, and
`/history` (and the SSE stream) are scoped to it: a client that does not send
the cookie back sees an empty history, even right after a successful `/process`.
With `curl`, keep a cookie jar:

```bash
curl -s -c jar.txt -b jar.txt -X POST http://localhost:2025/process \
  -H "Content-Type: application/json" -d '{"prompt": "Hello world"}'
curl -s -c jar.txt -b jar.txt 'http://localhost:2025/history?limit=5'
```

### curl Examples

**Basic POST request** (the JSON keys are your form's field names — `prompt` for the default form; a field the script reads and the request does not contain is an error, or `None` with a warning in the log, depending on the segment):
```bash
curl -X POST http://localhost:2025/process \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Hello world"}'
```

**With API key authentication:**
```bash
curl -X POST http://localhost:2025/process \
  -H "Content-Type: application/json" \
  -H "X-API-Key: mysecretkey" \
  -d '{"topic": "AI developments", "style": "Professional"}'
```

**Get processing history** (needs the session cookie — see
[Sessions and history](#sessions-and-history)):
```bash
curl -c jar.txt -b jar.txt 'http://localhost:2025/history?limit=5' \
  -H "X-API-Key: mysecretkey"
```

**Health check:**
```bash
curl http://localhost:2025/health
```

### Calling it from Python

The standard library is enough; the results are the `data.output` list:

```python
# skip-extract  (needs a running chatterlang_serve)
import json
import urllib.request

request = urllib.request.Request(
    "http://localhost:2025/process",
    data=json.dumps({"prompt": "Hello world"}).encode(),
    headers={"Content-Type": "application/json"},  # add "X-API-Key" if required
)
with urllib.request.urlopen(request) as response:
    print(json.load(response)["data"]["output"])
```

With `requests` or `httpx`, use a `Session` / `Client` so the session cookie
is sent back, which `/history` needs.

### What the script receives, and errors

- The script gets the posted JSON object as **one dictionary item**, so it
  starts with `|` and reads fields by name (`field="prompt"`, `item['prompt']`
  in a `lambda`). A script that starts with `INPUT FROM` makes its own items
  and ignores what is posted.
- The browser form sends a number field as a number (an empty one as
  `null`) and a checkbox as `true`/`false`. A field's `default` is only
  filled in by the form: an API client that leaves a field out sends no such
  key, so a `lambda` that indexes it (`item['count']`) fails. Send every
  field the script reads.
- A body that is not a JSON object gets **422** with FastAPI's description.
- An exception in the script gets **500** with
  `{"detail": "Error processing data: <the error>"}` instead of the
  `status`/`data` shape of a success; the server keeps running.
- A step that asks the user something (`askText`, `saveAs`, …) is never
  asked at the server's terminal: whoever submits the form is the user, so
  it takes the value of its `key` or its `default`, and with neither the
  submission fails naming the key to set. Steps that show something
  (`showGauge`, `showTable`, …) write it as text on the server's standard error.
  Each submission is a run of its own, so `saveAs` writes its file anew
  every time.

## Web Interface Workflow

### 1. Access the Interface

Navigate to `http://localhost:2025/` in your browser to access the main interface, or `http://localhost:2025/stream` for the real-time streaming interface.

### 2. Configure Authentication (if enabled)

If authentication is required, enter your API key in the provided field in the form. On the `/stream` page the status indicator reads "Enter your API key to connect" until the first message is sent with a valid key, then "Connected": a browser's event stream cannot send the `X-API-Key` header, so the page opens `/output-stream` with the session cookie that the successful submission set.

### 3. Fill Out the Form

Complete the form fields based on your configuration:
- **Required fields** are marked and must be filled
- **Select fields** provide dropdown options
- **Number fields** enforce min/max constraints
- **Textarea fields** allow multi-line input

### 4. Submit Data

Click "Submit" or "Send Message" to process your data. The interface will:
- Validate required fields
- Send data to the processing endpoint
- Display success/error status
- Show real-time output in the streaming interface

### 5. View Results

- **Main interface**: Shows processing history and status messages
- **Streaming interface**: Real-time chat-like view with user messages and AI responses
- **Browser developer tools**: Network tab shows raw API responses

### 6. Stream Interface Features

The `/stream` interface provides:
- **Output as each submission finishes**: the page renders the `/process`
  response and uses the SSE stream for status and errors
- **Chat history**: Conversation-style display of interactions
- **Markdown rendering**: Responses are rendered as Markdown and sanitised
- **Auto-scroll**: Automatically scrolls to new messages (toggleable)
- **Clear chat**: Reset the conversation history
- **Responsive design**: Works on desktop and mobile

### Works offline

Both pages are built from templates shipped with the package
(`talkpipe/app/templates/chatterlang_serve/`), and their stylesheets,
scripts, and the vendored Markdown libraries (`marked`, `DOMPurify`) are
served by the server itself under `/static/serve/`. Nothing is fetched from a
CDN, so the web interface works on air-gapped hosts, and the server's
Content-Security-Policy allows scripts from its own origin only.

## Integration Examples

### Basic AI Chat Interface

```bash
# Start server with simple chat script
chatterlang_serve --port 8080 \
  --script '| llmPrompt[source="ollama", model="llama3.2", field="prompt"]' --display-property prompt 
```

The script can use any supported provider: for example `source="openai", model="gpt-4o-mini"` (with `OPENAI_API_KEY` set) or `source="anthropic", model="claude-haiku-4-5"` (with `ANTHROPIC_API_KEY` set). See [LLM providers](../guides/model-and-source-configuration.md#llm-providers).

## Advanced Features

### Custom Display Properties

Use `--display-property` to control what appears as user input in the stream interface. By default, the entire JSON object is displayed. Specifying a property name shows only that field's value:

```bash
# Show only the 'prompt' field value in the chat interface
chatterlang_serve --display-property "prompt" \
  --script '| llmPrompt[source="ollama", model="llama3.2", field="prompt"]'
```

The chat history then shows just the prompt text rather than the full JSON object.

### Loading Custom Modules

Import custom Python modules before starting:

```bash
chatterlang_serve --load-module ./my_segments.py \
  --script "| myCustomSegment"
```

### Configuration Variables

Store scripts and configs in `~/.talkpipe.toml`:

```toml
my_script = "| llmPrompt[system_prompt=\"You are a helpful assistant\", field=\"prompt\"]"
default_model_name = "llama3.2"
default_model_source = "ollama"
```

Then reference them:

```bash
chatterlang_serve --script my_script
```

This script names no `model` or `source`, so it uses the `default_model_*` values next to it; without them the server refuses to start and says which one is missing. See [Model and source configuration](../guides/model-and-source-configuration.md).

### Dynamic Configuration Values

Pass configuration values directly from the command line. These become accessible in your script using the `$key` syntax:

```bash
chatterlang_serve \
  --script '| llmPrompt[source="ollama", model=$model_name, system_prompt=$prompt, field="prompt"]' \
  --model_name "llama3.2" \
  --prompt "You are a helpful assistant"
```

This is useful for parameterizing scripts without editing configuration files.

## Troubleshooting

### Common Issues

**Port already in use:**
```bash
# Try a different port
chatterlang_serve --port 8081
```

**Module not found:**
```bash
# Ensure TalkPipe is properly installed
pip install talkpipe
```

**Authentication errors:**
- Verify API key matches between client and server
- Check that `X-API-Key` header is included in requests

**Form not displaying:**
- Validate YAML/JSON syntax in form configuration
- Check browser console for JavaScript errors

### Logging

Enable detailed logging for debugging:

```bash
export TALKPIPE_logger_levels="talkpipe.app.chatterlang_serve:DEBUG"
chatterlang_serve --script "| print"
```

## Security Considerations

- **API Keys**: Use strong, unique API keys for authentication
- **Network**: Consider running behind a reverse proxy (nginx, Apache)
- **HTTPS**: Use HTTPS in production environments
- **CORS**: The server uses an allowlist for CORS origins (localhost by default). Set `TALKPIPE_ALLOWED_ORIGINS` environment variable to add additional origins
- **Input Validation**: Form fields provide basic validation, but validate data in your scripts
- **File Access**: Scripts can access the file system - be cautious with user inputs

## Performance Notes

- **Queue Size**: Output queue is limited to 1000 items
- **History**: Processing history is limited to 1000 entries by default
- **Connections**: Each streaming client maintains a Server-Sent Events connection
- **Memory**: Large responses are truncated in the web interface
- **Concurrency**: FastAPI handles multiple concurrent requests automatically

---
Last Reviewed: 20261204