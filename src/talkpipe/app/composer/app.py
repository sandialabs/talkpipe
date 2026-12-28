"""Entry point: ``chatterlang_composer [workflow.tpflow ...]``."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from typing import Any

from talkpipe.app.composer import __version__

logger = logging.getLogger(__name__)


def to_front(window: Any) -> None:
    """Bring ``window`` in front of the other applications' windows and make
    it the active one.

    Call it once the window is on the screen, not from its show event: on
    macOS raising a window also brings the application forward, which a
    program started from a terminal is not, and Qt does that only for a
    window that is already visible. Raised from the show event, the splash
    stayed behind the terminal until it was clicked.
    """
    window.raise_()
    window.activateWindow()


def _read_components(app: Any, splash: Any) -> None:
    """Read talkpipe's sources and segments while ``splash`` says how far
    that is.

    Reading them imports all of them, which takes seconds. It happens on
    another thread so this one keeps painting the splash; the window, built
    afterwards, finds them read.
    """
    from talkpipe.app.composer import components, settings

    progress = (0, 0)

    def note(done: int, total: int) -> None:
        nonlocal progress
        progress = (done, total)

    def read() -> None:
        try:
            components.load_modules(settings.global_modules())
            components.read_components(note)
        except Exception as e:  # raised again, and shown, by the window
            logger.warning(f"Could not read the components: {e}")

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    while reader.is_alive():
        splash.set_progress(*progress)
        app.processEvents()
        reader.join(0.02)
    # whatever was reached, the splash can be dismissed from here on
    splash.set_progress(progress[1], progress[1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chatterlang_composer",
        description="Build talkpipe workflows by drag and drop.",
    )
    parser.add_argument(
        "workflow",
        nargs="*",
        help="saved workflows (.tpflow) or projects (.tpproject) to open, "
        "each workflow in a tab",
    )
    parser.add_argument(
        "--no-plugins",
        action="store_true",
        help="start without the installed composer plugins",
    )
    parser.add_argument(
        "--no-splash", action="store_true", help="start without the splash screen"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    # Imported after argument parsing so --help and --version need no display
    # (and no PySide6).
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as e:
        print(
            "The ChatterLang Composer is an optional part of talkpipe, and "
            "this installation does not include it: talkpipe was installed "
            "without its 'composer' extra.\n"
            "Nothing is wrong with the installation. To add the Composer:\n\n"
            '    pip install "talkpipe[composer]"\n\n'
            f"(The extra brings PySide6, the desktop toolkit it needs: {e}.)",
            file=sys.stderr,
        )
        return 1

    # Without a display Qt aborts the process with advice to reinstall.
    if (
        sys.platform.startswith("linux")
        and not any(
            os.environ.get(name)
            for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")
        )
        and os.environ.get("XDG_SESSION_TYPE") != "wayland"
    ):
        print(
            "The ChatterLang Composer is a desktop application and found no "
            "display to open its window on: neither DISPLAY nor "
            "WAYLAND_DISPLAY is set, as in a remote shell or a container.\n"
            "Start it from a desktop session, or over SSH with X forwarding "
            "(ssh -X).\n"
            "Pipelines themselves need no display: chatterlang_script runs a "
            "script and chatterlang_serve serves one.",
            file=sys.stderr,
        )
        return 1

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("talkpipe composer")
    from talkpipe.app.composer.ui import theme

    theme.use_light_colours()
    splash = None
    shown = time.monotonic()
    if not args.no_splash:
        from talkpipe.app.composer.ui.splash import MINIMUM_MS, Splash

        # up before the window's code is even imported
        splash = Splash(__version__)
        splash.show()
        app.processEvents()  # it is on the screen from here on
        to_front(splash)
        _read_components(app, splash)
    from talkpipe.app.composer.model import WorkflowError
    from talkpipe.app.composer.ui.main_window import MainWindow

    window = MainWindow(load_plugins=not args.no_plugins)
    for name in args.workflow:
        try:
            window.open_file(name)
        except WorkflowError as e:
            QMessageBox.warning(window, "Could not open", str(e))
    window.show()
    app.processEvents()
    to_front(window)
    if splash is not None:
        splash.raise_()  # still over the window until it closes
        # the time spent reading the components counts towards its minimum
        waited = round((time.monotonic() - shown) * 1000)
        splash.finish_after(window, max(0, MINIMUM_MS - waited))
    # the files were opened before the window had its size: fit the one in
    # front now, the others when their tabs are first shown
    QTimer.singleShot(0, window.fit_opened)
    return int(app.exec())


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
