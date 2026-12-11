"""The help window: a list of short pages and the page chosen."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer import help as pages

_NAME = Qt.ItemDataRole.UserRole


class HelpWindow(QDialog):
    """Stays open beside the composer; it does not block it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("talkpipe composer help")
        self.resize(900, 640)
        self.setModal(False)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the help")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.find_next)

        self.topics = QTreeWidget()
        self.topics.setHeaderHidden(True)
        self._items: dict[str, QTreeWidgetItem] = {}
        groups: dict[str, QTreeWidgetItem] = {}
        for group, name, title in pages.TOPICS:
            if group not in groups:
                parent_item = QTreeWidgetItem(self.topics, [group])
                bold = QFont(parent_item.font(0))
                bold.setBold(True)
                parent_item.setFont(0, bold)
                parent_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                groups[group] = parent_item
            item = QTreeWidgetItem(groups[group], [title])
            item.setData(0, _NAME, name)
            self._items[name] = item
        self.topics.expandAll()
        self.topics.currentItemChanged.connect(self._chosen)

        self.page = QTextBrowser()
        self.page.setOpenLinks(False)
        self.page.anchorClicked.connect(self.follow)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        self.page.document().setDefaultStyleSheet(
            f"code, pre {{ font-family: '{mono}'; background: #eef1f5; }}"
            "h1 { font-size: x-large; } h2 { font-size: large; }"
            "a { color: #1a73e8; }"
        )
        self.page.document().setDocumentMargin(16)

        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.topics, 1)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.page)
        split.setStretchFactor(1, 1)
        split.setSizes([240, 660])
        layout = QHBoxLayout(self)
        layout.addWidget(split)

        #: Every page in lower case, read once rather than at each keystroke.
        self._searched = {
            name: f"{title}\n{pages.text(name)}".lower()
            for _group, name, title in pages.TOPICS
        }
        self.name = ""
        self.show_topic(pages.TOPICS[0][1])

    def show_topic(self, name: str) -> None:
        """Show the page called ``name``; an unknown name changes nothing."""
        item = self._items.get(name)
        if item is None:
            return
        if self.topics.currentItem() is not item:
            self.topics.setCurrentItem(item)  # which calls back here
            return
        self.name = name
        self.page.setMarkdown(pages.text(name))
        self._highlight()

    def _chosen(self, item: QTreeWidgetItem | None, _before: object = None) -> None:
        name = item.data(0, _NAME) if item is not None else None
        if name:
            self.show_topic(name)

    def follow(self, url: QUrl) -> None:
        """A link in a page: another page, or a web address."""
        if url.scheme() == "topic":
            self.show_topic(url.path() or url.host())
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)

    def matching(self, words: str) -> list[str]:
        """The pages that contain every word of ``words``, in reading order."""
        wanted = words.lower().split()
        return [
            n for n, page in self._searched.items() if all(w in page for w in wanted)
        ]

    def _filter(self, words: str) -> None:
        found = self.matching(words)
        for name, item in self._items.items():
            item.setHidden(name not in found)
        if found and self.name not in found:
            self.show_topic(found[0])
        else:
            self._highlight()

    def _highlight(self) -> None:
        """Go to the first place the page has the search's first word."""
        self.page.moveCursor(self.page.textCursor().MoveOperation.Start)
        words = self.search.text().split()
        if words:
            self.page.find(words[0])

    def find_next(self) -> None:
        words = self.search.text().split()
        if words and not self.page.find(words[0]):
            self._highlight()  # past the last one: back to the first
