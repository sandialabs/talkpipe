"""Shared setup for the composer's tests: Qt runs without a display.

The composer needs PySide6, which the ``composer`` extra (also part of ``all``) installs;
without it these tests are not collected.
"""

import importlib.util
import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# plugins installed on the machine running the tests stay out of them
os.environ.setdefault("TALKPIPE_COMPOSER_NO_PLUGINS", "1")

if importlib.util.find_spec("PySide6") is None:
    collect_ignore_glob = ["test_composer_*.py"]
else:
    from PySide6.QtCore import QSettings

    # The composer's remembered settings go to a scratch directory, never to
    # the real ones of whoever runs the tests.
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        tempfile.mkdtemp(prefix="talkpipe-composer-tests-"),
    )


import pytest

from talkpipe.util.config import reset_config


@pytest.fixture(autouse=True)
def _own_folders(tmp_path_factory):
    """Steps kept and analyses saved by a test go to folders of its own."""
    if importlib.util.find_spec("PySide6") is None:
        yield
        return
    from talkpipe.app.composer import settings

    home = tmp_path_factory.mktemp("home")
    settings.set_my_steps_folder(home / "my_steps")
    settings.set_my_analyses_folder(home / "my_analyses")
    yield


@pytest.fixture(autouse=True)
def _fresh_configuration():
    """The composer reads talkpipe's configuration (what the settings give a
    parameter), which talkpipe caches with the environment of the moment;
    each test starts and ends without that cache."""
    reset_config()
    yield
    reset_config()
