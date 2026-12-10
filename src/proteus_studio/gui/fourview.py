"""The four-window display shared by TX: VSG (simulated) and RX: VSA (measured).

    spectrum            | time (I/Q, or pulse envelope)
    constellation       | measurement table
    (or freq. in pulse) |
"""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from proteus_driver.modulation import constellation
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .fmt import eng

UNITS = {"AM rate (Hz)": "Hz", "FM rate (Hz)": "Hz", "PM rate (Hz)": "Hz", "FM deviation peak (Hz)": "Hz",
         "Tone 1 offset (Hz)": "Hz", "Tone 2 offset (Hz)": "Hz", "Tone spacing (Hz)": "Hz",
         "Frequency error (Hz)": "Hz", "Carrier offset (Hz)": "Hz", "Chirp rate (Hz/s)": "Hz/s",
         "Chirp bandwidth (Hz)": "Hz", "Freq. deviation rms (Hz)": "Hz", "Pulse width (s)": "s",
         "PRI (s)": "s", "PRF (Hz)": "Hz", "Rise time 10-90% (s)": "s", "Fall time 90-10% (s)": "s",
         "Bandwidth (Hz)": "Hz", "Symbol rate (Sym/s)": "Sym/s", "IQ sample rate (S/s)": "S/s"}

GRID = "#1E3449"                   # faint row divider, close to the plots' grid lines
MAX_TIME_POINTS = 200_000          # longer traces are decimated for drawing only


def fmt_value(key: str, v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, (int, np.integer)):
        return str(v)
    unit = UNITS.get(key)
    return eng(float(v), unit) if unit else f"{float(v):.3f}"


class FourView(QWidget):
    def __init__(self, table_title: str = "Modulation quality"):
        super().__init__()
        self.w_spec, self.w_time, self.w_const = (pg.PlotWidget() for _ in range(3))
        self.p_spec, self.p_time, self.p_const = (w.getPlotItem() for w in (self.w_spec, self.w_time, self.w_const))
        for pl in (self.p_spec, self.p_time, self.p_const):
            pl.showGrid(x=True, y=True, alpha=0.3)
            pl.setClipToView(True)
        self.p_spec.setDownsampling(auto=True, mode="peak")
        self.p_time.setDownsampling(auto=True, mode="peak")
        self.p_spec.setTitle("Spectrum")
        self.p_spec.setLabel("bottom", "Frequency", units="Hz")
        self.p_spec.setLabel("left", "dB")
        self.spec_curve = self.p_spec.plot(pen=pg.mkPen(theme.SPECTRUM, width=1), skipFiniteCheck=True)
        self.i_curve = self.p_time.plot(pen=pg.mkPen(theme.TRACE, width=1), skipFiniteCheck=True)
        self.q_curve = self.p_time.plot(pen=pg.mkPen(theme.SPECTRUM, width=1), skipFiniteCheck=True)
        self.p_time.setLabel("bottom", "Time (µs)")
        self.ideal = pg.ScatterPlotItem(size=9, symbol="+", pen=pg.mkPen((255, 255, 255, 170), width=1), brush=None)
        self.meas = pg.ScatterPlotItem(size=4, pen=None, brush=pg.mkBrush(theme.GREEN))
        self.ifreq = pg.PlotCurveItem(pen=pg.mkPen(theme.TRACE, width=1))
        for it in (self.meas, self.ideal, self.ifreq):
            self.p_const.addItem(it)

        # Styled to look like the three plots: same dark panel, centred title, plot font and colours.
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Measurement", "Value"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.NoFrame)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {theme.PLOT_BG}; color: {theme.PLOT_FG}; border: none; }}"
            f"QTableWidget::item {{ border-bottom: 1px solid {GRID}; padding: 0 8px; }}"
            f"QHeaderView::section {{ background: {theme.PLOT_BG}; color: {theme.PLOT_FG}; border: none;"
            f" border-bottom: 1px solid {theme.PLOT_FG}; padding: 3px 8px; }}")
        box = QFrame(objectName="tableBox")
        box.setStyleSheet(f"QFrame#tableBox {{ background: {theme.PLOT_BG}; }}")
        tb = QVBoxLayout(box)
        tb.setContentsMargins(10, 6, 10, 10)
        tb.setSpacing(6)
        self.table_title = QLabel(table_title)
        self.table_title.setAlignment(Qt.AlignCenter)
        self.table_title.setStyleSheet(f"color: {theme.PLOT_FG}; font-size: 11pt; background: transparent;")
        tb.addWidget(self.table_title)
        tb.addWidget(self.table)

        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(self.w_spec, 0, 0)
        g.addWidget(self.w_time, 0, 1)
        g.addWidget(self.w_const, 1, 0)
        g.addWidget(box, 1, 1)
        for i in (0, 1):
            g.setColumnStretch(i, 1)
            g.setRowStretch(i, 1)
        self.set_mode(True, "16QAM")

    # ---- mode --------------------------------------------------------------------
    def set_mode(self, kind: str | bool = "digital", modulation: str | None = None,
                 what: str = "Modulation quality"):
        """kind: 'digital' (constellation), 'pulse' (frequency in pulse) or 'analog' (demodulated)."""
        if kind is True:
            kind = "digital"
        elif kind is False:
            kind = "pulse"
        if getattr(self, "kind", None) != kind:      # new kind of signal: forget the old zoom
            for pl in (self.p_spec, self.p_time, self.p_const):
                pl.enableAutoRange()
        self.kind = kind
        digital = kind == "digital"
        self.p_const.setTitle({"digital": "Constellation", "pulse": "Frequency in pulse"}.get(kind, "Demodulated"))
        self.p_time.setTitle("Envelope" if kind == "pulse" else "I / Q")
        self.table_title.setText({"digital": what, "pulse": "Pulse parameters"}.get(kind, "Analog measurements"))
        self.ideal.setVisible(digital)
        self.meas.setVisible(digital)
        self.ifreq.setVisible(not digital)
        self.p_const.setAspectLocked(digital)
        if digital:
            self.p_const.setLabel("bottom", "I")
            self.p_const.setLabel("left", "Q")
            self.p_time.setLabel("left", "Amplitude")
            if modulation:
                pts = constellation(modulation)
                self.ideal.setData(pts.real, pts.imag)
                lim = 1.1 * np.abs(pts).max() + 0.1
                self.p_const.setRange(xRange=(-lim, lim), yRange=(-lim, lim))
        elif kind == "pulse":
            self.p_const.setLabel("bottom", "Time in pulse (µs)")
            self.p_const.setLabel("left", "Frequency (MHz)")
            self.p_time.setLabel("left", "dB")
            self.q_curve.setData([], [])
            self.meas.setData([], [])
        else:
            self.p_const.setLabel("bottom", "Time (µs)")
            self.p_time.setLabel("left", "Amplitude")
            self.meas.setData([], [])

    def autorange(self):
        self.p_spec.enableAutoRange()
        self.p_time.enableAutoRange()

    # ---- data --------------------------------------------------------------------
    def show_iq(self, iq: np.ndarray, rate: float):
        step = max(1, iq.size // MAX_TIME_POINTS)
        t_us = np.arange(0, iq.size, step) / rate * 1e6
        self.i_curve.setData(t_us, iq.real[::step])
        self.q_curve.setData(t_us, iq.imag[::step])

    def show_spectrum(self, f, db):
        self.spec_curve.setData(f, db)

    def show_digital(self, iq, rate, result):
        self.show_spectrum(result.spectrum_f, result.spectrum_db)
        self.show_iq(iq, rate)
        self.meas.setData(result.symbols.real, result.symbols.imag)

    def show_pulse(self, iq, rate, result, spec):
        self.show_spectrum(*spec)
        step = max(1, iq.size // MAX_TIME_POINTS)
        self.i_curve.setData(result.t[::step] * 1e6, result.envelope_db[::step])
        self.q_curve.setData([], [])
        self.ifreq.setData(result.inst_freq_t * 1e6, result.inst_freq / 1e6)
        self.p_const.enableAutoRange()
        self.p_time.enableAutoRange(axis="x")

    def show_analog(self, iq, rate, result, spec):
        self.show_spectrum(*spec)
        self.show_iq(iq, rate)
        step = max(1, result.demod.size // MAX_TIME_POINTS)
        self.p_const.setLabel("left", result.demod_label)
        self.ifreq.setData(result.t[::step] * 1e6, result.demod[::step])
        self.p_const.enableAutoRange(axis="y")
        # zoom: a few modulation cycles in time, the carrier and sidebands in frequency
        m = result.metrics
        fmod = next((v for k, v in m.items() if k.endswith("rate (Hz)") or k == "Tone spacing (Hz)"), None)
        if fmod and fmod > 0:
            t_end = min(6 / fmod, iq.size / rate) * 1e6
            self.p_const.setXRange(0, t_end, padding=0)
            self.p_time.setXRange(0, t_end, padding=0)
            centre = spec[0][np.argmax(spec[1])]
            dev = m.get("FM deviation peak (Hz)", 0.0)
            half = 4 * fmod + 2 * dev
            self.p_spec.setXRange(centre - half, centre + half, padding=0)
        else:
            self.p_const.enableAutoRange(axis="x")

    def show_message(self, text: str):
        """One full-width, wrapped row: used for analysis errors."""
        t = self.table
        t.clearSpans()
        t.setRowCount(1)
        t.setWordWrap(True)
        item = QTableWidgetItem(text)
        t.setItem(0, 0, item)
        t.setItem(0, 1, QTableWidgetItem(""))
        t.setSpan(0, 0, 1, 2)
        t.resizeRowToContents(0)
        self._message = True

    def show_table(self, rows: list[tuple[str, object]]):
        if getattr(self, "_message", False):
            self.table.clearSpans()
            self.table.setRowCount(0)
            self._message = False
        if self.table.rowCount() != len(rows):
            self.table.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            for col, text in ((0, k), (1, fmt_value(k, v))):
                item = self.table.item(i, col)
                if item is None:
                    item = QTableWidgetItem()
                    if col == 1:
                        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.table.setItem(i, col, item)
                if item.text() != text:
                    item.setText(text)
