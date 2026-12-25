"""Which language model? Asked when a step needs one and none is set."""

from __future__ import annotations

import html
from importlib.util import find_spec

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.ui.model_choices import MODEL_LISTS

_ROLE = Qt.ItemDataRole.UserRole
_KIND = "completion"
#: The packages by which talkpipe reaches a provider; its extras are called the same.
_PROVIDERS = {"ollama": "Ollama", "openai": "OpenAI", "anthropic": "Anthropic"}


def lacking() -> str:
    """Which providers this installation cannot reach, whatever the settings say."""
    names = [name for name in _PROVIDERS if find_spec(name) is None]
    if not names:
        return ""
    return (
        f" This talkpipe lacks the package for {', '.join(_PROVIDERS[n] for n in names)}"
        f': pip install "talkpipe[{",".join(names)}]" adds it.'
    )


class ChooseModel(QDialog):
    def __init__(self, step: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Which language model?")
        about = QLabel(
            f"<b>{html.escape(step)}</b> asks a language model. Choose the one to "
            "use: the text the step reads is sent to it, one item after another."
        )
        about.setWordWrap(True)
        self.models = QListWidget()
        self.models.itemDoubleClicked.connect(lambda _: self.accept())
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        self.again = QPushButton("Look again")
        self.again.clicked.connect(self._look_again)
        self.always = QCheckBox(
            "Use it for every step from now on (saved in talkpipe's settings)"
        )
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.use = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.use.setText("Use this model")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.models.currentItemChanged.connect(
            lambda *_: self.use.setEnabled(bool(self.models.currentItem()))
        )
        layout = QVBoxLayout(self)
        for widget in (about, self.models, self.note, self.again, self.always):
            layout.addWidget(widget)
        layout.addWidget(self.buttons)
        self.resize(520, 420)
        MODEL_LISTS.listed.connect(self._fill)
        self._fill()

    def chosen(self) -> tuple[str, str]:
        """The model and its source; empty when none is chosen."""
        chosen = self.models.selectedItems()
        if not chosen:
            return "", ""
        source, model = chosen[0].data(_ROLE)
        return model, source

    def _look_again(self) -> None:
        MODEL_LISTS.forget("", _KIND)
        self._fill()

    def _fill(self, *_listed: str) -> None:
        self.models.clear()
        found = MODEL_LISTS.get("", _KIND)
        if isinstance(found, list):  # eliza answers from a script, not the text
            found = [pair for pair in found if pair[0] != "eliza"]
        self.use.setEnabled(False)
        self.again.setVisible(found is not None)
        if found is None:
            self.note.setText("Looking for the models this computer can reach…")
            return
        if isinstance(found, str) or not found:
            why = f" ({found})" if found else ""
            self.note.setText(
                "No model answered. To run one on this computer, install Ollama from "
                "ollama.com and get a model with it (ollama pull llama3.2), then look "
                "again. For a model on another computer or from a company, give its "
                f"address or key in Edit ▸ Settings.{lacking()}{why}"
            )
            return
        for source, model in found:
            away = source in ("openai", "anthropic") or "cloud" in model.split(":")[-1]
            item = QListWidgetItem(
                f"{model}   ({source}{', on the internet' if away else ''})"
            )
            item.setData(_ROLE, (source, model))
            self.models.addItem(item)
        self.note.setText(
            "Larger models are usually right more often, and slower. With one marked "
            "<b>on the internet</b>, your text leaves your network."
        )
