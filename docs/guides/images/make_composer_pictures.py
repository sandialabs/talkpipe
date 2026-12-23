"""Regenerate the pictures of the Composer: ``python docs/guides/images/make_composer_pictures.py``.

Follows docs/guides/composer-from-data-to-code.md without a display. The last
picture needs a language model: name one with ``--model`` and ``--source``.
Without, it is left as it is.
"""

from __future__ import annotations

import argparse
import os
import tempfile
import time
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["HOME"] = tempfile.mkdtemp()  # nothing of yours is changed or shown

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from talkpipe.app.composer import examples
from talkpipe.app.composer.builtin import export
from talkpipe.app.composer.ui.main_window import MainWindow

HERE = Path(__file__).parent
REFERENCE = HERE.parent.parent / "api-reference/images/chatterlang-composer.png"
app = QApplication([])


def settle(done: Callable[[], bool] = lambda: True, seconds: float = 600) -> None:
    end = time.monotonic() + seconds
    pause = time.monotonic() + 0.4
    while not done() or time.monotonic() < pause:
        assert time.monotonic() < end, "it took too long"
        app.processEvents()
        time.sleep(0.01)


def picture(widget: QWidget, name: str | Path) -> None:
    settle()
    widget.grab().save(str(HERE / name))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--source")
    args = parser.parse_args()

    window = MainWindow(load_plugins=False)
    window.confirm_discard = False
    window.resize(1360, 850)
    window.show()
    settle()
    window.resizeDocks([window.docks["Workflow"]], [270], Qt.Orientation.Vertical)
    export.plugin(window.composer)
    bench = window.workbench

    def run() -> None:
        window.run()
        settle(lambda: not window.runner.is_running())

    picture(window, "composer-1-start.png")

    # not where this checkout is: the path is in a picture
    table_folder = Path(os.environ["HOME"])
    table = table_folder / "tensile.csv"
    table.write_bytes((files(examples) / "tensile.csv").read_bytes())
    bench.open_table(str(table))
    picture(bench.dialog, "composer-2-table.png")
    bench.dialog.accept()
    settle()

    composer = window.composer
    table = window.scene.selected_node().id
    keep = composer.add_step(
        "keepWhere",
        after=table,
        params={"field": "Yield MPa", "compare": ">", "value": 850},
    )
    composer.add_step(
        "summarizeBy",
        after=keep,
        params={"by": "Heat treatment", "value": "Yield MPa"},
    )
    window.fit_action.trigger()
    run()
    window.scene.select(keep)
    picture(window, "composer-3-rows.png")
    picture(window, REFERENCE)

    window.scene.clearSelection()
    bench.keep()
    dialog = bench.dialog
    dialog.name.setText("Strong specimens")
    dialog.about.setText("Mean yield of the strong specimens, by heat treatment.")
    tick, called, about = dialog.settings.rows[2]
    tick.setChecked(True)
    called.setText("limit")
    about.setText("The least yield, in MPa")
    picture(dialog, "composer-4-keep.png")
    dialog.accept()
    run()

    window.use_action.trigger()
    [dock] = window.composer.panes()
    dock.widget().name.setText("strong_mean")
    picture(window, "composer-5-use.png")

    if args.model:
        bench.open_example(len(examples.EXAMPLES) - 1)
        source, node, compared = window.workflow.chains()[0]
        tickets = table_folder / "tickets.csv"
        tickets.write_bytes((files(examples) / "tickets.csv").read_bytes())
        composer.set_params(source.id, {"path": str(tickets)})
        composer.set_params(node.id, {"model": args.model, "source": args.source})
        run()
        window.scene.select(compared.id)
        picture(window, "composer-6-compare.png")
    window.close()


if __name__ == "__main__":
    main()
