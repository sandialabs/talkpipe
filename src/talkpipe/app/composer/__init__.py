"""Build talkpipe workflows by drag and drop.

The desktop application behind ``chatterlang_composer``. It needs PySide6,
which the ``composer`` extra installs (``all`` does not include it): ``pip install "talkpipe[composer]"``.
Nothing else in talkpipe imports this package.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("talkpipe")
except PackageNotFoundError:  # pragma: no cover - only from an unbuilt tree
    __version__ = "0.0.0+unknown"

__all__ = ["__version__"]
