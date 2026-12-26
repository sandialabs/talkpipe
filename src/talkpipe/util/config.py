"""Configuration, logging, and script loading utilities.

Provides TOML-based config with environment overrides, logger setup,
custom module loading, CLI argument parsing, and script resolution
from files, config keys, or inline content.
"""

import argparse
import difflib
import importlib
import importlib.util
import logging
import os
import re
import sys
import threading

try:
    import tomllib
except ModuleNotFoundError as exc:  # tomllib is part of the stdlib only on Python 3.11+
    raise RuntimeError(
        "TalkPipe requires Python 3.11 or newer (the standard-library 'tomllib' "
        f"module is unavailable on Python {sys.version.split()[0]}). "
        "Please upgrade your Python interpreter."
    ) from exc
from collections.abc import Iterable, Mapping
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any

from talkpipe.util.constants import LOGGER_FILES, LOGGER_LEVELS

logger = logging.getLogger(__name__)

# Cached config; None forces reload on next get_config()
_config: "_CaseInsensitiveDict | None" = None
# Serializes the lazy load/reload so concurrent first callers do not each
# build (and partially populate) their own copy.
_config_lock = threading.RLock()


class _CaseInsensitiveDict(dict[Any, Any]):
    """Dict whose string keys are matched case-insensitively.

    Config keys arrive from two places that disagree on case: TOML files
    (conventionally lowercase, e.g. ``default_model_name``) and environment
    variables (conventionally uppercase, e.g. ``TALKPIPE_DEFAULT_MODEL_NAME``).
    Without this, a value set one way is invisible to a lookup written the
    other way, even though both refer to the same setting. A later write
    under a different casing of an existing key overwrites that key in place
    rather than creating a second entry.
    """

    def _find_key(self, key: Any) -> Any:
        if isinstance(key, str):
            for existing in dict.keys(self):
                if isinstance(existing, str) and existing.lower() == key.lower():
                    return existing
        return key

    def __setitem__(self, key: Any, value: Any) -> None:
        dict.__setitem__(self, self._find_key(key), value)

    def __getitem__(self, key: Any) -> Any:
        return dict.__getitem__(self, self._find_key(key))

    def __contains__(self, key: object) -> bool:
        return dict.__contains__(self, self._find_key(key))

    def get(self, key: Any, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


_SECRET_KEY_PATTERN = re.compile(
    r"key|token|password|passwd|secret|connection_string|credential", re.IGNORECASE
)


def redact(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of ``mapping`` with secret-looking values masked.

    Any key whose name contains ``key``, ``token``, ``password``, ``secret``,
    ``connection_string`` or ``credential`` (case-insensitive) has its value
    replaced by ``"***"``. Use it before logging configuration so API keys,
    passwords and connection strings never land in log files.
    """
    return {
        key: ("***" if _SECRET_KEY_PATTERN.search(str(key)) else value)
        for key, value in mapping.items()
    }


def parse_key_value_str(field_list: str, require_value: bool = False) -> dict[str, str]:
    """Parse a comma-separated key:value string into a dictionary.

    Pairs may omit the value; if so, the key gets ``"original"`` when the key
    is ``"_"``, otherwise the last segment after a dot (e.g. ``"a.b.c"`` → ``"c"``).

    Args:
        field_list: Comma-separated pairs, e.g. ``"key1:val1,key2:val2"``.
        require_value: If True, raise ValueError when a key has no value.

    Returns:
        Dict mapping keys to their values (or defaults when value omitted).

    Raises:
        ValueError: If require_value is True and a key is missing a value.
    """
    result: dict[str, str] = {}
    for property in field_list.split(","):
        key, *rest = property.split(":", 1)
        key = key.strip()
        value = rest[0].strip() if len(rest) > 0 else None

        if value is None:
            if require_value:
                raise ValueError(f"Value required for property '{key}'")
            value = "original" if key == "_" else key.rsplit(".", 1)[-1]

        result[key] = value

    return result


def reset_config() -> None:
    """Clear the cached config so the next get_config() reloads from disk and env."""
    global _config
    with _config_lock:
        _config = None


def add_config_values(values_dict: dict[str, Any], override: bool = True) -> None:
    """Merge additional values into the current configuration.

    Loads config if not yet loaded. Useful for injecting command-line
    arguments so they are available via ``$key`` syntax in ChatterLang scripts.

    Args:
        values_dict: Key-value pairs to add.
        override: If True, overwrite existing keys. If False, only add new keys.
    """
    # Ensure config is loaded first
    config = _config if _config is not None else get_config()

    # Merge the values
    for key, value in values_dict.items():
        if override or key not in config:
            config[key] = value
            logger.debug(f"Added config value: {key} = {redact({key: value})[key]}")


def _read_config_file(path: str) -> _CaseInsensitiveDict:
    """The settings in the TOML file at ``path``; empty when there is none."""
    config_path = os.path.expanduser(path)
    if not os.path.exists(config_path):
        logger.debug(f"Config file {config_path} not found, using empty config")
        return _CaseInsensitiveDict()
    logger.info(f"Reading config from {config_path}")
    with open(config_path, "rb") as f:
        try:
            loaded = _CaseInsensitiveDict(tomllib.load(f))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
            raise tomllib.TOMLDecodeError(
                f"{config_path} cannot be read: {e}. "
                + (
                    "Save it as UTF-8 text."
                    if isinstance(e, UnicodeDecodeError)
                    else "Text values need quotes, as in "
                    'default_model_name = "llama3.2".'
                )
            ) from None
    logger.debug(f"Loaded config: {redact(loaded)}")
    return loaded


def get_config(
    reload: bool = False, path: str = "~/.talkpipe.toml", ignore_env: bool = False
) -> _CaseInsensitiveDict:
    """Load and return configuration from TOML file and environment variables.

    Reads from a TOML file at the given path. Environment variables prefixed
    with ``TALKPIPE_`` override config file values (e.g. ``TALKPIPE_DEBUG``
    sets ``config['DEBUG']``). Configuration is cached after first load.

    Args:
        reload: Force reload from disk, bypassing cache.
        path: Path to TOML config file. Defaults to ``~/.talkpipe.toml``.
        ignore_env: If True, skip loading TALKPIPE_* environment variables.
            The file is then read afresh every time and the result is not
            cached, so it never replaces the configuration other callers see.

    Returns:
        Configuration dict combining file and environment settings.
        Empty dict if file does not exist and no env vars are loaded.

    Notes:
        - Config file values are read from the TOML file if it exists.
        - Environment variables take precedence over file values.
        - If config file does not exist, starts with empty dict.
    """
    global _config
    if ignore_env:
        return _read_config_file(path)
    if _config is not None and not reload:
        return _config
    with _config_lock:
        if _config is None or reload:
            logger.debug("Loading configuration")
            loaded = _read_config_file(path)

            logger.debug("Checking environment variables")
            # Override with environment variables
            for env_var in os.environ:
                if env_var.startswith("TALKPIPE_"):
                    config_key = env_var[9:]  # Remove TALKPIPE_ prefix
                    loaded[config_key] = os.environ[env_var]
                    logger.debug(
                        f"Set {config_key} from environment variable {env_var}"
                    )
            # Publish only once fully built, so other threads never observe a
            # half-populated config.
            _config = loaded

        return _config


def resolve_timeout(
    explicit: float | int | str | None, config_key: str, default: float
) -> float:
    """Resolve a network timeout in seconds.

    Precedence: an explicit value passed by the caller, then the ``config_key``
    entry from :func:`get_config` (``TALKPIPE_<key>`` or ``~/.talkpipe.toml``),
    then ``default``. Values are coerced to ``float``; a value that cannot be
    parsed raises ``ValueError`` naming the key so a typo in configuration is
    not silently turned into "wait forever".
    """
    if explicit is None:
        explicit = get_config().get(config_key, None)
    if explicit is None:
        return float(default)
    try:
        return float(explicit)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Invalid timeout {explicit!r} for {config_key}: expected a number of seconds"
        ) from exc


def configure_logger(
    logger_levels: str | None = None,
    base_level: str = "WARNING",
    logger_files: str | None = None,
    transformers_to_debug: bool = True,
) -> None:
    """Configure logging levels and optional file handlers for loggers.

    Sets levels and handlers for loggers specified in ``logger_levels`` and
    ``logger_files``. If either is omitted, falls back to config keys
    ``logger_levels`` and ``logger_files``.

    Args:
        logger_levels: Comma-separated ``logger:LEVEL`` pairs, e.g.
            ``"root:INFO,talkpipe:DEBUG"``. Use ``"root"`` for the root logger.
        base_level: Default level for the root logger.
        logger_files: Comma-separated ``logger:path`` pairs for file handlers.
            Rotates at midnight, keeps 7 backups.
        transformers_to_debug: If True, set transformers loggers to ERROR.

    Note:
        Output format: ``%(asctime)s - %(levelname)s:%(name)s:%(message)s``.
        File handlers take the target logger's effective level, so
        ``logger_files`` may be used with or without ``logger_levels``.

        This reconfigures the calling process's logging: it calls
        ``logging.basicConfig`` and clears the existing handlers of every
        logger named in ``logger_levels`` before attaching a console handler.
        A named (non-root) logger then stops propagating to the root
        logger, so each record is printed once; a ``logger_files`` entry
        for the root logger therefore does not receive that logger's
        records (name the same logger in ``logger_files``).
        Applications embedding talkpipe that manage their own logging should
        not call it (or use the ``configureLogger`` segment).
    """

    if not logger_levels:
        logger_levels = get_config().get(LOGGER_LEVELS, None)

    if not logger_files:
        logger_files = get_config().get(LOGGER_FILES, None)

    logging.basicConfig(level=base_level.upper())

    if transformers_to_debug:
        for name, logger in logging.Logger.manager.loggerDict.items():
            if "transformers" in name and isinstance(logger, logging.Logger):
                logger.setLevel(logging.ERROR)

    formatter = logging.Formatter("%(asctime)s - %(levelname)s:%(name)s:%(message)s")

    if logger_levels:
        for logger_name, level in parse_key_value_str(logger_levels).items():
            level = level.upper()
            logger = logging.getLogger(logger_name if logger_name != "root" else None)
            logger.setLevel(level)

            # Remove existing handlers to prevent duplicate logs
            logger.handlers.clear()

            console_handler = logging.StreamHandler()
            console_handler.setLevel(level)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
            # The console handler above is this logger's output; without
            # this, every record also propagated to the root handler that
            # basicConfig installed and printed a second time.
            logger.propagate = logger_name == "root"

    if logger_files:
        for logger_name, file_name in parse_key_value_str(logger_files).items():
            logger = logging.getLogger(logger_name if logger_name != "root" else None)

            file_handler = TimedRotatingFileHandler(
                file_name, when="midnight", backupCount=7
            )
            # Use the logger's own effective level (which ``logger_levels`` may
            # have just set); fall back to ``base_level`` when the logger is
            # unset, so ``logger_files`` works on its own.
            file_level = logger.getEffectiveLevel() or base_level.upper()
            file_handler.setLevel(file_level)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)


def load_module_file(fname: str, fail_on_missing: bool = False) -> Any | None:
    """Load a Python module from a file path.

    Supports ``~`` for home directory. The file's directory is temporarily
    added to ``sys.path`` so local imports work. Module name is derived
    from the filename (e.g. ``my_config.py`` → ``config_my_config``).

    Args:
        fname: Path to the module file (absolute, relative, or ``~``).
        fail_on_missing: If True, raise FileNotFoundError when file does not exist.
            If False, return None.

    Returns:
        Loaded module object, or None if file not found and fail_on_missing is False.

    Raises:
        ImportError: If the module cannot be loaded.
        FileNotFoundError: If the file does not exist and fail_on_missing is True.
    """
    try:
        # Expand ~ to home directory if present
        config_path = os.path.expanduser(fname)
        # Convert to absolute path if relative
        config_path = os.path.abspath(config_path)

        if not os.path.exists(config_path):
            logger.warning(f"Custom module file not found: {config_path}")
            if fail_on_missing:
                raise FileNotFoundError(f"Custom module file not found: {config_path}")
            return None

        # Get the directory containing the config file
        config_dir = os.path.dirname(config_path)

        # Generate a unique module name based on the file path
        module_name = f"config_{os.path.splitext(os.path.basename(fname))[0]}"

        # Create the spec for the module
        spec = importlib.util.spec_from_file_location(module_name, config_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load custom module from {config_path}")

        # Create the module
        module = importlib.util.module_from_spec(spec)

        # Add the config file's directory to sys.path temporarily
        sys.path.insert(0, config_dir)

        try:
            # Execute the module
            spec.loader.exec_module(module)
            return module
        finally:
            # Remove the config directory from sys.path
            sys.path.remove(config_dir)

    except FileNotFoundError:
        # Part of the documented contract when fail_on_missing is True;
        # don't wrap it as an ImportError.
        raise
    except Exception as e:
        # Log or handle specific exceptions as needed
        raise ImportError(f"Error loading module file: {e!s}") from e


def load_module_files_or_exit(
    module_files: Iterable[str], *, import_modules: bool = True
) -> None:
    """Import each ``--load-module`` file, exiting with a clear message if one is missing.

    A command-line tool calls this so a mistyped path stops the run at once
    rather than surfacing later as an unknown segment name. With
    ``import_modules=False`` it only checks that every file exists, for a
    tool that imports them later (the workbench imports them at app startup).
    """
    for module_file in module_files:
        try:
            if import_modules:
                load_module_file(fname=module_file, fail_on_missing=True)
                continue
            path = os.path.abspath(os.path.expanduser(module_file))
            if not os.path.exists(path):
                raise FileNotFoundError(f"Custom module file not found: {path}")
        except FileNotFoundError as exc:
            print(
                f"ERROR: {exc}. Relative paths are resolved against the current "
                f"directory; run the command from the directory containing the "
                f"module or pass an absolute path.",
                file=sys.stderr,
            )
            sys.exit(1)


def parse_unknown_args(unknown_args: list[str]) -> dict[str, Any]:
    """Parse ``--key value``, ``--key=value`` and ``--flag`` style args into a dict.

    Values are parsed as bool (true/false), int, float, or str. Flags
    without a value are set to True.

    Args:
        unknown_args: List of leftover CLI args (e.g. from argparse).

    Returns:
        Dict mapping names (without ``--``) to parsed values.
    """
    constants: dict[str, Any] = {}
    i = 0
    while i < len(unknown_args):
        if unknown_args[i].startswith("--"):
            const_name = unknown_args[i][2:]  # Remove '--' prefix
            # --key=value carries its value in the same argument
            inline = "=" in const_name
            given = ""
            if inline:
                const_name, given = const_name.split("=", 1)

            # Check if next arg exists and is not another flag
            if inline or (
                i + 1 < len(unknown_args) and not unknown_args[i + 1].startswith("--")
            ):
                const_value = given if inline else unknown_args[i + 1]

                # Try to parse value as different types (similar to ChatterLang parameter parsing)
                if const_value.lower() in ("true", "false"):
                    constants[const_name] = const_value.lower() == "true"
                elif const_value.isdigit() or (
                    const_value.startswith("-") and const_value[1:].isdigit()
                ):
                    constants[const_name] = int(const_value)
                elif "." in const_value:
                    try:
                        constants[const_name] = float(const_value)
                    except ValueError:
                        constants[const_name] = const_value
                else:
                    constants[const_name] = const_value
                i += 1 if inline else 2
            else:
                # Binary flag (no value provided)
                constants[const_name] = True
                i += 1
        else:
            i += 1
    return constants


def read_config_or_exit() -> None:
    """Read the configuration, or end the program with the reason it cannot
    be: a line of a command's output, not a traceback."""
    try:
        get_config()
    except tomllib.TOMLDecodeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def warn_of_ignored_args(
    parser: argparse.ArgumentParser, unknown_args: list[str]
) -> None:
    """Say on standard error which leftover arguments look like a mistake.

    A leftover ``--key value`` sets a configuration value, so a misspelled
    option (``--load_module`` for ``--load-module``) is taken for one, and a
    word that belongs to no option is dropped.
    """
    options = {name.replace("_", "-"): name for name in parser._option_string_actions}
    before = ""
    for arg in unknown_args:
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            close = difflib.get_close_matches(
                name.replace("_", "-"), options, n=1, cutoff=0.9
            )
            if close:
                print(
                    f"Warning: {name} is not an option and only sets ${name[2:]}. "
                    f"Did you mean {options[close[0]]}?",
                    file=sys.stderr,
                )
        elif not before.startswith("--") or "=" in before:
            print(f"Warning: '{arg}' belongs to no option, ignored.", file=sys.stderr)
        before = arg


def load_script(script_input: str) -> str:
    """Resolve script content from a path, config key, or inline string.

    Resolution order:
    1. If ``script_input`` is an existing file path, read and return its contents.
    2. If ``script_input`` is a config key, use its value. If that value is a
       file path, read it; otherwise return the value as script content.
    3. Otherwise treat ``script_input`` as inline script content.

    Args:
        script_input: File path, config key, or inline ChatterLang script.

    Returns:
        Script content as a string.

    Raises:
        ValueError: If script_input is None or empty.
        IOError: If a file path is given but cannot be read.
    """
    if script_input is None or script_input.strip() == "":
        raise ValueError("script_input cannot be None or empty")

    # 1. Check if the script input is an existing file path
    script_path = Path(script_input)
    try:
        is_file = script_path.is_file()
    except OSError as e:
        logger.debug(
            f"Script path could not be checked as a file {script_input[0:25]}...: {e}"
        )
        is_file = False
    if is_file:
        try:
            with open(script_path, encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            error_message = f"Failed to read script file {script_path}: {e}"
            raise OSError(error_message) from e

    # 2. Check if the script input can be retrieved from configuration
    config_data = get_config()
    if script_input in config_data:
        config_value = config_data[script_input]

        # Check if the config value is a file path
        config_file_path = Path(config_value)
        try:
            is_file = config_file_path.is_file()
        except OSError as e:
            logger.warning(
                f"Config file path could not be checked as a file {config_value[0:25]}...: {e}"
            )
            is_file = False
        if is_file:
            try:
                with open(config_file_path, encoding="utf-8") as f:
                    return f.read()
            except OSError as e:
                error_message = (
                    f"Failed to read script file from config {config_file_path}: {e}"
                )
                raise OSError(error_message) from e

        # If not a file, return the config value as-is
        return str(config_value)

    # 3. Treat as inline script
    return script_input


def script_not_found_hint(script_input: str, script: str) -> str:
    """Explain a compile failure that is really a mistyped script path.

    ``load_script`` falls back to treating its argument as inline script text,
    so a wrong file name or config key fails as a syntax error in that name.
    Returns a sentence to append to the error when ``script_input`` was taken
    inline and is a single word (no whitespace, no pipe); otherwise "".
    """
    if script != script_input or "|" in script_input or len(script_input.split()) != 1:
        return ""
    return (
        f"\n'{script_input}' is not an existing file or a configuration key, "
        "so it was read as an inline script. Check the path and the current "
        "directory."
    )
