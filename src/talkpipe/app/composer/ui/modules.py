"""The Modules panel: the extra module files in use, and what became of each.

The panel shows what it is given and says what the user asked for; the
window attaches, removes and loads.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal, SignalInstance
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.ui import theme
from talkpipe.app.composer.ui.dialogs import MODULE_FILTER

#: What File ▸ New Module writes: a segment and a source to start from.
MODULE_TEMPLATE = '''"""Components of my own for talkpipe.

Each function below is a component the composer lists. Change them, add
more, save the file and go back to the composer: it loads the file again.
"""

from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe import register_segment, register_source, segment, source

# The annotations are read by talkpipe, not only by a type checker:
# - the items a segment takes (Iterable[...]) and what a component emits
#   (Iterator[...]) are its declared input and output, which is how the
#   composer marks where it fits. Any takes, or promises, anything.
# - a parameter's type decides its field in the step's form, and the text
#   in Annotated[...] is the hint shown beside it.


@register_segment("shout")
@segment()
def shout(
    items: Iterable[Any],
    suffix: Annotated[str, "Text added to the end of each item"] = "!",
) -> Iterator[str]:
    """Upper-case each item."""
    for item in items:
        yield str(item).upper() + suffix


@register_source("countTo")
@source()
def count_to(
    limit: Annotated[int, "The last number to emit"] = 3,
) -> Iterator[int]:
    """Emit the numbers from 1 to limit."""
    yield from range(1, limit + 1)
'''

#: What "Write a step for it" starts from.
STEP_TEMPLATE = '''"""A step of my own for talkpipe."""

from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe import register_segment, segment


@register_segment("{name}")
@segment()
def {name}(
    items: Iterable[Any],
    column: Annotated[str, "The column to work on"] = "",
) -> Iterator[Any]:
    """{about}."""
    for item in items:
        # item is a row: a dict from column name to value
        yield item
'''

_PATH_ROLE = Qt.ItemDataRole.UserRole


@dataclass(frozen=True)
class ModuleRow:
    """One module file as the panel shows it."""

    path: str
    #: Global (Settings): loaded whatever project is open, not only in this one.
    everywhere: bool
    status: str
    #: The colour of the status mark: a key of ``theme.FIT_COLOURS``.
    shade: str = "yes"
    components: str = ""
    #: More about the status, shown when the pointer rests on the row.
    detail: str = ""
    #: The user declined to load it when the file naming it was opened.
    declined: bool = False


class ModulesPanel(QWidget):
    """The module files in use, with what to do about them."""

    new_requested = Signal()
    attach_requested = Signal(list)
    remove_requested = Signal(list)
    edit_requested = Signal(list)
    reload_requested = Signal()
    #: The files, and whether they are to be global from now on.
    scope_requested = Signal(list, bool)
    #: Load the modules declined when the file naming them was opened.
    load_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Scope", "Status", "Components"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.tree.itemSelectionChanged.connect(self._update_actions)

        def selected(signal: SignalInstance) -> Callable[[], None]:
            return lambda: signal.emit(self.selected())

        self.new_action = self._action(
            "New…", self.new_requested.emit, "Start a module file from a template"
        )
        self.attach_action = self._action(
            "Attach…", self.browse, "Use module files you already have"
        )
        self.remove_action = self._action(
            "Remove",
            selected(self.remove_requested),
            "Stop using the selected files. The files themselves stay.",
        )
        self.edit_action = self._action(
            "Edit",
            selected(self.edit_requested),
            "Open the selected files in this computer's editor for Python files",
        )
        self.reload_action = self._action(
            "Reload",
            self.reload_requested.emit,
            "Load again the files that have changed. The composer does this "
            "by itself whenever you come back to its window.",
        )
        self.everywhere_action = self._action(
            "Make Global",
            lambda: self.scope_requested.emit(self.selected(), True),
            "Load the selected files whatever project is open (they are kept "
            "in Settings), not only in this one",
        )
        self.here_action = self._action(
            "Keep with This Project",
            lambda: self.scope_requested.emit(self.selected(), False),
            "Save the selected files with this project, and stop loading "
            "them in the others",
        )
        self.load_action = self._action(
            "Load",
            self.load_requested.emit,
            "Load the module files declined when their file was opened",
        )
        row = QHBoxLayout()
        for action in self.tree.actions():
            button = QToolButton()
            button.setDefaultAction(action)
            row.addWidget(button)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(row)
        layout.addWidget(self.tree, 1)
        self.tree.itemDoubleClicked.connect(lambda *_: self.edit_action.trigger())
        self.show_rows([])

    def _action(self, text: str, slot: Callable[[], object], tip: str) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        action.setToolTip(tip)
        self.tree.addAction(action)  # the buttons and the context menu
        return action

    # -- what is shown -----------------------------------------------------

    def rows(self) -> list[ModuleRow]:
        return list(self._rows)

    def show_rows(self, rows: list[ModuleRow]) -> None:
        chosen = set(self.selected())
        self._rows = rows
        self.tree.clear()
        for row in rows:
            name = row.path.replace("\\", "/").rpartition("/")[2]
            scope = "global" if row.everywhere else "this project"
            item = QTreeWidgetItem([name, scope, row.status, row.components])
            item.setData(0, _PATH_ROLE, row.path)
            item.setToolTip(0, row.path)
            item.setIcon(2, theme.dot_icon(theme.FIT_COLOURS[row.shade]))
            for column in (2, 3):
                item.setToolTip(column, row.detail or item.text(column))
            self.tree.addTopLevelItem(item)
            item.setSelected(row.path in chosen)
        for column in range(3):
            self.tree.resizeColumnToContents(column)
        self._update_actions()

    def selected(self) -> list[str]:
        """The paths of the selected rows."""
        return [str(item.data(0, _PATH_ROLE)) for item in self.tree.selectedItems()]

    def select(self, path: str) -> None:
        """Select the row of one file, and only that one."""
        for item in self.tree.findItems("", Qt.MatchFlag.MatchContains):
            item.setSelected(item.data(0, _PATH_ROLE) == path)

    def _update_actions(self) -> None:
        chosen = [row for row in self._rows if row.path in set(self.selected())]
        for action in (self.remove_action, self.edit_action):
            action.setEnabled(bool(chosen))
        self.everywhere_action.setEnabled(any(not r.everywhere for r in chosen))
        self.here_action.setEnabled(any(r.everywhere for r in chosen))
        self.load_action.setVisible(any(row.declined for row in self._rows))

    # -- attaching ---------------------------------------------------------

    def browse(self) -> None:
        chosen, _ = QFileDialog.getOpenFileNames(
            self, "Attach module files", "", MODULE_FILTER
        )
        if chosen:
            self.attach_requested.emit(chosen)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._dropped(event)
        if paths:
            event.acceptProposedAction()
            self.attach_requested.emit(paths)

    @staticmethod
    def _dropped(event: QDropEvent) -> list[str]:
        """The Python files among what is being dragged in."""
        files = [url.toLocalFile() for url in event.mimeData().urls()]
        return [path for path in files if path.endswith(".py")]
