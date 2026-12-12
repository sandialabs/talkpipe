"""Shared Ollama plumbing for the prompt and embedding adapters.

Both adapters resolve the server URL the same way and, on a refused
connection, must produce the same actionable message naming the URL that was
tried and the environment variable that changes it. Keeping one copy here
stops the two from drifting apart.
"""

from typing import Any

from talkpipe.util.config import get_config, resolve_timeout
from talkpipe.util.constants import DEFAULT_LLM_TIMEOUT, LLM_TIMEOUT, OLLAMA_SERVER_URL

# What the ollama SDK talks to when no host is configured.
DEFAULT_OLLAMA_SERVER_URL = "http://localhost:11434"


def resolve_ollama_server_url(explicit: str | None) -> str | None:
    """Return the configured Ollama server URL, or None for the SDK default.

    Precedence: the value passed to the adapter, then ``OLLAMA_SERVER_URL``
    from :func:`get_config` (``TALKPIPE_OLLAMA_SERVER_URL`` or
    ``~/.talkpipe.toml``).
    """
    if explicit:
        return explicit
    server_url: str | None = get_config().get(OLLAMA_SERVER_URL, None)
    return server_url


def ollama_connection_error(server_url: str | None, exc: Exception) -> ConnectionError:
    """Build the shared "cannot reach Ollama" error naming the URL and env var."""
    return ConnectionError(
        f"Failed to connect to Ollama at '{server_url or DEFAULT_OLLAMA_SERVER_URL}'. "
        "If your Ollama server is remote, set the TALKPIPE_OLLAMA_SERVER_URL environment "
        "variable (e.g. `export TALKPIPE_OLLAMA_SERVER_URL=http://your-ollama-host:11434`) "
        "or OLLAMA_SERVER_URL in ~/.talkpipe.toml. "
        f"Original error: {exc}"
    )


def list_ollama_models() -> list[dict[str, Any]]:
    """The models on the configured Ollama server, for the adapters' ``list_models``.

    Each is ``{"model": name, "capabilities": [...]}``. The capabilities
    (``"completion"``, ``"embedding"``, ``"vision"``, ...) come from one
    ``show`` request per model, because the listing itself does not carry
    them; they are ``None`` for a model the server will not describe and on
    servers too old to report them.
    """
    try:
        import ollama
    except ImportError as e:
        raise ImportError(
            'Ollama is not installed. Please install it with: pip install "talkpipe[ollama]"'
        ) from e
    server_url = resolve_ollama_server_url(None)
    client = ollama.Client(
        host=server_url or None,
        timeout=resolve_timeout(None, LLM_TIMEOUT, DEFAULT_LLM_TIMEOUT),
    )
    try:
        names = [m.model for m in client.list().models if m.model]
    except ConnectionError as exc:
        raise ollama_connection_error(server_url, exc) from exc
    models: list[dict[str, Any]] = []
    for name in names:
        try:
            capabilities = client.show(name).capabilities
        except ollama.ResponseError:
            capabilities = None
        models.append(
            {
                "model": name,
                "capabilities": list(capabilities) if capabilities else None,
            }
        )
    return models
