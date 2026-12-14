"""Recipes: starter workflows to put on the canvas with one click."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.api import Composer, Recipe, WorkflowError
from talkpipe.app.composer.importer import workflow_from_script

# The first recipes run as they are: no model, no service, no network.
OFFLINE_RECIPES: tuple[Recipe, ...] = (
    Recipe(
        "Filter and format numbers",
        "Needs no model. Keep the multiples of three from 1 to 20, work out "
        "each one's square and print a sentence about it: a filter, a "
        "computed field and a template.",
        "INPUT FROM range[lower=1, upper=21]\n"
        '| lambdaFilter[expression="item % 3 == 0"]\n'
        '| toDict[field_list="_:n"]\n'
        '| lambda[expression="n * n", set_as="square"]\n'
        '| fillTemplate[template="{n} squared is {square}"]\n'
        "| print",
    ),
    Recipe(
        "Tidy and deduplicate text",
        "Needs no model. Collapse runs of spaces, trim and lower-case each "
        "line, then drop the lines already seen. Put your own lines in the "
        "echo step, separated by semicolons.",
        'INPUT FROM echo[data="  Hello,   world! ;hello, world!;Good  '
        'morning", delimiter=";"]\n'
        '| regexReplace[pattern="\\s+", replacement=" "]\n'
        '| lambda[expression="item.strip().lower()"]\n'
        "| distinctBloomFilter[capacity=1000, error_rate=0.01]\n"
        "| print",
    ),
    Recipe(
        "Count words as you type",
        "Needs no model. Type a line under Output and read how many words "
        "it has, then type the next: an interactive workflow to try before "
        "a chat.",
        "INPUT FROM prompt\n"
        '| toDict[field_list="_:text"]\n'
        '| lambda[expression="len(text.split())", set_as="words"]\n'
        '| fillTemplate[template="{words} words: {text}"]\n'
        "| print",
    ),
    Recipe(
        "Find files that mention a word",
        "Needs no model. Read every file a pattern matches (text, Markdown, "
        "PDF, Word) and print the path of each one whose text contains the "
        "word set in the isIn step. Set the pattern in the echo step to "
        "files of your own: a relative one, like docs/*.md, is looked up "
        "from the folder the composer was started in.",
        'INPUT FROM echo[data="docs/*.md"]\n'
        "| listFiles[files_only=True]\n"
        "| readFile\n"
        '| isIn[field="content", value="pipeline"]\n'
        '| print[field_list="source"]',
    ),
    Recipe(
        "Index files for word search",
        "Needs no model. A dialog asks for a folder when you press Run; the "
        "files in it (text, Markdown, PDF, Word) are read and their text is "
        "stored in a full-text index, one SQLite file on disk. The Dashboard "
        "tab, beside Output, counts the files found and the entries indexed "
        "as it goes. Run it once, then use Search your files; run it again "
        "after the files change and each file's entry is replaced.",
        'INPUT FROM askFile[label="Choose a folder of files to index", '
        'directory=True, default="docs"]\n'
        "| listFiles[files_only=True]\n"
        '| showProgress[title="Files found"]\n'
        "| readFile\n"
        '| indexFTS[index_path="./my_text_index", '
        'field_list="content,source,title,id:doc_id"]\n'
        '| showProgress[title="Entries indexed"]\n'
        '| print[field_list="source"]',
    ),
    Recipe(
        "Search your files",
        "Needs no model. Search the index the previous recipe builds: type "
        "words under Output and read which files match, the best first. "
        'Put a phrase in quotes ("data pipeline"), use OR and NOT, or end a '
        "word with * to match its beginning.",
        "INPUT FROM prompt\n"
        '| searchFTS[index_path="./my_text_index", limit=5]\n'
        '| formatItem[field_list="document.title:Title,document.source:File"]\n'
        "| print",
    ),
    Recipe(
        "Two branches side by side",
        "Needs no model. A fork: every item goes to both branches, so the "
        "same text comes out once in capitals and once reversed.",
        'INPUT FROM echo[data="hello world"]\n'
        "| fork(\n"
        '  lambda[expression="item.upper()"],\n'
        '  lambda[expression="item[::-1]"]\n'
        ")\n"
        "| print",
    ),
    Recipe(
        "Double in a loop",
        "Needs no model. A loop and a variable: a number is stored in @n, "
        "doubled five times, then printed.",
        'INPUT FROM echo[data="1"]\n'
        '| cast[cast_type="int"]\n'
        "| @n;\n"
        "LOOP 5 TIMES {\n"
        "  INPUT FROM @n\n"
        "  | scale[multiplier=2]\n"
        "  | @n\n"
        "};\n"
        "INPUT FROM @n\n"
        "| print",
    ),
    Recipe(
        "Greet by name",
        "Needs no model. A step that asks: a dialog wants your name when "
        "you press Run, and the answer goes down the pipeline. From a "
        "command line the question is a typed line; with nobody to ask, the "
        "default answers.",
        'INPUT FROM askText[label="What is your name?", default="world"]\n'
        """| lambda[expression="'Hello, ' + item + '!'"]\n"""
        "| print",
    ),
    Recipe(
        "Pick from a list",
        "Needs no model. Choose one of three styles in a dialog and read "
        "the same words in that style. Put your own choices in the "
        "askChoice step, separated by commas.",
        'INPUT FROM askChoice[options="plain,loud,backwards", '
        'label="How should it be said?", default="plain"]\n'
        """| lambda[expression="'hello world'.upper() if item == 'loud' """
        """else 'hello world'[::-1] if item == 'backwards' """
        """else 'hello world'"]\n"""
        "| print",
    ),
    Recipe(
        "Count the words of a file you choose",
        "Needs no model. A file dialog opens when you press Run; the file "
        "you pick (text, Markdown, PDF, Word) is read and its word count is "
        "put in a table on the Dashboard tab, beside Output.",
        'INPUT FROM askFile[label="Choose a file to count", '
        'patterns="*.md *.txt *.pdf *.docx", default="README.md"]\n'
        "| readFile\n"
        '| toDict[field_list="source,content"]\n'
        '| lambda[expression="len(content.split())", set_as="words"]\n'
        '| showTable[field_list="source,words", title="Word count"]\n'
        '| print[field_list="source,words"]',
    ),
    Recipe(
        "Watch a gauge and a progress bar",
        "Needs no model. Twenty numbers go by, a few each second. Open the "
        "Dashboard tab, beside Output, to see the progress bar fill and the "
        "gauge rise with each number's square.",
        "INPUT FROM range[lower=1, upper=21]\n"
        "| sleep[seconds=0.1]\n"
        '| showProgress[total=20, title="Numbers done"]\n'
        '| lambda[expression="item * item"]\n'
        '| showGauge[low=0, high=400, title="Latest square"]\n'
        "| print",
    ),
    Recipe(
        "Fill a table and save it",
        "Needs no model. Each number and its square becomes a row of a "
        "table on the Dashboard tab; a save dialog then asks where to write "
        "the rows, one to a line. Cancel the dialog and nothing is written.",
        "INPUT FROM range[lower=1, upper=6]\n"
        '| toDict[field_list="_:n"]\n'
        '| lambda[expression="n * n", set_as="square"]\n'
        '| showTable[title="Squares"]\n'
        '| saveAs[label="Save the squares as", patterns="*.txt", '
        'default="./squares.txt"]\n'
        "| print",
    ),
)

RECIPES: tuple[Recipe, ...] = (
    *OFFLINE_RECIPES,
    Recipe(
        "Ask a model",
        "Send one question to a language model and print the answer. Change "
        "the question in the echo step. The model is the one set in Edit ▸ "
        "Settings (default_model_name and default_model_source), or set "
        "model and source on the llmPrompt step.",
        'INPUT FROM echo[data="Why is the sky blue?"]\n'
        '| llmPrompt[system_prompt="Answer in two sentences.", multi_turn=False]\n'
        "| print",
    ),
    Recipe(
        "Chat",
        "A conversation with the model: type a line under Output, read the "
        "reply, type the next. The model remembers the earlier turns.",
        "INPUT FROM prompt\n"
        '| llmPrompt[system_prompt="You are a helpful assistant."]\n'
        "| print",
    ),
    Recipe(
        "Summarize files",
        "Read every file a pattern matches (text, Markdown, PDF, Word) and "
        "print a summary of each. Set the pattern in the echo step to files "
        "of your own.",
        'INPUT FROM echo[data="docs/*.md"]\n'
        "| listFiles[files_only=True]\n"
        "| readFile\n"
        '| llmPrompt[field="content", system_prompt="Summarize this document '
        'in three bullet points.", multi_turn=False]\n'
        "| print",
    ),
    Recipe(
        "Score and keep the best",
        "Have the model score each item from 0 to 10 and pass on only those "
        "that score above a threshold, with the score and its explanation.",
        'INPUT FROM echo[data="Dogs are loyal companions.;The stock market '
        'fell today.;Wolves hunt in packs.", delimiter=";"]\n'
        '| toDict[field_list="_:text"]\n'
        '| llmScore[field="text", set_as="rating", system_prompt="Score from '
        '0 to 10 how closely the text relates to canines."]\n'
        '| gt[field="rating.score", n=5]\n'
        "| print",
    ),
    Recipe(
        "News feed digest",
        "Take the five newest entries of an RSS feed and print a one-line "
        "summary of each. Set the feed's address in the rss step.",
        # one poll, then the run ends: by default rss keeps polling
        'INPUT FROM rss[url="https://example.com/feed.xml", poll_interval_minutes=-1]\n'
        "| firstN[n=5]\n"
        '| llmPrompt[field="summary", system_prompt="Summarize this news '
        'item in one line.", multi_turn=False]\n'
        "| print",
    ),
    Recipe(
        "Index documents for search",
        "Read files, embed their text and store them in a LanceDB index on "
        "disk. Set the pattern in the echo step to files of your own, run "
        "it once, then use Ask your documents. The embedding model "
        "is the one set in Edit ▸ Settings (default_embedding_model_name and "
        "default_embedding_model_source), or set model and source on the "
        "llmEmbed step.",
        'INPUT FROM echo[data="docs/*.md"]\n'
        "| listFiles[files_only=True]\n"
        "| readFile\n"
        '| llmEmbed[field="content", set_as="vector"]\n'
        '| addToLanceDB[path="./my_index", table_name="docs", '
        'doc_id_field="id", metadata_field_list="content,source,title"]\n'
        '| print[field_list="source"]',
    ),
    Recipe(
        "Ask your documents",
        "Answer questions from the index the previous recipe builds: type a "
        "question under Output. The answer names the documents it drew on. "
        "It uses the embedding and language models set in Edit ▸ Settings.",
        # the RAG segments work on a dictionary item, so the question is wrapped
        "INPUT FROM prompt\n"
        '| toDict[field_list="_:text"]\n'
        '| ragToText[path="./my_index", table_name="docs", content_field="text"]\n'
        "| print",
    ),
    Recipe(
        "Two prompts side by side",
        "A fork: every item goes to both branches, so the same question is "
        "answered in two styles.",
        'INPUT FROM echo[data="Explain what a pipeline is."]\n'
        "| fork(\n"
        '  llmPrompt[system_prompt="Answer for a five-year-old.", '
        "multi_turn=False],\n"
        '  llmPrompt[system_prompt="Answer for an engineer.", multi_turn=False]\n'
        ")\n"
        "| print",
    ),
    Recipe(
        "Refine in a loop",
        "A loop and a variable: a draft is stored in @draft, improved twice "
        "by the model, then printed.",
        'INPUT FROM echo[data="Write a haiku about data pipelines."]\n'
        '| llmPrompt[system_prompt="Reply with the text only.", multi_turn=False]\n'
        "| @draft;\n"
        "LOOP 2 TIMES {\n"
        "  INPUT FROM @draft\n"
        '  | llmPrompt[system_prompt="Improve this text. Reply with the '
        'improved text only.", multi_turn=False]\n'
        "  | @draft\n"
        "};\n"
        "INPUT FROM @draft\n"
        "| print",
    ),
)


def components_of(recipe: Recipe) -> list[tuple[str, str]]:
    """The sources and segments a recipe uses, as ``(kind, name)``."""
    nodes = workflow_from_script(recipe.script).nodes.values()
    return sorted({(n.kind, n.name) for n in nodes if n.kind in ("source", "segment")})


def missing_components(
    recipe: Recipe, has: Callable[[str, str], bool]
) -> list[tuple[str, str]]:
    """Those of them that ``has(name, kind)`` says are not installed."""
    return [(kind, name) for kind, name in components_of(recipe) if not has(name, kind)]


class RecipesPane(QWidget):
    """The list of recipes, what the chosen one does, and how to add it."""

    def __init__(self, composer: Composer) -> None:
        super().__init__()
        self.composer = composer
        self.recipes: list[Recipe] = []
        self.listing = QListWidget()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.script = QPlainTextEdit()
        self.script.setReadOnly(True)
        self.script.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self.script.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.add_button = QPushButton("Add to workflow")
        self.add_button.setToolTip("Put this recipe below what is on the canvas")
        self.replace_button = QPushButton("Replace workflow")
        self.replace_button.setToolTip(
            "Start again from this recipe. Edit ▸ Undo brings the workflow back."
        )
        self.add_button.clicked.connect(lambda: self.use(replace=False))
        self.replace_button.clicked.connect(lambda: self.use(replace=True))
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.replace_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.listing, 2)
        layout.addWidget(self.summary)
        layout.addWidget(self.script, 3)
        layout.addWidget(self.note)
        layout.addLayout(buttons)
        self.listing.currentRowChanged.connect(self._show)
        self.listing.itemDoubleClicked.connect(lambda _item: self.use(replace=False))
        composer.recipes_changed.connect(self._list)
        self._list()

    def _list(self) -> None:
        """List the composer's recipes, keeping the chosen one chosen."""
        chosen = max(self.listing.currentRow(), 0)
        self.recipes = [
            Recipe(r["name"], r["summary"], r["script"])
            for r in self.composer.recipes()
        ]
        self.listing.clear()
        self.listing.addItems([recipe.name for recipe in self.recipes])
        self.listing.setCurrentRow(chosen)

    def current(self) -> Recipe | None:
        row = self.listing.currentRow()
        return self.recipes[row] if 0 <= row < len(self.recipes) else None

    def _show(self, _row: int = 0) -> None:
        recipe = self.current()
        if recipe is None:
            return
        self.summary.setText(recipe.summary)
        self.script.setPlainText(recipe.script)
        missing = missing_components(
            recipe, lambda name, kind: self.composer.component(name, kind) is not None
        )
        self.note.setText(
            "Not installed here: " + ", ".join(name for _kind, name in missing) + "."
            if missing
            else ""
        )

    def use(self, replace: bool) -> None:
        """Put the chosen recipe on the canvas."""
        recipe = self.current()
        if recipe is None:
            return
        try:
            self.composer.import_script(recipe.script, replace=replace)
        except WorkflowError as e:
            self.note.setText(str(e))
            return
        self.composer.say(f"Added the recipe {recipe.name!r}")


def plugin(composer: Composer) -> RecipesPane:
    pane = RecipesPane(composer)
    # where to begin: in front when the composer opens
    composer.add_pane("Recipes", pane, front=True)
    return pane
