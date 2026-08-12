import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from finance_tracker.ui_helpers import ProgressButton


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
