import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QHeaderView

from finance_tracker.app import repair_hidden_qt_plugins
from finance_tracker.database import Database
from finance_tracker.ui.main_window import MainWindow

repair_hidden_qt_plugins()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_click_away_clears_a_clean_row_selection_and_preserves_dirty_edits(
    app, tmp_path
):
    database = Database(tmp_path / "click-away.db")
    window = MainWindow(database)
    panel = window.household_panel

    panel.load_cash(0, 0)
    assert panel.selected_cash_id is not None

    window.editor_dismissal.handle_click(panel.cash_name)
    assert panel.selected_cash_id is not None

    window.editor_dismissal.handle_click(
        panel.cash_table.viewport(), panel.cash_table
    )
    assert panel.selected_cash_id is not None
    assert panel.cash_save_button.text() == "Update account"

    window.editor_dismissal.handle_click(window.forecast_card)
    assert panel.selected_cash_id is None
    assert panel.cash_save_button.text() == "Save account"
    assert panel.cash_delete_button.isEnabled() is False

    panel.load_cash(0, 0)
    panel.cash_name.textEdited.emit("Changed")
    window.editor_dismissal.handle_click(window.forecast_card)
    assert panel.selected_cash_id is not None

    consumed = window.editor_dismissal.handle_click(
        window.income_panel.table.viewport()
    )
    assert consumed is True
    assert panel.selected_cash_id is not None
    assert panel.cash_status.text() == "● Save or clear changes before switching rows"

    QApplication.instance().removeEventFilter(window.editor_dismissal)
    window.close()
    database.close()


def test_forecast_net_column_resizes_to_show_its_values(app, tmp_path):
    database = Database(tmp_path / "forecast-width.db")
    window = MainWindow(database)

    header = window.forecast_card.monthly_table.horizontalHeader()
    assert header.sectionResizeMode(4) == QHeaderView.ResizeMode.ResizeToContents

    QApplication.instance().removeEventFilter(window.editor_dismissal)
    window.close()
    database.close()
