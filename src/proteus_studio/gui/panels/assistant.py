"""AI assistant panel — describe what you want; the AI sets up the instrument.

Works with Claude (ANTHROPIC_API_KEY) or Gemini (GEMINI_API_KEY). Shows the
exact SCPI that was sent.
"""
import os

from PySide6.QtCore import QThread, Signal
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

TITLE = "AI assistant"
ORDER = 80


class _Worker(QThread):
    done = Signal(str, list)

    def __init__(self, inst, text, dry, provider):
        super().__init__()
        self.inst, self.text, self.dry, self.provider = inst, text, dry, provider

    def run(self):
        try:
            from ...ai import Assistant
            a = Assistant(self.inst, provider=self.provider, dry_run=self.dry)
            self.done.emit(a.ask(self.text), a.log)
        except Exception as e:  # noqa: BLE001 - show in panel
            self.done.emit(f"Error: {e}", [])


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        lay = QVBoxLayout(self)
        self.out = QPlainTextEdit(readOnly=True)
        self.inp = QLineEdit(placeholderText="e.g. 10 cycles of a 30% duty square on CH2, 0.5 Vpp, output on")
        self.inp.returnPressed.connect(self.send)
        self.dry = QCheckBox("Dry run (simulator)")
        self.provider = QComboBox()
        self.provider.addItems(["Auto", "Claude", "Gemini"])
        self.provider.setToolTip("Auto uses Claude if ANTHROPIC_API_KEY is set, otherwise Gemini")
        btn = QPushButton("Ask")
        btn.clicked.connect(self.send)
        row = QHBoxLayout()
        row.addWidget(self.inp)
        row.addWidget(QLabel("AI:"))
        row.addWidget(self.provider)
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
        inst = self.get_inst()
        if not text or (inst is None and not self.dry.isChecked()):
            return
        self.inp.clear()
        self.out.appendPlainText(f"\n> {text}\n…")
        self._w = _Worker(inst, text, self.dry.isChecked(), self.provider.currentText().lower())
        self._w.done.connect(self._show)
        self._w.start()

    def _show(self, reply, log):
        self.out.appendPlainText(reply)
        if log:
            self.out.appendPlainText("SCPI sent:\n  " + "\n  ".join(log))
