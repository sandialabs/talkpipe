"""Entry point: ``chatterlang_composer [workflow.tpflow]``."""

from __future__ import annotations

import argparse
import sys

from talkpipe.app.composer import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chatterlang_composer",
        description="Build talkpipe workflows by drag and drop.",
    )
    parser.add_argument(
        "workflow", nargs="?", help="a saved workflow (.tpflow) to open"
    )
    parser.add_argument(
        "--no-plugins",
        action="store_true",
        help="start without the installed composer plugins",
    )
    parser.add_argument(
        "--no-splash",
        action="store_true",
        help="start without the splash screen",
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
            "chatterlang_composer needs PySide6, which is not installed "
            f'({e}).\nInstall it with:  pip install "talkpipe[composer]"',
            file=sys.stderr,
        )
        return 1

    from talkpipe.app.composer.model import WorkflowError
    from talkpipe.app.composer.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("talkpipe composer")
    from talkpipe.app.composer.ui import theme

    theme.use_light_colours()
    splash = None
    if not args.no_splash:
        from talkpipe.app.composer.ui.splash import Splash

        # up before the window is built: loading the components takes a moment
        splash = Splash(__version__)
        splash.show()
        app.processEvents()
    window = MainWindow(load_plugins=not args.no_plugins)
    if args.workflow:
        try:
            window.load(args.workflow)
        except WorkflowError as e:
            QMessageBox.warning(window, "Could not open", str(e))
    window.show()
    if splash is not None:
        splash.finish_after(window)
    # the file was opened before the window had its size: fit it now
    QTimer.singleShot(0, window.view.zoom_to_fit)
    return int(app.exec())


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
