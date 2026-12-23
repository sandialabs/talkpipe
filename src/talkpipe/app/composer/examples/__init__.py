"""Worked examples to open from the start page, each with a file of its own."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True)
class Example:
    title: str
    about: str
    #: The workflow, with ``{file}`` where its data is.
    script: str
    file: str

    def text(self) -> str:
        path = str(files(__name__) / self.file).replace('"', '""')
        return self.script.replace("{file}", path)


EXAMPLES = (
    Example(
        "Average strength by heat treatment",
        "A test machine's CSV, with its own lines above the table and a specimen "
        "that was never measured. No language model.",
        """INPUT FROM readTable[path="{file}", header_row=5]
| keepWhere[field="Elongation %", compare=">=", value=8]
| summarizeBy[by="Heat treatment", value="Yield MPa"]""",
        "tensile.csv",
    ),
    Example(
        "Sort support tickets, and check how well",
        "Forty short messages that a person has already sorted. A language model "
        "sorts them too, and the last step counts how often the two agree.",
        """INPUT FROM readTable[path="{file}"]
| classify[field="message", labels="billing,bug,access,other", set_as="by_model"]
| compareAnswers[answer="team", given="by_model"]""",
        "tickets.csv",
    ),
)
