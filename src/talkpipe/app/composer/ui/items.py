"""The rows at the selected step: before it and after it."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.items import (
    StepItems,
    emptied,
    how_many,
    numbers_as_text,
    some_not_numbers,
)
from talkpipe.app.composer.ui.dialogs import with_ending
from talkpipe.app.composer.ui.items_table import ItemsTable
from talkpipe.app.items_app import write_rows
from talkpipe.pipe.values import is_blank, is_number

NOT_RUN = (
    "Press <b>▶ Run</b> to see the items before and after each step here. "
    "Click a step to look at it."
)


def no_conditions(said: Sequence[str]) -> list[str]:
    """Without how many items a condition left out."""
    return [s for s in said if " left out: only where " not in s]


class ItemsPane(QWidget):
    """Before and After for the selected step."""

    #: Numbers written as text were asked to be read as numbers: the column.
    numbers_wanted = Signal(str)
    #: Run again from the selected step, with the rows already there.
    run_from_here = Signal()
    #: The line under the column names was said to be units: leave it out.
    units_found = Signal()
    #: Mend what the step stopped at or warned about: how, and the field.
    repair_wanted = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self._column = ""
        self._repair: tuple[str, str] | None = None
        self.step = QLabel()
        self.step.setTextFormat(Qt.TextFormat.RichText)
        self.buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        top = QHBoxLayout()
        top.setSpacing(0)
        for name, tip in (
            ("Before", "The items this step was given"),
            ("After", "The items this step passed on"),
        ):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, n=name: self.show_view(n))
            group.addButton(button)
            top.addWidget(button)
            self.buttons[name] = button
        top.addSpacing(10)
        top.addWidget(self.step, 1)
        self.again = QPushButton("▶ Run from this step")
        self.again.setToolTip(
            "Use the items already read before this step, and run only this step "
            "and the ones after it (F8)"
        )
        self.again.clicked.connect(self.run_from_here)
        top.addWidget(self.again)
        self.save = QPushButton("Save as CSV…")
        self.save.setToolTip(
            "Save the items on show as a table for Excel. Ctrl+C copies them."
        )
        self.save.clicked.connect(self._save)
        top.addSpacing(6)
        top.addWidget(self.save)

        self.note = QLabel()
        self.note.setObjectName("warning")
        self.note.setWordWrap(True)
        self.fix = QPushButton()
        self.fix.setObjectName("suggest")
        self.fix.clicked.connect(self._mend)
        noted = QHBoxLayout()
        noted.addWidget(self.note, 1)
        noted.addWidget(self.fix)
        self.before = ItemsTable()
        self.after = ItemsTable()
        self.empty = QLabel(NOT_RUN)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.pages = QStackedWidget()
        for page in (self.empty, self.before, self.after):
            self.pages.addWidget(page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.addLayout(top)
        layout.addLayout(noted)
        layout.addWidget(self.pages, 1)
        self.view = "After"
        #: The step shown reads a table, so a line of units can be left out.
        self.reads_table = False
        #: What an empty value means after the step shown, if it says something.
        self.blank_means = ""
        #: The field the step shown reads, if it names one.
        self.reads = ""
        #: What makes the numbers of the step shown doubtful, if anything does.
        self.caution = ""
        self._on_show: StepItems | None = None
        self._given: tuple[Any, ...] = ()
        #: A run is under way, so more may still come.
        self.running = False
        #: The step on show is one the user kept.
        self.own_step = False
        self._earlier: list[str] = []
        self.show_step("", None, None)

    def show_view(self, name: str) -> None:
        self.view = name
        self._show(*self._given)

    def _mend(self) -> None:
        if self._repair is not None:
            self.repair_wanted.emit(*self._repair)
        elif self._column:
            self.numbers_wanted.emit(self._column)
        else:
            self.units_found.emit()

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the items", "items.csv", "CSV (*.csv)"
        )
        if path := with_ending(self, path, ".csv"):
            try:
                self.save_to(path)
            except OSError as e:
                QMessageBox.warning(self, "Could not save", str(e))

    def save_to(self, path: str) -> None:
        """Save the items on show as CSV."""
        if self._on_show is None:
            return
        rows = self._on_show.rows
        with open(path, "w", newline="", encoding="utf-8") as f:
            write_rows(rows, f)
        said = f"Saved {how_many(len(rows))} in {Path(path).name}."
        if self._on_show.partial:
            said += " The run was stopped, so they may not be all there are."
        if len(rows) < self._on_show.count:
            said += (
                f" There are {self._on_show.count:,}, and only the first are kept to "
                "show. For all of them, add a step that writes the file."
            )
        self._warn(said)

    def show_step(
        self,
        title: str,
        came_in: StepItems | None,
        came_out: StepItems | None,
        can_restart: str = "",
        sample: str = "",
        earlier: Sequence[str] = (),
    ) -> None:
        """Show a step's rows. ``can_restart`` is why a run cannot start
        here, ``sample`` what to say when the run was of some of the rows only,
        ``earlier`` what the steps before the last one left out."""
        if not self.own_step and came_out is not None:
            # the numbers in and out say it, and the condition is on the card
            came_out = replace(came_out, warned=no_conditions(came_out.warned))
        self._given = (title, came_in, came_out, can_restart, sample)
        self._earlier = list(earlier)
        self._show(*self._given)

    def _show(
        self,
        title: str,
        came_in: StepItems | None,
        came_out: StepItems | None,
        can_restart: str,
        sample: str,
    ) -> None:
        ran = came_out is not None or came_in is not None
        for name, button in self.buttons.items():
            button.setEnabled(ran)
            button.setChecked(name == self.view)
        self.again.setVisible(ran and not can_restart)
        self._on_show = None
        self._repair = None
        self.save.setVisible(False)
        self.note.setVisible(False)
        self.fix.setVisible(False)
        if not ran:
            self.step.setText("")
            self.empty.setText(NOT_RUN)
            self.pages.setCurrentWidget(self.empty)
            return
        text = f"<b>{html.escape(title)}</b>"
        if came_in is not None and came_out is not None:
            text += f": {how_many(came_in.count)} in, {how_many(came_out.count)} out"
        elif came_out is not None:
            text += f": {how_many(came_out.count)}"
        else:
            text += ": not run yet"
        if sample and came_out is not None:
            text += f' <span style="color:#6b7280">· {sample}</span>'
        if came_out is not None and came_out.stale:
            text += ' <span style="color:#6b7280">· from before your last change</span>'
        elif came_out is not None and came_out.partial:
            text += (
                ' <span style="color:#b91c1c">· the run was stopped: there may be '
                "more</span>"
            )
        self.step.setText(text)
        old = came_in.columns if came_in is not None else None
        now = came_out.columns if came_out is not None else []
        new = [n for n in now if old is not None and n not in old]
        if came_out is not None and came_out.failed:
            why = f"This step stopped: {came_out.failed}"
            if self.own_step and "There is no field" in came_out.failed:
                why += (
                    " This is a step of your own: if the field is not one of its "
                    "settings, double-click its card to change it there."
                )
            self._warn(why, bad=True)
            self._offer_repair(came_out.failed)
        shown = came_in if self.view == "Before" else came_out
        if shown is None or not shown.count:
            why = "The first step has nothing before it."
            if self.view != "Before" and came_out is None:
                why = "This step has not run yet. Press <b>▶ Run</b>."
            elif shown is not None or self.view != "Before":
                why = "No items came out of this step."
                if self.running:
                    why = (
                        "Running. No items have come out of this step yet. A step "
                        "that needs all items, such as a sort, waits for the last one."
                    )
            self.empty.setText(why)
            self.pages.setCurrentWidget(self.empty)
            return
        table = self.before if shown is came_in else self.after
        # a step that makes new rows (a summary) has only new columns
        marks = new if shown is came_out and set(now) & set(old or ()) else []
        table.show_rows(shown.rows, new=marks)
        if marks:  # what the step added, else out of sight on the right
            first = table.table.index(0, shown.columns.index(marks[0]))
            table.scrollTo(first)
        self.pages.setCurrentWidget(table)
        self._on_show = shown
        self.save.setVisible(True)
        # of a part of the items, "every" and "none" would be wrong
        if came_out is None or not (came_out.failed or came_out.partial):
            self._look_for_trouble(shown, came_in)
            self._add_to_note(shown, came_in)

    def _offer_repair(self, said: str) -> None:
        """A button for what a step stopped at or warned about, when there is
        one thing to do about it."""
        found = re.match(r"'([^']+)' ", said)
        if found is None:
            return
        name = found.group(1)
        self.fix.setMenu(None)  # type: ignore[arg-type]  # which takes it away
        entry = re.search(r"[+-]?\d[\d.]*,[\d.,]*", said)
        if "comma to thousands" in said and entry is not None:
            self._ask_comma(name, entry.group())
            return
        if 'Set "otherwise" to "blank"' in said:
            self._repair, text = ("blank", name), "Leave such entries empty"
        elif '"Read as numbers" step' in said:
            self._repair, text = ("numbers", name), f"Read '{name}' as numbers first"
        elif "differ only in capitals" in said:
            self._repair, text = ("spelling", name), "Make them the same"
        else:
            return
        self.fix.setText(text)
        self.fix.setVisible(True)

    def _ask_comma(self, name: str, entry: str) -> None:
        """Only the user knows what a comma means: a button for each."""
        menu = QMenu(self.fix)
        for how, means in (
            ("decimal", entry.replace(".", "").replace(",", ".")),
            ("thousands", entry.replace(",", "")),
        ):
            menu.addAction(
                f"{entry} is {means}",
                partial(self.repair_wanted.emit, how, name),
            )
        self.fix.setText("What does the comma mean?")
        self.fix.setMenu(menu)
        self.fix.setVisible(True)

    def _warn(self, text: str, bad: bool = False) -> None:
        self.note.setObjectName("issue" if bad else "warning")
        self.note.setStyleSheet("")  # the style follows the name again
        self.note.setText(text)
        self.note.setVisible(True)

    def _add_to_note(self, shown: StepItems, came_in: StepItems | None) -> None:
        """What must not be missed whatever else there is to say."""
        said = [self.caution] if self.caution else []
        now = shown.columns
        made = shown is not came_in
        old = came_in.columns if came_in is not None else shown.columns
        nothing = [
            name
            for name in shown.columns
            if made
            and name not in old
            and all(is_blank(r.get(name)) for r in shown.rows)
        ]
        unread = 0
        if made and came_in is not None and self.blank_means and self.reads in old:
            unread = sum(is_blank(r.get(self.reads)) for r in came_in.rows)
        if unread:
            said.append(f"'{self.reads}' was empty in {how_many(unread)} it read.")
        if nothing and nothing != ["check"]:
            names = ", ".join(f"'{n}'" for n in nothing if n != "check")
            said.append(f"{names} is empty in every item. {self.blank_means}".strip())
        doubts = sum(bool(r.get("check")) for r in shown.rows)
        facts = made and "check" in shown.columns and "sentence" in " ".join(now)
        for name in now if facts else ():
            none = sum(is_blank(r.get(name)) for r in shown.rows)
            if f"{name}: sentence" in now and 0 < none < len(shown.rows):
                said.append(f"No '{name}' was found in {how_many(none)}.")
        if facts:
            said.append(
                "'check' only looks whether the words are in the text, not whether "
                "the answer is the right one: read the sentences."
            )
        if facts and doubts:
            said.append(
                f"{how_many(doubts)} of {len(shown.rows)} "
                f"{'has' if doubts == 1 else 'have'} something to look at: see 'check'."
            )
        left_out = shown.rows[0].get("left_out") if "checked" in shown.columns else 0
        wrong = "checked" in shown.columns and shown.rows[0].get("right", 0)
        if made and wrong is not False and wrong < (shown.rows[0].get("of") or 0):
            said.append("To see which ones are wrong, set 'show' to wrong.")
        if made and left_out:
            said.append(
                f"{how_many(left_out)} had no known answer and "
                f"{'was' if left_out == 1 else 'were'} left out of the count."
            )
        alike = [w for w in shown.warned if "differ only in capitals" in w]
        if made and alike:
            said[:0] = [f"{w.rstrip('.')}." for w in alike]
            self.fix.setVisible(False)
            self._offer_repair(alike[0])
        elif made and not self.note.text().startswith("This step emptied"):
            said += [f"{w.rstrip('.')}." for w in shown.warned]
        earlier = ["Before this:", *self._earlier] if made and self._earlier else []
        if said or earlier:
            other = [self.note.text()] if self.note.isVisibleTo(self) else []
            self._warn(" ".join([*said, *other, *earlier]))

    def _look_for_trouble(self, shown: StepItems, came_in: StepItems | None) -> None:
        self._column = ""
        if came_in is not None and shown is not came_in:
            column, gone = emptied(came_in.rows, shown.rows)
            if gone:
                self._warn(
                    f"This step emptied '{column}' in {how_many(len(gone))}, where "
                    "it was not a number: "
                    + ", ".join(f"'{g[:40]}'" for g in dict.fromkeys(gone[:5]))
                    + ". Those items are left out of averages."
                )
                return
        texts = numbers_as_text(shown.rows)
        # an identifier is a number too: say it, do not insist
        if texts:
            self._column = texts[0]
            self._warn(
                f"'{texts[0]}' holds numbers written as text. To average or sort by "
                "it, read it as numbers first."
            )
            self.fix.setText(f"Read '{texts[0]}' as numbers")
            self.fix.setVisible(True)
            return
        for name in shown.columns:
            odd = some_not_numbers(shown.rows, name)
            if odd:
                first = shown.rows[0].get(name)
                if self.reads_table and len(odd) == 1 and str(first) == odd[0]:
                    self._warn(
                        f"'{name}' has '{odd[0][:40]}' in the first item, which looks "
                        "like a unit, so the whole field stayed text."
                    )
                    self.fix.setText("Leave out that line")
                    self.fix.setVisible(True)
                    return
                self._warn(
                    f"'{name}' is nearly all numbers, but {how_many(len(odd))} "
                    f"{'holds' if len(odd) == 1 else 'hold'} something else, such as '{odd[0][:40]}', so the whole "
                    "field stayed text."
                )
                return
        blank = {
            name: sum(row.get(name) is None for row in shown.rows)
            for name in shown.columns
        }
        most = max(blank, key=lambda n: blank[n], default="")
        if most and 0 < blank[most] < len(shown.rows):
            numbers = any(is_number(row.get(most)) for row in shown.rows)
            self._warn(
                f"'{most}' is empty in {how_many(blank[most])}."
                + (
                    " Empty values are left out of averages, not counted as zero."
                    if numbers
                    else f" {self.blank_means}"
                    if self.blank_means and came_in and most not in came_in.columns
                    else ""
                )
            )
