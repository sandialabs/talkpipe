"""Regenerate docs/api-reference/images/chatterlang-composer.png: ``python docs/api-reference/images/make_composer_screenshot.py``.

Renders offscreen, so it works without a display.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QApplication

from talkpipe.app.composer.ui.canvas import NodeItem
from talkpipe.app.composer.ui.main_window import MainWindow

SCRIPT = """
INPUT FROM echo[data="reports/q3.pdf,reports/q4.pdf"]
| readFile
| splitText[field="content", set_as="chunk", criteria=800]
| @passages;
INPUT FROM @passages
| llmScore[field="chunk", set_as="rating", system_prompt="Score 0-10: does this passage describe a supply-chain risk?"]
| gt[field="rating.score", n=6]
| print[field_list="source,rating.explanation"];
INPUT FROM @passages
| llmEmbed[field="chunk", set_as="vector"]
| toDict[field_list="chunk,source,vector"]
| addToLanceDB[path="./risk_index", table_name="passages", vector_field="vector"]
"""


def main() -> None:
    target = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else "docs/api-reference/images/chatterlang-composer.png"
    )
    app = QApplication([])
    window = MainWindow()
    window.confirm_discard = False
    window.resize(1720, 1010)
    window.show()
    app.processEvents()
    window.resizeDocks([window.docks["Workflow"]], [255], Qt.Orientation.Vertical)
    app.processEvents()
    window.import_script(SCRIPT)
    window.rename_tab("supply-chain risks")
    window.new_tab()  # a second workflow, behind the one shown
    window.show_tab(window.tabs_open()[0])
    store = window.workflow.chains()[2][3]  # addToLanceDB
    window.scene.select(store.id)
    window.picker.search.setText("search")
    window.picker.show_component("segment", "searchLanceDB")
    window.docks["Selected step"].raise_()
    window.resizeDocks(
        [window.docks["Components"], window.docks["Selected step"]],
        [270, 330],
        Qt.Orientation.Horizontal,
    )
    window.dirty = False
    window._update_title()
    window.show()
    for _ in range(3):
        app.processEvents()
    # fit the steps to the canvas, enlarging as well as shrinking
    view = window.view
    view.resetTransform()
    bounds = QRectF()
    for item in view.scene().items():
        if isinstance(item, NodeItem):
            bounds = bounds.united(item.sceneBoundingRect())
    bounds = bounds.adjusted(-30, -30, 30, 30)
    shown = view.viewport().rect()
    factor = min(shown.width() / bounds.width(), shown.height() / bounds.height())
    view.scale(factor, factor)
    view.centerOn(bounds.center())
    app.processEvents()
    window.grab().save(str(target))
    window.close()


if __name__ == "__main__":
    main()
