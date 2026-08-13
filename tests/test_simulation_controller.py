import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from finance_tracker.app import repair_hidden_qt_plugins
from finance_tracker.forecast import ForecastInputs
from finance_tracker.models import Person, StockAssumption
from finance_tracker.tax import REST_OF_UK
from finance_tracker.ui.simulation_controller import SimulationController

repair_hidden_qt_plugins()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_simulation_controller_reports_progress_result_and_cleanup(app):
    inputs = ForecastInputs(
        monthly_incomes=[],
        espp_offerings=[],
        rsu_vests=[],
        recurring_expenses=[],
        one_off_expenses=[],
        people=[Person(1, "Me", REST_OF_UK)],
        stock=StockAssumption("ACME", 100, date(2026, 1, 1), 5, 20),
        opening_balance=1_000,
    )
    controller = SimulationController()
    loop = QEventLoop()
    progress = []
    results = []
    controller.progress.connect(lambda revision, value: progress.append(value))
    controller.finished.connect(
        lambda revision, result: results.append((revision, result))
    )
    controller.stopped.connect(lambda revision: loop.quit())

    controller.start(inputs, date(2026, 1, 1), 2, 100, revision=7)
    QTimer.singleShot(5_000, loop.quit)
    loop.exec()

    assert controller.is_running is False
    assert progress[-1] == 100
    assert results[0][0] == 7
    assert results[0][1].simulations == 100
