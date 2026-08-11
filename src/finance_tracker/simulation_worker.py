from __future__ import annotations

from datetime import date

from PySide6.QtCore import QObject, QThread, Signal, Slot

from .forecast import ForecastInputs
from .monte_carlo import SimulationCancelled, run_monte_carlo


class MonteCarloWorker(QObject):
    progress = Signal(int)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        inputs: ForecastInputs,
        start: date,
        months: int,
        simulations: int,
        seed: int = 42,
    ) -> None:
        super().__init__()
        self.inputs = inputs
        self.start = start
        self.months = months
        self.simulations = simulations
        self.seed = seed

    @Slot()
    def run(self) -> None:
        try:
            result = run_monte_carlo(
                self.inputs,
                self.start,
                self.months,
                simulations=self.simulations,
                seed=self.seed,
                progress=self.progress.emit,
                cancelled=QThread.currentThread().isInterruptionRequested,
            )
        except SimulationCancelled:
            self.cancelled.emit()
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.finished.emit(result)
