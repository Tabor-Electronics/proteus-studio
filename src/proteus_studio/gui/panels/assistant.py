"""AI assistant panel — describe what you want; the AI sets up the instrument.

Works with Claude (ANTHROPIC_API_KEY) or Gemini (GEMINI_API_KEY). Shows the
exact SCPI that was sent.
"""
import os
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from proteus_studio import tx_state

TITLE = "AI assistant"
ORDER = 80


class _Worker(QObject):
    """Runs one AI request on a plain daemon thread (closing the app mid-answer is safe)."""

    done = Signal(str, list, dict)

    def __init__(self, inst, text, dry, provider):
        super().__init__()
        self.inst, self.text, self.dry, self.provider = inst, text, dry, provider

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            from ...ai import Assistant
            a = Assistant(self.inst, provider=self.provider, dry_run=self.dry)
            reply = a.ask(self.text)
            self.done.emit(reply, a.log, dict(a.timing, model=a.model))
        except Exception as e:  # noqa: BLE001 - show in panel
            self.done.emit(explain_error(e), [], {})


def is_simulator(inst) -> bool:
    from proteus_driver.transport.simulated import SimulatedTransport
    return isinstance(getattr(inst.t, "_t", inst.t), SimulatedTransport)


def explain_error(e: Exception) -> str:
    """Turn network failures into a plain message; other errors are shown as they are."""
    text = f"{type(e).__name__}: {e}"
    network = ("getaddrinfo", "Name or service not known", "nodename nor servname",
               "ConnectError", "ConnectTimeout", "Failed to establish", "Temporary failure in name resolution",
               "ProxyError", "SSLError", "certificate verify failed")
    if any(n in text for n in network):
        return ("Error: can't reach the AI service over the internet (the instrument connection is fine).\n"
                "Check that this PC is online (open any website). On a company network you may need "
                "a proxy: set HTTPS_PROXY before starting Proteus Studio.\n"
                f"Details: {e}")
    return f"Error: {e}"


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        lay = QVBoxLayout(self)
        self.out = QPlainTextEdit(readOnly=True)
        self.inp = QLineEdit(placeholderText="e.g. 10 cycles of a 30% duty square on CH2, 0.5 Vpp, output on")
        self.inp.returnPressed.connect(self.send)
        self.dry = QCheckBox("Dry run (simulator)")
        self.show_scpi = QCheckBox("Show SCPI")
        self.show_scpi.setToolTip("List the SCPI commands the AI sent under each answer. "
                                  "Off by default on a real instrument, on in the simulator.")
        self._last_kind = None
        self._workers: set = set()               # keep requests alive until they answer
        self.provider = QComboBox()
        self.provider.addItems(["Auto", "Claude", "Gemini"])
        self.provider.setToolTip("Auto uses Claude if ANTHROPIC_API_KEY is set, otherwise Gemini")
        btn = QPushButton("Ask")
        btn.clicked.connect(self.send)
        row = QHBoxLayout()
        row.addWidget(self.inp)
        row.addWidget(QLabel("AI:"))
        row.addWidget(self.provider)
        row.addWidget(self.show_scpi)
        row.addWidget(self.dry)
        row.addWidget(btn)
        lay.addWidget(self.out)
        lay.addLayout(row)
        has_claude = bool(os.environ.get("ANTHROPIC_API_KEY"))
        has_gemini = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
        found = [n for n, ok in (("Claude", has_claude), ("Gemini", has_gemini)) if ok]
        self.out.appendPlainText(
            f"AI keys found: {', '.join(found)}" if found else
            "No AI key found. Set ANTHROPIC_API_KEY (Claude) or GEMINI_API_KEY (Gemini), "
            "then restart Proteus Studio.")

    def send(self):
        text = self.inp.text().strip()
        if text:
            self.inp.clear()
            self.ask(text)

    def ask(self, text: str, context: str = "", on_reply=None, origin: str = ""):
        """Send one request. Used by this tab and by the 'Ask AI' bar under every tab.

        `context` is prepended for the AI only; `on_reply(str)` also gets the answer."""
        inst = self.get_inst()
        if inst is None and not self.dry.isChecked():
            msg = "Connect to an instrument first (or tick Dry run in the AI assistant tab)."
            self.out.appendPlainText(f"\n> {text}\n{msg}")
            if on_reply:
                on_reply(msg)
            return
        # default the SCPI list per connection: off on hardware, on in the simulator
        kind = "sim" if (inst is None or self.dry.isChecked() or is_simulator(inst)) else "hw"
        if kind != self._last_kind:
            self.show_scpi.setChecked(kind == "sim")
            self._last_kind = kind
        where = f" [from {origin}]" if origin else ""
        self.out.appendPlainText(f"\n>{where} {text}\n…")
        w = _Worker(inst, context + text, self.dry.isChecked(), self.provider.currentText().lower())
        self._workers.add(w)
        tx_state.notify_tx("ai_start")                  # RX tabs pause while the AI works

        def finished(reply, log, timing, w=w):
            self._workers.discard(w)
            tx_state.notify_tx("ai_done")               # the RX tab that suits the new signal runs
            self._show(reply, log, timing)
            if on_reply:
                on_reply(reply)
        w.done.connect(finished)
        w.start()

    def _show(self, reply, log, timing):
        self.out.appendPlainText(reply)
        if timing:
            self.out.appendPlainText(
                f"[time: AI {timing['ai_s']:.1f} s over {timing['ai_calls']} calls ({timing['model']}), "
                f"instrument {timing['instrument_s']:.1f} s]")
        if log and self.show_scpi.isChecked():
            self.out.appendPlainText("SCPI sent:\n  " + "\n  ".join(log))
