import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QComboBox

from finance_tracker.app import repair_hidden_qt_plugins
from finance_tracker.ui.styles import APP_STYLE

repair_hidden_qt_plugins()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_combo_popup_has_explicit_opaque_layers(app):
    assert "QWidget {\n    background: transparent;" not in APP_STYLE
    assert "QComboBoxPrivateContainer" in APP_STYLE
    assert "QComboBox QAbstractItemView" in APP_STYLE
    assert "QComboBox QAbstractItemView::item" in APP_STYLE

    original_style = app.styleSheet()
    app.setStyleSheet(APP_STYLE)
    combo = QComboBox()
    combo.addItems(("First", "Second"))
    combo.ensurePolished()
    combo.view().ensurePolished()
    assert combo.styleSheet() == ""
    assert combo.view().styleSheet() == ""
    app.setStyleSheet(original_style)


def test_global_style_uses_native_font():
    assert "font-family" not in APP_STYLE
