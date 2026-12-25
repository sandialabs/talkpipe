import argparse
import logging
import sys
from typing import Any

from talkpipe.app.chatterlang_serve import ChatterlangServer, UserSession
from talkpipe.app.server_common import port_number
from talkpipe.pipe.fields import ToDict
from talkpipe.pipe.io import Prompt
from talkpipe.pipelines.basic_rag import RAGToText
from talkpipe.pipelines.vector_databases import (
    EmbeddingDimensionMismatchError,
    EmbeddingModelMismatchError,
    check_query_embedder,
    read_embedding_info,
)
from talkpipe.util.config import (
    add_config_values,
    configure_logger,
    get_config,
    parse_unknown_args,
    read_config_or_exit,
)
from talkpipe.util.constants import (
    API_KEY,
    TALKPIPE_EMBEDDING_MODEL_NAME,
    TALKPIPE_EMBEDDING_MODEL_SOURCE,
    TALKPIPE_MODEL_NAME,
    TALKPIPE_SOURCE,
)

logger = logging.getLogger(__name__)


def main() -> None:
    """Start a Chatterlang server running a RAGToText pipeline."""
    parser = argparse.ArgumentParser(description="Serve a Talkpipe RAG pipeline.")

    # Required database arguments (from makevectordatabase)
    parser.add_argument(
        "--path", type=str, required=True, help="Path to the LanceDB database"
    )

    # Model configuration (optional, falls back to config)
    parser.add_argument(
        "--embedding_model",
        type=str,
        help="Model to use for embedding (defaults to config)",
    )
    parser.add_argument(
        "--embedding_source",
        type=str,
        help="Embedding provider, e.g. ollama, openai, or model2vec (defaults to config)",
    )
    parser.add_argument(
        "--completion_model",
        type=str,
        help="LLM model to use for completion (defaults to config)",
    )
    parser.add_argument(
        "--completion_source",
        type=str,
        help="Chat provider for the completion, e.g. ollama, openai, or anthropic "
        "(defaults to config)",
    )

    # RAG settings
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Number of search results to retrieve (default: 5)",
    )
    parser.add_argument(
        "--table_name",
        type=str,
        default="docs",
        help='Name of the table to query (default: "docs")',
    )
    parser.add_argument(
        "--prompt_directive",
        type=str,
        default="Respond to the provided content based on the background information. When citing information, include the source (title or path) from the background. If the background does not contain relevant information, respond with 'No relevant information found.'",
        help="Directive to guide the evaluation",
    )
    parser.add_argument(
        "--system_prompt", type=str, help="System prompt for the completion LLM"
    )
    parser.add_argument(
        "--memory_mode",
        type=str,
        default="full",
        help="LLM memory behavior: full, recent_only, summary_llm, summary_deterministic, summary_truncate (default: full)",
    )
    parser.add_argument(
        "--unsummarized_message_count",
        type=int,
        default=6,
        help="Number of recent messages kept out of summary compaction (default: 6)",
    )
    parser.add_argument(
        "--context_token_trigger",
        type=float,
        help="Compaction trigger as an approximate context-token budget (values < 1 are ignored)",
    )
    parser.add_argument(
        "--memory_size",
        type=int,
        default=512,
        help="Target max tokens for summaries created during compaction (default: 512)",
    )
    parser.add_argument(
        "--debug_messages",
        action="store_true",
        help="Log outbound LLM request payloads and summary updates at DEBUG level",
    )

    # Server settings
    parser.add_argument(
        "-p",
        "--port",
        type=port_number,
        default=2026,
        help="Port to listen on (default: 2026)",
    )
    parser.add_argument(
        "-o", "--host", default="localhost", help="Host to bind to (default: localhost)"
    )
    parser.add_argument(
        "--title", default="Talkpipe RAG Server", help="Title for the web UI"
    )
    parser.add_argument("--api_key", help="Set API key for authentication")
    parser.add_argument(
        "--require_auth", action="store_true", help="Require API key authentication"
    )
    parser.add_argument(
        "--secure_cookies",
        action="store_true",
        help="Mark the session cookie Secure; only for HTTPS deployments",
    )

    # System settings
    parser.add_argument(
        "--logger_levels",
        type=str,
        help="Logger levels in format 'logger:level,logger:level,...'",
    )

    # CLI Mode
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Run in interactive CLI REPL mode instead of starting a web server",
    )

    args, unknown_args = parser.parse_known_args()
    read_config_or_exit()

    # Process logger settings. Always configure, as makevectordatabase and
    # chatterlang_script do: the talkpipe package attaches a NullHandler to its
    # own logger, so logging.lastResort never fires and, without a handler,
    # every logger.error() below would be discarded silently.
    configure_logger(args.logger_levels)

    # Process settings with env/config/cli override priority
    config = get_config()
    constants = parse_unknown_args(unknown_args)
    if constants:
        add_config_values(constants, override=True)

    api_key = args.api_key or config.get(API_KEY)

    # One RAGToText holds the configuration; each web session builds its own
    # pipeline from it (see process_request) so conversation memory is kept per
    # user and never shared between users.
    info = None
    try:
        # The embedder recorded in the table by makevectordatabase comes
        # between the CLI flags and the config defaults: it describes the data,
        # and querying with any other model silently finds nothing. Older
        # databases record none and keep the flag/config resolution.
        info = read_embedding_info(args.path, args.table_name)
        if info is None:
            # Not fatal (the database may be built later), but a mistyped
            # --path or --table_name otherwise looks like "nothing relevant".
            print(
                f"Warning: no table '{args.table_name}' found in the database "
                f"at '{args.path}'. Until makevectordatabase builds it, every "
                "question gets 'No relevant information found.' Check --path "
                "and --table_name.",
                file=sys.stderr,
            )
        embedding_model = (
            args.embedding_model
            or (info and info.embedding_model)
            or config.get(TALKPIPE_EMBEDDING_MODEL_NAME)
        )
        embedding_source = (
            args.embedding_source
            or (info and info.embedding_source)
            or config.get(TALKPIPE_EMBEDDING_MODEL_SOURCE)
        )
        if info is not None:
            check_query_embedder(info, embedding_model, embedding_source)
        rag_kwargs = {
            "path": args.path,
            "content_field": "prompt",  # We'll map the UI 'prompt' field to this
            "embedding_model": embedding_model,
            "embedding_source": embedding_source,
            "completion_model": args.completion_model
            or config.get(TALKPIPE_MODEL_NAME),
            "completion_source": args.completion_source or config.get(TALKPIPE_SOURCE),
            "limit": args.limit,
            "table_name": args.table_name,
            "prompt_directive": args.prompt_directive,
            "memory_mode": args.memory_mode,
            "unsummarized_message_count": args.unsummarized_message_count,
            "context_token_trigger": args.context_token_trigger,
            "memory_size": args.memory_size,
            "debug_messages": args.debug_messages,
        }
        if args.system_prompt is not None:
            rag_kwargs["system_prompt"] = args.system_prompt
        rag_pipeline = RAGToText(**rag_kwargs)
        # RAGToText builds its embedding/completion segments lazily on first query, so
        # build (and discard) one here to fail fast on a bad provider config at startup
        # instead of on the first request.
        rag_pipeline.make_pipeline()
    except (EmbeddingModelMismatchError, EmbeddingDimensionMismatchError) as e:
        if info is not None and info.embedding_model:
            hint = (
                "Omit --embedding_model/--embedding_source to use the recorded "
                f"{info.embedding_source}/{info.embedding_model}."
            )
        else:
            hint = (
                "Pass the --embedding_model and --embedding_source the database "
                "was built with by makevectordatabase."
            )
        print(f"Error: {e} {hint}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        # Straight to stderr rather than through the logger: talkpipe attaches a
        # NullHandler to its own logger, so a logged startup failure is silently
        # discarded unless the user happens to pass --logger_levels, and a
        # console script that dies must say why. The traceback stays on the
        # debug log for anyone diagnosing it.
        logger.debug("RAG pipeline initialization failed", exc_info=True)
        print(
            f"Error: Failed to initialize RAG pipeline: {str(e).rstrip('.')}. "
            "Check --embedding_model/--embedding_source and "
            "--completion_model/--completion_source (or the corresponding "
            "default_embedding_* / default_model_* config values).",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.interactive:
        logger.info(f"Starting RAG CLI REPL querying {args.path}")
        print(f"Interactive RAG Mode. Querying: {args.path}")
        print("Type your questions below. Press Ctrl+D to exit.")
        print("-" * 50)

        # Build the pipeline: Prompt -> Dict Converter -> RAG Pipeline
        cli_pipeline = Prompt() | ToDict(field_list="_:prompt") | rag_pipeline

        # Consume the pipeline results
        for item in cli_pipeline():
            # RAGToText yields dicts with answer field (or string for older pipelines)
            content = (
                item.get("answer", str(item)) if isinstance(item, dict) else str(item)
            )
            print("\n" + str(content) + "\n")
            print("-" * 50)

    else:
        # Define the processor function that ChatterlangServer will call for each web request
        def process_request(data: dict[str, Any], session: UserSession) -> Any:
            # data will contain {"prompt": "user's question"} from the form
            logger.info(f"Received query: {data.get('prompt', '')}")

            # Each session gets its own built pipeline, kept for the life of
            # the session: its LLM adapter carries the conversation memory, so
            # rebuilding per request would forget the conversation and sharing
            # one across sessions would mix users' conversations together.
            # ChatterlangServer serialises requests within a session.
            pipeline = session.state.get("rag_pipeline")
            if pipeline is None:
                pipeline = session.state["rag_pipeline"] = rag_pipeline.make_pipeline()

            # We pass a copy of the dictionary through the pipeline
            # so internal state (like _background arrays) doesn't pollute the return payload
            yield from pipeline([data.copy()])

        # Configure the UI Form
        form_config_dict = {
            "title": args.title,
            "fields": [
                {
                    "name": "prompt",
                    "type": "text",
                    "label": "Question",
                    "placeholder": "Ask a question about your documents...",
                    "required": True,
                }
            ],
            "position": "bottom",
            "height": "100px",
            "theme": "dark",
        }

        # Initialize and start the server
        logger.info(
            f"Starting RAG Server on {args.host}:{args.port} querying {args.path}"
        )
        server = ChatterlangServer(
            host=args.host,
            port=args.port,
            api_key=api_key,
            require_auth=args.require_auth,
            secure_cookies=args.secure_cookies,
            title=args.title,
            processor_func=process_request,
            form_config=form_config_dict,
            display_property="prompt",
        )

        server.start(background=False)


if __name__ == "__main__":
    main()
