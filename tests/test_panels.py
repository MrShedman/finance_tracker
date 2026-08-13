import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from finance_tracker.app import repair_hidden_qt_plugins
from finance_tracker.database import Database
from finance_tracker.ui.panels import (
    EquityPanel,
    IncomePanel,
    OneOffExpensePanel,
    RecurringExpensePanel,
)

repair_hidden_qt_plugins()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_split_income_and_expense_panels_save_to_the_database(app, tmp_path):
    database = Database(tmp_path / "panels.db")
    income = IncomePanel(database)
    income.salary.setValue(72_000)
    income.save()

    recurring = RecurringExpensePanel(database)
    recurring.name.setText("Mortgage")
    recurring.amount.setValue(1_500)
    recurring.save()

    one_off = OneOffExpensePanel(database)
    one_off.name.setText("Holiday")
    one_off.amount.setValue(3_000)
    one_off.save()

    assert database.monthly_incomes()[0].annual_salary == 72_000
    assert database.recurring_expenses()[0].name == "Mortgage"
    assert database.one_off_expenses()[0].name == "Holiday"
    database.close()


def test_equity_panel_composes_independent_stock_espp_and_rsu_sections(
    app, tmp_path
):
    database = Database(tmp_path / "equity-panel.db")
    panel = EquityPanel(database)

    panel.espp.save()
    panel.rsu.shares.setValue(45)
    panel.rsu.note.setText("Annual grant")
    panel.rsu.save()

    assert len(database.espp_offerings()) == 1
    assert database.rsu_vests()[0].shares == 45
    assert database.rsu_vests()[0].note == "Annual grant"
    assert panel.opening_espp_pots().keys() == {
        person.id for person in database.people()
    }
    database.close()
