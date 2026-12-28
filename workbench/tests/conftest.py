"""Everything here runs with no screen attached."""

import os
import shutil
import sys
import traceback
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    return app


@pytest.fixture
def folder(tmp_path):
    for path in (ROOT / "examples").glob("*.col.json"):
        shutil.copy(path, tmp_path)
    return tmp_path


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    # An error inside a click only prints. Here it fails the test.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append("".join(traceback.format_exception(*error))))
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings
    from workbench.window import Window
    window = Window(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    window.told = []
    window.tell = lambda title, words: window.told.append(words)
    window.resize(1280, 840)
    window.show()
    app.processEvents()
    yield window
    for page in window.pages():
        page.document.watchers.clear()
        window.runbar.close_run(page)
    window.sweeper.stop()
    window.looker.stop(), window.saver.stop(), window.checker.stop()
    window.hide()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)         # now, not in the middle of a later test
    app.processEvents()
    assert not errors, errors[0]
