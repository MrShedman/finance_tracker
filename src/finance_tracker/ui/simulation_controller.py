from __future__ import annotations

from datetime import date

from PySide6.QtCore import QObject, QThread, Signal

from ..forecast import ForecastInputs
from ..monte_carlo import MonteCarloResult
from ..simulation_worker import MonteCarloWorker


class SimulationController(QObject):
    """Owns Monte Carlo worker-thread creation, cancellation, and cleanup."""

    progress = Signal(int, int)
    finished = Signal(int, object)
    failed = Signal(int, str)
    cancelled = Signal(int)
    stopped = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: MonteCarloWorker | None = None
        self._revision = -1

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.isRunning())

    def start(
        self,
        inputs: ForecastInputs,
        start: date,
        months: int,
        simulations: int,
        revision: int,
    ) -> None:
        if self.is_running:
            return
        self._revision = revision
        thread = QThread(self)
        worker = MonteCarloWorker(inputs, start, months, simulations)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(
            lambda value: self.progress.emit(self._revision, value)
        )
        worker.finished.connect(
            lambda result: self.finished.emit(self._revision, result)
        )
        worker.failed.connect(
            lambda message: self.failed.emit(self._revision, message)
        )
        worker.cancelled.connect(lambda: self.cancelled.emit(self._revision))
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.cancelled.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        worker.cancelled.connect(worker.deleteLater)
        thread.finished.connect(self._thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        self._worker = worker
        thread.start()

    def cancel(self) -> None:
        if self._thread and self._thread.isRunning():
            self._thread.requestInterruption()

    def stop(self, timeout_ms: int = 5_000) -> bool:
        if not self._thread or not self._thread.isRunning():
            return True
        self._thread.requestInterruption()
        self._thread.quit()
        return self._thread.wait(timeout_ms)

    def _thread_finished(self) -> None:
        revision = self._revision
        self._thread = None
        self._worker = None
        self.stopped.emit(revision)
