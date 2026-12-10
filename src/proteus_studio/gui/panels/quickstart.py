"""TX: AFG (generation) - standard waveforms, like the Quick Start tab in WDS.

Set the waveform either by frequency (the tab picks the segment length and whole
number of cycles that come closest) or directly by length and cycles. A time and
FFT preview, like the RX scope, shows what will be played before it is downloaded.
"""
from __future__ import annotations

import time

import numpy as np
import pyqtgraph as pg
from proteus_driver import afg
from proteus_driver import standard_waves as sw
from proteus_driver.waveplan import GRANULARITY, best_length_cycles
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from proteus_studio import tx_state

from .. import theme
from ..fmt import eng
from ..impair_dialog import ImpairmentsRow

TITLE = "TX: AFG"
VIEW = "direct"                    # paired view this panel lives in
ORDER = 5

# shape -> (param name, label, min, max, default)
PARAMS = {
    "sine": ("phase_deg", "Phase (deg)", 0, 360, 0),
    "triangle": ("phase_deg", "Phase (deg)", 0, 360, 0),
    "square": ("duty", "Duty cycle (%)", 0, 100, 50),
    "sinc": ("zero_crossings", "Zero crossings", 2, 100, 10),
    "gaussian": ("exponent", "Exponent", 1, 1000, 20),
    "exponential": ("exponent", "Exponent", -1000, 1000, -20),
}
SET_BY = ("Frequency", "Length and cycles")
PREVIEW_FFT_MIN = 1 << 16          # loop short segments for a finer preview spectrum
PREVIEW_TIME_MAX = 200_000         # samples drawn in the time view
PREVIEW_CYCLES = 8                 # time view zooms to the first few cycles so the shape is readable


def _code_full_scale(dac_bits: int = 16) -> float:
    return ((1 << dac_bits) - 1) / 2.0


class _AiEcho(QObject):
    """Carries 'the AI played something' from its worker thread to the GUI thread."""
    changed = Signal(str)


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst

        # ---- settings ------------------------------------------------------------
        self.ch = QSpinBox(minimum=1, maximum=12)
        self.shape = QComboBox()
        self.shape.addItems(list(sw.SHAPES))
        self.fs = QDoubleSpinBox(decimals=4, minimum=afg.MIN_RATE / 1e9, maximum=afg.MAX_RATE / 1e9, value=2.5,
                                 suffix=" GS/s", singleStep=0.1)
        self.fs.setToolTip("Direct-mode DAC clock, up to 9 GS/s. The sample size (16 or 8 bit) is read "
                           "from the instrument.")
        self.bits_lbl = QLabel()
        self.set_by = QComboBox()
        self.set_by.addItems(SET_BY)
        self.freq = QDoubleSpinBox(decimals=6, minimum=0.000001, maximum=4500.0, value=100.0,
                                   suffix=" MHz", singleStep=1.0)
        self.length = QSpinBox(minimum=GRANULARITY, maximum=2_000_000_000, value=4096, singleStep=GRANULARITY)
        self.cycles = QDoubleSpinBox(decimals=3, minimum=0.01, maximum=1e9, value=1)
        self.result = QLabel(wordWrap=True, objectName="readout")    # desired vs actual frequency
        self.plabel = QLabel()
        self.param = QDoubleSpinBox(decimals=2)
        self.status = QLabel(wordWrap=True)
        go = QPushButton("Download && play")
        go.setProperty("role", "run")
        go.clicked.connect(self.download)

        form = QFormLayout()

        def section(name):
            form.addRow(QLabel(name, objectName="sectionTitle"))

        section("Output")
        form.addRow("TX channel", self.ch)
        form.addRow("Sample rate", self.fs)
        form.addRow("DAC resolution", self.bits_lbl)
        section("Waveform")
        form.addRow("Shape", self.shape)
        form.addRow(self.plabel, self.param)
        form.addRow("Set by", self.set_by)
        self._freq_label = QLabel("Frequency")
        form.addRow(self._freq_label, self.freq)
        form.addRow("Length (samples)", self.length)
        form.addRow("Cycles", self.cycles)
        self.impair = ImpairmentsRow("direct", changed=self._changed)
        form.addRow("Impairments", self.impair)
        col = QWidget()
        cl = QVBoxLayout(col)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.addLayout(form)
        cl.addWidget(self.result)
        cl.addWidget(go)
        cl.addWidget(self.status)
        cl.addStretch()

        # ---- preview: time + FFT, like the RX scope -------------------------------
        self.w_time, self.w_fft = pg.PlotWidget(), pg.PlotWidget()
        self.p_time, self.p_fft = self.w_time.getPlotItem(), self.w_fft.getPlotItem()
        for pl in (self.p_time, self.p_fft):
            pl.showGrid(x=True, y=True, alpha=0.3)
            pl.setClipToView(True)
            pl.setDownsampling(auto=True, mode="peak")
        self.p_time.setTitle("Waveform (one segment)")
        self.p_time.setLabel("bottom", "Time (µs)")
        self.p_time.setLabel("left", "DAC code")
        self.p_fft.setTitle("Spectrum (segment looping)")
        self.p_fft.setLabel("bottom", "Frequency", units="Hz")
        self.p_fft.setLabel("left", "dBFS")
        self.t_curve = self.p_time.plot(pen=pg.mkPen(theme.TRACE, width=1), skipFiniteCheck=True)
        self.f_curve = self.p_fft.plot(pen=pg.mkPen(theme.SPECTRUM, width=1), skipFiniteCheck=True)
        plots = QVBoxLayout()
        plots.addWidget(self.w_time, 1)
        plots.addWidget(self.w_fft, 1)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(theme.scrolling(col, 300))
        lay.addLayout(plots, 1)

        # ---- reactions --------------------------------------------------------------
        self._redraw = QTimer(singleShot=True, interval=80)      # coalesce rapid edits
        self._redraw.timeout.connect(self.preview)
        self.shape.currentTextChanged.connect(self._shape_changed)
        self.set_by.currentTextChanged.connect(self._mode_changed)
        for w in (self.fs, self.freq):
            w.valueChanged.connect(self._plan)
        for w in (self.length, self.cycles, self.param):
            w.valueChanged.connect(self._changed)
        self._shape_changed(self.shape.currentText())
        self._mode_changed(self.set_by.currentText())
        self._echo = _AiEcho()
        self._echo.changed.connect(self._from_ai)
        tx_state.TX_LISTENERS.append(self._echo.changed.emit)

    # ---- settings logic -------------------------------------------------------------
    def _by_freq(self) -> bool:
        return self.set_by.currentText() == SET_BY[0] and self.shape.currentText() != "noise"

    def _shape_changed(self, shape):
        spec = PARAMS.get(shape)
        self.plabel.setVisible(bool(spec))
        self.param.setVisible(bool(spec))
        if spec:
            _, label, lo, hi, default = spec
            self.plabel.setText(label)
            self.param.blockSignals(True)
            self.param.setRange(lo, hi)
            self.param.setValue(default)
            self.param.blockSignals(False)
        self.set_by.setEnabled(shape != "noise")
        self._mode_changed(self.set_by.currentText())

    def _mode_changed(self, _=None):
        by_f = self._by_freq()
        self.freq.setVisible(by_f)
        self._freq_label.setVisible(by_f)
        self.length.setReadOnly(by_f)
        self.cycles.setReadOnly(by_f)
        self.cycles.setEnabled(self.shape.currentText() != "noise")
        if by_f:
            self._plan()
        else:
            self._changed()

    def _bits(self) -> int:
        return afg.dac_bits_for(self.fs.value() * 1e9, self.get_inst())

    def _show_bits(self):
        inst = self.get_inst()
        bits = self._bits()
        if inst is None:
            how = "assumed until connected"
        elif afg._model(inst).startswith("P"):
            how = f"{afg._model(inst)}"
        else:
            how = "reported by the instrument"
        self.bits_lbl.setText(f"{bits}-bit ({how})")
        self.bits_lbl.setStyleSheet("color: #B26B00;" if bits == 8 else "")

    def _plan(self, _=None):
        """Frequency mode: choose the length and whole cycles closest to the request."""
        self._show_bits()
        if not self._by_freq():
            self._changed()
            return
        fs, f = self.fs.value() * 1e9, self.freq.value() * 1e6
        try:
            plan = best_length_cycles(f, fs)
        except ValueError as e:
            self.result.setText(str(e))
            return
        for w, v in ((self.length, plan.length), (self.cycles, plan.cycles)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        exact = " (exact)" if plan.error == 0 else ""
        self.result.setText(f"Desired:  {eng(f, 'Hz', 10)}\n"
                            f"Actual:   {eng(plan.frequency, 'Hz', 10)}{exact}\n"
                            f"Error:    {eng(plan.error, 'Hz')}  ({plan.ppm:+.3g} ppm)\n"
                            f"{plan.cycles:,} cycles in {plan.length:,} samples")
        self._redraw.start()

    def _changed(self, _=None):
        self._show_bits()
        if not self._by_freq():
            fs, n, c = self.fs.value() * 1e9, self.length.value(), self.cycles.value()
            whole = abs(c - round(c)) < 1e-9
            note = "" if whole else "  ·  not whole cycles: the loop join adds spurs"
            if self.shape.currentText() == "noise":
                self.result.setText(f"Segment lasts {eng(n / fs, 's')}")
            else:
                self.result.setText(f"Frequency {eng(c * fs / n, 'Hz', 9)}{note}")
        self._redraw.start()

    def _kwargs(self) -> dict:
        shape = self.shape.currentText()
        if shape not in PARAMS:
            return {}
        name = PARAMS[shape][0]
        return {name: int(self.param.value()) if name == "zero_crossings" else self.param.value()}

    def codes(self) -> np.ndarray:
        """Exactly what will be downloaded: 16-bit codes, or 8-bit above 2.5 GS/s."""
        return afg.build(self.shape.currentText(), self.length.value(), self.cycles.value(),
                         self.fs.value() * 1e9, self._kwargs(), seed=1, bits=self._bits(),
                         impairments=self.impair.values)

    # ---- preview ----------------------------------------------------------------------
    def preview(self):
        fs = self.fs.value() * 1e9
        try:
            x = self.codes()
        except Exception as e:  # noqa: BLE001 - bad parameter combination: say so, keep going
            self.result.setText(f"Can't build this waveform: {e}")
            return
        c = self.cycles.value() if self.shape.currentText() != "noise" else 0
        if c > PREVIEW_CYCLES:
            n_show = max(64, int(np.ceil(x.size * PREVIEW_CYCLES / c)))
            self.p_time.setTitle(f"Waveform (first {PREVIEW_CYCLES} of {c:,.6g} cycles)")
        else:
            n_show = x.size
            self.p_time.setTitle("Waveform (one segment)")
        shown = x[:min(n_show, PREVIEW_TIME_MAX)]
        dur = shown.size / fs                   # pick ns/µs/ms so axis numbers stay readable
        scale, unit = next(((k, u) for k, u in ((1e9, "ns"), (1e6, "µs"), (1e3, "ms")) if dur * k < 2000),
                           (1.0, "s"))
        self.p_time.setLabel("bottom", f"Time ({unit})")
        self.t_curve.setData(np.arange(shown.size) / fs * scale, shown.astype(np.float32))
        self.p_time.enableAutoRange()
        reps = max(1, -(-PREVIEW_FFT_MIN // x.size))
        loop = np.tile(x.astype(np.float64), reps)[: max(PREVIEW_FFT_MIN, x.size)]
        full = _code_full_scale(self._bits())
        loop -= full
        w = np.blackman(loop.size)
        mag = np.abs(np.fft.rfft(loop * w)) * 2.0 / w.sum()
        db = 20 * np.log10(mag / full + 1e-12)
        self.f_curve.setData(np.fft.rfftfreq(loop.size, 1 / fs), np.maximum(db, -160))

    # ---- play ---------------------------------------------------------------------------
    def summary(self) -> str:
        """One line for the collapsed TX bar."""
        fs, n, c = self.fs.value() * 1e9, self.length.value(), self.cycles.value()
        shape = self.shape.currentText()
        what = shape if shape == "noise" else f"{shape} {eng(c * fs / n, 'Hz', 9)}"
        imp = f" · + {self.impair.text()}" if self.impair.values else ""
        return f"CH{self.ch.value()} · {what} · {self.fs.value():g} GS/s · {self._bits()}-bit{imp}"

    def play_now(self):
        self.download()

    def download(self):
        p = self.get_inst()
        if p is None:
            self.status.setText("Not connected")
            return
        shape = self.shape.currentText()
        try:
            info = afg.play(p, self.ch.value(), shape, self.fs.value() * 1e9, self.length.value(),
                            self.cycles.value(), self._kwargs(), impairments=self.impair.values)
            p.check_errors()
            tx_state.LAST_QUICKSTART.clear()
            tx_state.LAST_QUICKSTART.update(info, t=time.monotonic(), source="tab",
                                      requested_freq=self.freq.value() * 1e6 if self._by_freq() else None)
            what = self.result.text().split("\n")[1 if self._by_freq() else 0].split("  ·")[0]
            what = " ".join(what.split())
            self.status.setText(f"Playing {shape} on TX CH{self.ch.value()} at "
                                f"{self.fs.value():g} GS/s, {info['dac_bits']}-bit · {what}")
        except Exception as e:  # noqa: BLE001 - surface any instrument error
            self.status.setText(f"Error: {e}")

    # ---- follow the AI ------------------------------------------------------------------
    def _from_ai(self, kind: str):
        """The AI played a waveform through the AFG: show its settings here."""
        if kind != "afg":
            return
        q = tx_state.LAST_QUICKSTART
        widgets = (self.ch, self.fs, self.shape, self.set_by, self.freq, self.length, self.cycles, self.param)
        for w in widgets:
            w.blockSignals(True)
        self.ch.setValue(int(q["channel"]))
        self.fs.setValue(q["fs"] / 1e9)
        self.shape.setCurrentText(q["shape"])
        self.set_by.setCurrentText(SET_BY[0] if q.get("requested_freq") else SET_BY[1])
        if q.get("requested_freq"):
            self.freq.setValue(q["requested_freq"] / 1e6)
        self.length.setValue(int(q["length"]))
        self.cycles.setValue(float(q["cycles"]))
        for w in widgets:
            w.blockSignals(False)
        self._shape_changed(q["shape"])              # shows the right parameter row (resets it)
        spec = PARAMS.get(q["shape"])
        if spec and spec[0] in q.get("params", {}):
            self.param.setValue(float(q["params"][spec[0]]))
        self.impair.set_values(q.get("impairments"))
        if self._by_freq():
            self._plan()
        else:
            self._changed()
        self.status.setText(f"Set by the AI: {q['shape']} on TX CH{q['channel']}")
