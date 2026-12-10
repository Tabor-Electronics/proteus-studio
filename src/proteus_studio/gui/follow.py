"""RX tabs follow what the AI plays.

When the AI plays a waveform, the RX tab that suits it copies the TX settings and runs:
  * AFG (direct) waveform  -> RX: Scope
  * IQ / RF signal (VSG)   -> RX: VSA
While the AI is working, both RX tabs pause so they don't fight its own measurements on the
digitizer; when it finishes, the tab that suits the new signal starts, and a tab that was
running before (and isn't needed for something else) picks up again.

Events come from tx_state.notify_tx: "ai_start", "afg", "vsg", "ai_done".
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from proteus_studio import tx_state


class _Echo(QObject):
    """Carries rf events (sent from the AI's worker thread) to the GUI thread."""
    event = Signal(str)


class FollowAI:
    """Mix into an RX panel. `follows` is "afg" (scope) or "vsg" (VSA)."""

    follows = ""

    def _init_follow(self):
        self._follow_echo = _Echo()
        self._follow_echo.event.connect(self._follow_event)
        tx_state.TX_LISTENERS.append(self._follow_echo.event.emit)
        self._follow_pending = False
        self._follow_resume = False

    def _running(self) -> bool:
        w = getattr(self, "worker", None)
        return w is not None and not w.single and w.isRunning()

    def _follow_event(self, kind: str):
        if kind == "ai_start":
            self._follow_pending = False
            self._follow_resume = self._running()
            if self._follow_resume:
                self.stop()                       # free the digitizer for the AI
        elif kind in ("afg", "vsg"):
            self._follow_pending = kind == self.follows
            if not self._follow_pending:
                self._follow_resume = False       # the other RX tab takes over the digitizer
        elif kind == "ai_done":
            if self.get_inst() is None:
                return
            if self._follow_pending:
                self.match_tx()
                note = self.status.text()
                self.start(False)
                self.status.setText(f"Following the AI · {note}")
            elif self._follow_resume:
                self.start(False)
            self._follow_pending = self._follow_resume = False
