"""TX (generation) channel panel — amplitude, offset, sample rate, output. Example panel to copy.

It reads the channel back from the instrument when it is shown, when you press
"Read from instrument", and after the AI plays something on a channel, so it always
shows what the instrument is really set to.
"""
from __future__ import annotations

import threading

from proteus_driver import rf
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from proteus_studio import tx_state

TITLE = "TX: Channel"
ORDER = 10


class _Bridge(QObject):
    """Results and rf events from other threads into the GUI thread."""
    values = Signal(int, dict)
    event = Signal(str)


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        f = QFormLayout(self)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        f.setContentsMargins(16, 16, 16, 16)
        self.ch = QSpinBox(minimum=1, maximum=12)
        self.sclk = QDoubleSpinBox(decimals=4, minimum=0.1, maximum=9.0, value=2.5, suffix=" GS/s")
        self.ampl = QDoubleSpinBox(decimals=3, maximum=1.2, value=0.5, suffix=" Vpp")
        self.offs = QDoubleSpinBox(decimals=3, minimum=-0.5, maximum=0.5, suffix=" V")
        self.out = QCheckBox("Output on")
        apply = QPushButton("Apply")
        apply.clicked.connect(self.apply)
        read = QPushButton("Read from instrument")
        read.setProperty("role", "secondary")
        read.clicked.connect(self.read_back)
        btns = QHBoxLayout()
        btns.addWidget(apply)
        btns.addWidget(read)
        self.status = QLabel(wordWrap=True)
        for label, w in [("TX channel", self.ch), ("Sample clock", self.sclk),
                         ("Amplitude", self.ampl), ("Offset", self.offs), ("", self.out)]:
            f.addRow(label, w)
        f.addRow("", btns)
        f.addRow("", self.status)
        self.ch.valueChanged.connect(lambda _: self.read_back())

        self._bridge = _Bridge()
        self._bridge.values.connect(self._show)
        self._bridge.event.connect(self._ai_event)
        tx_state.TX_LISTENERS.append(self._bridge.event.emit)
        self._ai_channel: int | None = None

    # ---- write ---------------------------------------------------------------------
    def apply(self):
        p = self.get_inst()
        if p is None:
            return
        c = p.channel(self.ch.value())
        c.sample_rate = self.sclk.value() * 1e9
        c.amplitude = self.ampl.value()
        c.offset = self.offs.value()
        c.output = self.out.isChecked()
        self.status.setText(f"Applied to TX CH{self.ch.value()}")

    # ---- read back ---------------------------------------------------------------------
    def read_back(self, ch: int | None = None):
        """Query the channel in the background (never blocks the window), then show it."""
        p = self.get_inst()
        if p is None:
            return
        ch = ch or self.ch.value()
        self.status.setText(f"Reading TX CH{ch}…")

        def work():
            vals = {}
            try:
                with p.lock:
                    c = p.channel(ch)
                    vals = {"sclk": c.sample_rate, "ampl": c.amplitude, "offs": c.offset, "out": c.output}
            except Exception as e:  # noqa: BLE001 - shown in the status line
                vals = {"error": str(e)}
            self._bridge.values.emit(ch, vals)
        threading.Thread(target=work, daemon=True).start()

    def _show(self, ch: int, vals: dict):
        if "error" in vals:
            self.status.setText(f"Couldn't read TX CH{ch}: {vals['error']}")
            return
        widgets = (self.ch, self.sclk, self.ampl, self.offs, self.out)
        for w in widgets:
            w.blockSignals(True)
        self.ch.setValue(ch)
        self.sclk.setValue(vals["sclk"] / 1e9)
        self.ampl.setValue(vals["ampl"])
        self.offs.setValue(vals["offs"])
        self.out.setChecked(vals["out"])
        for w in widgets:
            w.blockSignals(False)
        mode = {"DIR": "direct (AFG)", "DUC": "IQ (DUC)"}.get(rf.CHANNEL_MODE.get(ch, ""), "")
        self.status.setText(f"TX CH{ch} as the instrument reports it" + (f" · {mode} mode" if mode else ""))

    # ---- follow the AI and the TX tabs ---------------------------------------------------
    def _ai_event(self, kind: str):
        if kind == "afg":
            self._ai_channel = tx_state.LAST_QUICKSTART.get("channel")
        elif kind == "vsg":
            self._ai_channel = tx_state.LAST_TX.get("channel")
        elif kind == "ai_done" and self._ai_channel:
            self.read_back(int(self._ai_channel))
            self._ai_channel = None

    def showEvent(self, e):
        super().showEvent(e)
        self.read_back()
