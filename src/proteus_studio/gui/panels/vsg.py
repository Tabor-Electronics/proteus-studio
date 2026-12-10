"""TX (generation) - VSG: digital modulation or pulses through the DUC.

Pick a QAM preset (or Pulse), the centre frequency and the filter. The same four
windows as the RX: VSA show the generated waveform, analysed exactly as the VSA
would (spectrum, I/Q or envelope, constellation or frequency in pulse, and a
table). "Download & play" sends the interleaved IQ pairs and sets up the DUC.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ... import rf
from ...analog import ANALOG, analyze_analog
from ...modulation import FILTERS, MODULATIONS
from ...pulse import PULSE_SHAPES, analyze_pulse
from ...signals import build_signal
from ...vsa import analyze, spectrum
from .. import theme
from ..fmt import eng
from ..fourview import FourView

MAX_ANALYSIS_SAMPLES = 1 << 18      # analyse at most this much of a long waveform

TITLE = "TX: VSG"
ORDER = 12

SIGNALS = ("Digital modulation", "Pulse", *ANALOG)


def _spin(lo, hi, val, dec=3, suffix="", step=None):
    w = QDoubleSpinBox(decimals=dec, minimum=lo, maximum=hi, value=val, suffix=suffix)
    if step:
        w.setSingleStep(step)
    return w


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        self.wave = None

        # ---- controls -------------------------------------------------------
        self.ch = QSpinBox(minimum=1, maximum=4, value=1)
        self.cf = _spin(0, 9, 2.2, 6, " GHz", 0.01)
        self.dac = _spin(0.5, 9, 9.0, 4, " GS/s", 0.25)
        self.interp = QComboBox()
        self.interp.addItems([f"X{n}" for n in rf.INTERPOLATIONS])
        self.interp.setCurrentText("X8")
        self.iq_rate_lbl = QLabel()
        self.sixdb = QCheckBox("+6 dB NCO gain")
        self.kind = QComboBox()
        self.kind.addItems(SIGNALS)

        self.mod = QComboBox()
        self.mod.addItems(MODULATIONS)
        self.mod.setCurrentText("16QAM")
        self.srate = _spin(0.001, 500, 20, 4, " MS/s", 1)
        self.nsym = QSpinBox(minimum=64, maximum=1_000_000, value=1024, singleStep=256)
        self.filt = QComboBox()
        self.filt.addItems(FILTERS)
        self.alpha = _spin(0.0, 1.0, 0.35, 3, "", 0.05)
        self.alpha_lbl = QLabel("Roll-off α")

        self.pw = _spin(0.001, 100000, 1.0, 3, " µs", 0.1)
        self.pri = _spin(0.01, 1000000, 10.0, 3, " µs", 1)
        self.rise = _spin(0.1, 100000, 20.0, 1, " ns", 5)
        self.chirp = _spin(-500, 500, 0.0, 3, " MHz", 1)
        self.pshape = QComboBox()
        self.pshape.addItems(PULSE_SHAPES)
        self.foff = _spin(-500, 500, 0.0, 3, " MHz", 1)
        self.modf = _spin(0.000001, 500, 5.0, 6, " MHz", 0.5)
        self.depth = _spin(0, 100, 50.0, 1, " %", 5)
        self.fmdev = _spin(0, 500, 1.0, 4, " MHz", 0.5)
        self.pmdev = _spin(0, 3600, 90.0, 1, " deg", 10)
        self.spacing = _spin(0.000001, 500, 1.0, 6, " MHz", 0.5)

        self.play_btn = QPushButton("Download && play")
        self.play_btn.setProperty("role", "run")
        self.play_btn.clicked.connect(self.play)
        self.off_btn = QPushButton("Output off")
        self.off_btn.setProperty("role", "secondary")
        self.off_btn.clicked.connect(self.output_off)
        self.status = QLabel()
        self.status.setWordWrap(True)

        form = QFormLayout()
        self._rows: dict[str, object] = {}

        def section(name):
            form.addRow(QLabel(name, objectName="sectionTitle"))

        section("Output (DUC)")
        for label, w in [("TX channel", self.ch), ("Centre frequency", self.cf), ("DAC clock", self.dac),
                         ("Interpolation", self.interp), ("IQ sample rate", self.iq_rate_lbl), ("", self.sixdb)]:
            form.addRow(label, w)
        section("Signal")
        form.addRow("Type", self.kind)
        for label, w in [("Modulation", self.mod), ("Symbol rate", self.srate), ("Symbols", self.nsym),
                         ("Filter", self.filt), (self.alpha_lbl, self.alpha),
                         ("Pulse shape", self.pshape), ("Pulse width (50 %)", self.pw), ("PRI", self.pri),
                         ("Rise / fall time", self.rise),
                         ("Chirp bandwidth", self.chirp), ("Modulating tone", self.modf),
                         ("AM depth", self.depth), ("FM deviation (peak)", self.fmdev),
                         ("PM deviation (peak)", self.pmdev), ("Tone spacing", self.spacing),
                         ("Offset from CF", self.foff)]:
            form.addRow(label, w)
        self._form = form
        btns = QHBoxLayout()
        btns.addWidget(self.play_btn)
        btns.addWidget(self.off_btn)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addLayout(btns)
        left.addWidget(self.status)
        left.addStretch()
        side_body = QWidget()
        side_body.setLayout(left)
        side = theme.scrolling(side_body, 300)          # scrolls on short screens

        # ---- four windows: the generated waveform, analysed like the VSA would --------
        self.view = FourView("Simulated quality")
        lay = QGridLayout(self)
        lay.addWidget(side, 0, 0)
        lay.addWidget(self.view, 0, 1)
        lay.setColumnStretch(1, 1)

        # ---- live preview -----------------------------------------------------
        self._timer = QTimer(singleShot=True, interval=150)
        self._timer.timeout.connect(self.rebuild)
        for w in (self.cf, self.dac, self.srate, self.alpha, self.pw, self.pri, self.rise, self.chirp, self.foff,
                  self.modf, self.depth, self.fmdev, self.pmdev, self.spacing):
            w.valueChanged.connect(self._changed)
        self.nsym.valueChanged.connect(self._changed)
        for w in (self.interp, self.kind, self.mod, self.filt, self.pshape):
            w.currentTextChanged.connect(self._changed)
        self._changed()

    # ---- helpers ---------------------------------------------------------------
    @property
    def interpolation(self) -> int:
        return int(self.interp.currentText()[1:])

    @property
    def iq_rate(self) -> float:
        return self.dac.value() * 1e9 / self.interpolation

    def _show_rows(self):
        k = self.kind.currentText()
        digital = (self.mod, self.srate, self.nsym, self.filt, self.alpha)
        gauss = self.pshape.currentText() == "Gaussian"
        pulse = (self.pshape, self.pw, self.pri, *(() if gauss else (self.rise,)), self.chirp, self.foff)
        shown = {"Digital modulation": digital, "Pulse": pulse, "Tone": (self.foff,),
                 "Two-tone": (self.spacing, self.foff), "AM": (self.modf, self.depth, self.foff),
                 "FM": (self.modf, self.fmdev, self.foff), "PM": (self.modf, self.pmdev, self.foff)}[k]
        for w in (*digital, *pulse, self.rise, self.modf, self.depth, self.fmdev, self.pmdev, self.spacing):
            self._form.setRowVisible(w, w in shown)
        f = self.filt.currentText()
        self.alpha_lbl.setText("BT" if f == "Gaussian" else "Roll-off α")
        self.alpha.setEnabled(f != "None")

    def _changed(self, *_):
        self._show_rows()
        self.iq_rate_lbl.setText(eng(self.iq_rate, "S/s"))
        self._timer.start()

    def signal_name(self) -> str:
        k = self.kind.currentText()
        return self.mod.currentText() if k == SIGNALS[0] else k

    def params(self) -> dict:
        return {"offset": self.foff.value() * 1e6, "mod_freq": self.modf.value() * 1e6,
                "am_depth": self.depth.value(), "fm_deviation": self.fmdev.value() * 1e6,
                "pm_deviation_deg": self.pmdev.value(), "spacing": self.spacing.value() * 1e6,
                "symbol_rate": self.srate.value() * 1e6, "symbols": self.nsym.value(),
                "filter": self.filt.currentText(), "alpha": self.alpha.value(),
                "pulse_width": self.pw.value() * 1e-6, "pri": self.pri.value() * 1e-6,
                "rise": self.rise.value() * 1e-9, "chirp_bw": self.chirp.value() * 1e6,
                "pulse_shape": self.pshape.currentText()}

    def build(self):
        return build_signal(self.signal_name(), self.iq_rate, **self.params())

    def rebuild(self):
        try:
            w = self.build()
        except Exception as e:  # noqa: BLE001
            self.wave = None
            self.status.setText(f"⚠ {e}")
            self.play_btn.setEnabled(False)
            return
        self.wave = w
        self.play_btn.setEnabled(True)
        self.status.setText("")
        cf = self.cf.value() * 1e9
        v = self.view
        try:
            if w.modulation in {a.upper() for a in ANALOG}:
                kind = self.kind.currentText()
                v.set_mode("analog")
                iq = np.tile(w.iq, max(1, min(8, MAX_ANALYSIS_SAMPLES // w.iq.size)))
                r = analyze_analog(iq, w.iq_rate, kind)
                v.show_analog(iq, w.iq_rate, r, spectrum(iq[:MAX_ANALYSIS_SAMPLES], w.iq_rate, cf))
                e = w.extra
                rows = [("IQ pairs", w.iq.size), ("IQ sample rate (S/s)", w.iq_rate),
                        ("PAPR (dB)", e["papr_db"])] + list(r.metrics.items())
                span = max(4 * e["bandwidth_hz"], 4 * abs(e["offset_hz"]), 2e6)
                centre = cf if abs(e["offset_hz"]) < span / 4 else cf + e["offset_hz"]
            elif w.modulation == "PULSE":
                v.set_mode("pulse")
                iq = np.tile(w.iq, max(2, min(4, MAX_ANALYSIS_SAMPLES // w.iq.size)))  # a few PRIs
                r = analyze_pulse(iq, w.iq_rate)
                v.show_pulse(iq, w.iq_rate, r, spectrum(iq[:MAX_ANALYSIS_SAMPLES], w.iq_rate, cf))
                e = w.extra
                rows = [("IQ pairs", w.iq.size), ("IQ sample rate (S/s)", w.iq_rate)] + list(r.metrics.items())
                span = 4 * max(abs(e["chirp_bw_hz"]), 4 / e["width_s"])
                centre = cf + self.foff.value() * 1e6
            else:
                v.set_mode("digital", w.modulation, "Simulated quality")
                iq = w.iq[:MAX_ANALYSIS_SAMPLES]
                r = analyze(iq, w.iq_rate, w.modulation, w.symbol_rate, w.filter, w.alpha, cf)
                v.show_digital(iq, w.iq_rate, r)
                e = w.extra
                rows = [("Symbols in waveform", w.symbols.size), ("IQ pairs", w.iq.size),
                        ("Samples per symbol", w.samples_per_symbol), ("Bandwidth (Hz)", e["bandwidth_hz"]),
                        ("PAPR (dB)", e["papr_db"])] + list(r.metrics.items())
                span, centre = 2.5 * e["bandwidth_hz"], cf
            v.show_table(rows)
            span = min(span, w.iq_rate)
            v.p_spec.setXRange(centre - span / 2, centre + span / 2, padding=0)
            v.p_time.enableAutoRange()
        except Exception as ex:  # noqa: BLE001 - preview problems must not block playing
            self.status.setText(f"Preview: {ex}")

    # ---- actions -------------------------------------------------------------------
    def play(self):
        p = self.get_inst()
        if p is None:
            self.status.setText("Not connected")
            return
        if self.wave is None:
            self.rebuild()
            if self.wave is None:
                return
        try:
            info = rf.VSG(p).play(self.wave, channel=self.ch.value(), cf=self.cf.value() * 1e9,
                                  interpolation=self.interpolation, six_db=self.sixdb.isChecked())
            p.check_errors()
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"Error: {e}")
            return
        w = self.wave
        rf.LAST_TX.update(channel=self.ch.value(), cf=self.cf.value() * 1e9, modulation=w.modulation,
                          symbol_rate=w.symbol_rate, filter=w.filter, alpha=w.alpha,
                          pri=w.extra.get("pri_s"), signal=self.kind.currentText())
        self.status.setText(f"Playing on TX{self.ch.value()} at {eng(self.cf.value() * 1e9, 'Hz')} "
                            f"(DAC {eng(info['dac_rate'], 'S/s')})")

    def output_off(self):
        p = self.get_inst()
        if p is not None:
            rf.VSG(p).stop(self.ch.value())
            self.status.setText(f"TX{self.ch.value()} output off")
