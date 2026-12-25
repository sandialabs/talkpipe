"""Run a talkpipe script provided on the command line."""

import argparse
import logging
import os
import sys
from typing import Any

from talkpipe.chatterlang import compiler
from talkpipe.pipe.core import (
    AbstractSegment,
    AbstractSource,
    Pipeline,
    Script,
    describe_error,
)
from talkpipe.util import config
from talkpipe.util.config import (
    add_config_values,
    load_module_files_or_exit,
    load_script,
    parse_unknown_args,
    read_config_or_exit,
    script_not_found_hint,
    warn_of_ignored_args,
)

logger = logging.getLogger(__name__)


def _has_source(compiled: AbstractSegment[Any, Any]) -> bool:
    """Return True if the script's first pipeline starts with its own source.

    Only the first pipeline receives the input a script is called with, so
    that is the one that decides whether standard input has anywhere to go.
    """
    first: object = compiled
    if isinstance(first, Script) and first.segments:
        first = first.segments[0]
    if isinstance(first, Pipeline) and first.operations:
        first = first.operations[0]
    return isinstance(first, AbstractSource)


def main() -> None:
    """Run a talkpipe script from command line arguments.

    This function parses command line arguments to execute a talkpipe script. The --script parameter
    checks for: 1) existing file path, 2) configuration value, 3) inline script content.
    Additional features include loading custom modules and configuring loggers.

    Args:
        None (uses command line arguments)

    Command Line Arguments:
        --script: The talkpipe script to run (file path, config key, or inline script)
        --load-module: Path(s) to custom module file(s) to import before running the script (can be specified multiple times)
        --logger_levels: Logger levels in format 'logger:level,logger:level,...'
        --logger_files: Logger files in format 'logger:file,logger:file,...'
        --stdin: Feed each line of standard input (trailing newline stripped) to the
            script as one input item. The script must not declare its own source.

    Raises:
        ValueError: If the script cannot be found or loaded
        ArgumentError: If --script is not provided

    Returns:
        None - Executes the compiled script function
    """
    parser = argparse.ArgumentParser(
        description="Run a talkpipe script provided on the command line.",
        epilog="Any other --name VALUE (or --name=VALUE) sets a configuration "
        "value the script reads as $name, e.g. --greeting hello for $greeting.",
    )
    parser.add_argument(
        "--script",
        type=str,
        required=True,
        help="The talkpipe script to run: file path, configuration key, or inline script content.",
    )
    parser.add_argument(
        "--load-module",
        action="append",
        default=[],
        type=str,
        help="Path to a custom module file to import before running the script.",
    )
    parser.add_argument(
        "--logger_levels",
        type=str,
        help="Logger levels in format 'logger:level,logger:level,...'",
    )
    parser.add_argument(
        "--logger_files",
        type=str,
        help="Logger files in format 'logger:file,logger:file,...'",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show the full Python traceback on script compile and runtime errors (for debugging), instead of just the error message.",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Feed each line of standard input (trailing newline stripped) to the script as one input item. "
        "Use with a script that starts with '|' (no INPUT FROM source), e.g. "
        "printf 'a\\nb\\n' | chatterlang_script --stdin --script '| print'.",
    )

    # Parse known arguments and capture unknown ones as potential constants
    args, unknown_args = parser.parse_known_args()
    read_config_or_exit()

    # Parse unknown arguments as configuration values using abstracted function
    warn_of_ignored_args(parser, unknown_args)
    constants = parse_unknown_args(unknown_args)

    # Add command-line constants to the configuration so they're accessible via $key syntax
    if constants:
        add_config_values(constants, override=True)
        logger.info(
            f"Added command-line values to configuration: {list(constants.keys())}"
        )

    config.configure_logger(args.logger_levels, logger_files=args.logger_files)
    compiler.log_type_warnings_only()
    load_module_files_or_exit(args.load_module)

    script_input = args.script

    try:
        script = load_script(script_input)
    except (ValueError, OSError) as e:
        if args.verbose:
            raise
        said = "the script is empty" if not script_input.strip() else e
        print(f"Error: {said}", file=sys.stderr)
        sys.exit(1)

    # Compile script - configuration values are now accessible via $key syntax
    try:
        compiled_segment = compiler.compile(script)
    except compiler.CompileError as e:
        if args.verbose:
            raise
        hint = script_not_found_hint(script_input, script)
        print(f"Error: {e}{hint}", file=sys.stderr)
        sys.exit(1)

    use_stdin = getattr(args, "stdin", False)
    if use_stdin and _has_source(compiled_segment):
        print(
            "Error: --stdin cannot be used with a script that has its own "
            "INPUT FROM source; remove the source (start the script with '|') "
            "or drop --stdin.",
            file=sys.stderr,
        )
        sys.exit(1)
    compiled = compiled_segment.as_function()

    try:
        if use_stdin:
            compiled(line.rstrip("\n") for line in sys.stdin)
        else:
            compiled()
        sys.stdout.flush()
    except BrokenPipeError:
        # whoever read the output (head, a pager) has enough of it
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    except Exception as e:
        if args.verbose:
            raise
        print(f"Error: {describe_error(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
