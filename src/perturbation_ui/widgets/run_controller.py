"""Qt adapter between the backend run contract and the widgets (D-16, D-19).

``RunController`` is the only owner of the run ``QTimer``. Every committed
backend change (state, session, library) arrives through
``BackendInterface.add_state_listener`` and is re-emitted as ``state_changed``;
while a trial is armed or running (``RunControls.timer_needed``) the timer calls
``backend.advance()`` and emits ``ticked`` so widgets pull progress. The timer
is a GUI refresh cadence, never the real-time control loop (CLAUDE.md).
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from perturbation_ui.backend.interface import BackendInterface

DEFAULT_INTERVAL_MS = 50


class RunController(QObject):
    """Bridges backend listeners to Qt signals and ticks only while armed or running."""

    state_changed = Signal()
    ticked = Signal()

    def __init__(
        self,
        backend: BackendInterface,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.tick)
        unsubscribe = backend.add_state_listener(self._on_backend_changed)
        self._unsubscribe = unsubscribe
        # The closure must not capture self: it runs while the C++ object is being destroyed.
        self.destroyed.connect(lambda *_: unsubscribe())
        self._sync_timer()

    @property
    def is_ticking(self) -> bool:
        return self._timer.isActive()

    @property
    def interval_ms(self) -> int:
        return self._timer.interval()

    def tick(self) -> None:
        self._backend.advance()
        self.ticked.emit()

    def _on_backend_changed(self) -> None:
        self._sync_timer()
        self.state_changed.emit()

    def _sync_timer(self) -> None:
        if self._backend.get_run_controls().timer_needed:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()


__all__ = ["DEFAULT_INTERVAL_MS", "RunController"]
