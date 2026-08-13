import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from finance_tracker.app import repair_hidden_qt_plugins
from finance_tracker.ui_helpers import (
    EditorStatus,
    ProgressButton,
    set_editor_mode,
    standard_table,
)

repair_hidden_qt_plugins()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_progress_button_tracks_running_and_reset_states(app):
    button = ProgressButton("Run Monte Carlo")

    button.start()
    button.set_progress(43)

    assert button.progress == 43
    assert button.isEnabled() is False
    assert button.accessibleName() == "Monte Carlo simulation running, 43 percent"

    button.set_stopping()
    assert button.accessibleName() == "Monte Carlo simulation stopping"

    button.reset()
    assert button.progress == 0
    assert button.isEnabled() is True
    assert button.accessibleName() == "Run Monte Carlo"


def test_editor_status_and_create_update_mode(app):
    field = QLineEdit()
    status = EditorStatus()
    status.watch(field)
    save = QPushButton()
    delete = QPushButton()

    field.textEdited.emit("changed")
    assert status.text() == "● Unsaved changes"
    assert status.is_dirty is True

    status.mark_clean()
    assert status.is_dirty is False
    assert status.editor_widgets == (field,)

    set_editor_mode(save, delete, True, "payment")
    assert save.text() == "Update payment"
    assert delete.isEnabled() is True

    set_editor_mode(save, delete, False, "payment")
    assert save.text() == "Save payment"
    assert delete.isEnabled() is False


def test_polished_table_has_an_empty_state(app):
    table = standard_table(["Name", "Amount"], empty_text="Nothing here yet")

    assert table.rowCount() == 0
    assert table.empty_text == "Nothing here yet"
