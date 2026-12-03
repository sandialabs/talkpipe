"""Regenerate docs/api-reference/images/chatterlang-composer.png: ``python docs/api-reference/images/make_composer_screenshot.py``.

Renders offscreen, so it works without a display.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from talkpipe.app.composer.ui.main_window import MainWindow

SCRIPT = """
INPUT FROM echo[data="handbook.pdf,policies.docx"]
| readFile
| splitText[field="content", set_as="chunk", criteria=800]
| llmEmbed[field="chunk", set_as="vector"]
| addToLanceDB[path="./kb", table_name="docs", vector_field="vector"];
INPUT FROM prompt
| llmEmbed
| searchLanceDB[path="./kb", table_name="docs", limit=4]
| llmPrompt[system_prompt="Answer from these passages only."]
| print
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
    window.resize(1560, 820)
    window.show()
    app.processEvents()
    window.import_script(SCRIPT)
    embed = window.workflow.chains()[1][1]
    window.scene.select(embed.id)
    window.picker.search.setText("search")
    window.picker.show_component("segment", "searchLanceDB")
    window.dirty = False
    window._update_title()
    window.show()
    for _ in range(3):
        app.processEvents()
    window.view.zoom_to_fit()
    app.processEvents()
    window.grab().save(str(target))
    window.close()


if __name__ == "__main__":
    main()
