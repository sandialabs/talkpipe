import argparse
import glob
import logging
import sys

from talkpipe.llm.config import getEmbeddingSources
from talkpipe.pipelines.vector_databases import RagIngestError, build_rag_database
from talkpipe.search.lancedb import LanceDBDocumentStore
from talkpipe.util.config import (
    add_config_values,
    configure_logger,
    get_config,
    parse_unknown_args,
    read_config_or_exit,
)
from talkpipe.util.constants import (
    TALKPIPE_EMBEDDING_MODEL_NAME,
    TALKPIPE_EMBEDDING_MODEL_SOURCE,
)
from talkpipe.util.os import limit_malloc_arenas

logger = logging.getLogger(__name__)


def main() -> None:
    """Create a vector database using the Talkpipe document pipeline."""
    # Before LanceDB's worker threads exist: keep long ingestion memory flat.
    limit_malloc_arenas()
    parser = argparse.ArgumentParser(
        description="Create a LanceDB vector database from a set of documents."
    )

    # Required arguments
    parser.add_argument(
        "data_source",
        type=str,
        nargs="+",
        help=(
            "File paths or glob patterns of documents to process "
            '(e.g. "docs/*.md"); several are all indexed'
        ),
    )
    parser.add_argument(
        "--path",
        type=str,
        required=True,
        help="Path where the LanceDB database will be created",
    )

    # Pipeline arguments
    parser.add_argument(
        "--shingle_size",
        type=int,
        default=3,
        help=(
            "Chunks per stored passage: each passage that is embedded and "
            "searched joins this many consecutive chunks (default: 3)"
        ),
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=1,
        help=(
            "Chunks shared by consecutive passages (default: 1), so a passage "
            "starts shingle_size - overlap chunks after the previous one"
        ),
    )
    parser.add_argument(
        "--chunk_size",
        type=int,
        default=300,
        help=(
            "Characters per chunk, cut at whitespace (default: 300). A stored "
            "passage is about chunk_size x shingle_size characters"
        ),
    )

    # Optional arguments that fall back to config settings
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
        "--embedding_field",
        type=str,
        default="shingle_text",
        help="Field to use for embeddings (default: shingle_text)",
    )
    parser.add_argument(
        "--embedding_fail_on_error",
        action="store_true",
        help="If set, fail on error when embedding",
        default=False,
    )
    parser.add_argument(
        "--on_token_overflow",
        type=str,
        choices=["error", "truncate", "chunk_pool"],
        default="truncate",
        help="What to do when a chunk is too long for the embedding model: error (abort the run), truncate (shrink and retry; default), or chunk_pool (split, embed, and mean-pool)",
    )

    # Other LanceDB options
    parser.add_argument(
        "--table_name",
        type=str,
        default="docs",
        help='Name of the table to create (default: "docs")',
    )
    parser.add_argument(
        "--doc_id_field",
        type=str,
        default=None,
        help="Field containing document ID. Default None generates unique IDs per chunk (recommended for document pipelines with multiple chunks per file)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="If set, overwrite existing database table",
    )
    parser.add_argument(
        "--batch_size",
        type=int,
        default=100,
        help="Batch size for committing to database (default: 100)",
    )

    # System settings
    parser.add_argument(
        "--logger_levels",
        type=str,
        help="Logger levels in format 'logger:level,logger:level,...'",
    )

    args, unknown_args = parser.parse_known_args()
    read_config_or_exit()

    # Every positional argument is a data source: an unquoted pattern is
    # expanded by the shell into one argument per file. Those that follow an
    # option are left in unknown_args. (A value after --key belongs to that key.)
    data_sources = args.data_source + [
        arg
        for before, arg in zip(["", *unknown_args], unknown_args, strict=False)
        if not arg.startswith("--") and (not before.startswith("--") or "=" in before)
    ]

    # Process logger settings
    configure_logger(args.logger_levels)

    # Process settings with env/config/cli override priority
    config = get_config()
    constants = parse_unknown_args(unknown_args)
    if constants:
        add_config_values(constants, override=True)

    # Resolve embedding source/model from CLI flags, falling back to config, and
    # fail fast with an actionable message rather than crashing deep in the
    # pipeline with "Source 'None' is not supported".
    embedding_source = args.embedding_source or config.get(
        TALKPIPE_EMBEDDING_MODEL_SOURCE
    )
    embedding_model = args.embedding_model or config.get(TALKPIPE_EMBEDDING_MODEL_NAME)
    missing = []
    if not embedding_source:
        missing.append("--embedding_source (" + "|".join(getEmbeddingSources()) + ")")
    if not embedding_model:
        missing.append("--embedding_model <name>")
    if missing:
        parser.error(
            "No embedding configuration found. Provide "
            + " and ".join(missing)
            + f", or set {TALKPIPE_EMBEDDING_MODEL_SOURCE} / {TALKPIPE_EMBEDDING_MODEL_NAME}"
            + " in ~/.talkpipe.toml (or as TALKPIPE_* environment variables)."
        )

    # A pattern matching zero files is almost always a typo or wrong working
    # directory; fail loudly instead of "successfully" indexing nothing.
    for data_source in data_sources:
        if not glob.glob(data_source, recursive=True):
            print(
                f"error: '{data_source}' matched no files. Check the path or "
                f"glob pattern (quote it so your shell does not expand it).",
                file=sys.stderr,
            )
            sys.exit(1)

    # Run the shared RAG ingestion driver (preflight, skip counting, and
    # overflow handling live there, so the CLI and downstream apps behave alike).
    logger.info("Initializing vector database pipeline...")
    try:
        result = build_rag_database(
            data_sources[0] if len(data_sources) == 1 else data_sources,
            path=args.path,
            embedding_model=embedding_model,
            embedding_source=embedding_source,
            table_name=args.table_name,
            embedding_field=args.embedding_field,
            chunk_size=args.chunk_size,
            shingle_size=args.shingle_size,
            overlap=args.overlap,
            doc_id_field=args.doc_id_field,
            overwrite=args.overwrite,
            batch_size=args.batch_size,
            fail_on_error=args.embedding_fail_on_error,
            on_token_overflow=args.on_token_overflow,
        )
    except (RagIngestError, ValueError, OSError) as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        sys.exit(1)

    logger.info("Database creation complete.")
    print(
        f"\nIndexed {result.chunks_indexed} chunk(s) from {result.files_indexed} "
        f"file(s) into '{args.path}' (table '{args.table_name}') "
        f"using {embedding_source}/{embedding_model}."
    )
    held = LanceDBDocumentStore(args.path, args.table_name).count()
    if held > result.chunks_indexed:
        print(
            f"The table now holds {held} chunks: it was added to. If these files were "
            "in it already, build it again with --overwrite."
        )
    if result.chunks_skipped:
        print(
            f"warning: skipped {result.chunks_skipped} chunk(s) that failed to "
            f"embed — check the log for the embedding errors.",
            file=sys.stderr,
        )
    if result.chunks_indexed == 0:
        print(
            f"warning: no chunks were indexed from '{', '.join(data_sources)}' — "
            f"the matched paths contained no readable document content.",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
