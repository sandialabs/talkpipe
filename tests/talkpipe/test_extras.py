"""The extras in pyproject.toml that gather the others."""

import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _extras() -> dict[str, list[str]]:
    with PYPROJECT.open("rb") as f:
        return tomllib.load(f)["project"]["optional-dependencies"]


def _gathered(extra: str) -> set[str]:
    [requirement] = _extras()[extra]
    return set(re.fullmatch(r"talkpipe\[(.+)\]", requirement).group(1).split(","))


def test_every_extra_is_in_libraries_or_is_an_application():
    assert _gathered("all") == {"libraries", "composer"}
    others = set(_extras()) - {"dev", "all", "libraries", "composer"}
    assert _gathered("libraries") == others
