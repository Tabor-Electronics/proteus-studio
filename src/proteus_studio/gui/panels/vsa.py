"""RX (analysis) - VSA: four-window vector signal analyser on the DDC output.

Digital demod: spectrum, I/Q vs time, constellation and a table of modulation
quality metrics (EVM, MER, magnitude/phase error, frequency error, IQ offset,
gain imbalance, quadrature error). Pulse: spectrum, envelope, frequency within
the pulse, and pulse parameters (width, PRI, rise/fall, chirp...).
Captures and analysis run in a background thread; the screen shows the newest.
"""
from __future__ import annotations

import threading
import time

import numpy as np
from proteus_driver import rf
from proteus_driver.analog import ANALOG, analyze_analog
from proteus_driver.modulation import FILTERS, MODULATIONS
from proteus_driver.pulse import analyze_pulse
from proteus_driver.vsa import analyze, spectrum
from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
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

from proteus_studio import tx_state

from .. import rate, theme, threads
from ..fmt import eng
from ..follow import FollowAI
from ..fourview import FourView

TITLE = "RX: VSA"
VIEW = "iq"                        # paired view this panel lives in
ORDER = 55

MODES = ("Digital demod", "Pulse", "Analog demod")
DEFAULTS = {"channel": 1, "cf_ghz": 2.2, "adc_gsps": 2.25, "length": 9600, "range": "HIGH",
            "mode": MODES[0], "mod": "16QAM", "srate_msps": 20.0, "filter": "RRC", "alpha": 0.35,
            "rate": rate.DEFAULT_RATE}

def _spin(lo, hi, val, dec=3, suffix="", step=None):
    w = QDoubleSpinBox(decimals=dec, minimum=lo, maximum=hi, value=val, suffix=suffix)
    if step:
        w.setSingleStep(step)
    return w


class _Capture(QThread):
    failed = Signal(str)
    ready = Signal()                            # receiver configured

    def __init__(self, rx: rf.IQReceiver, cfg: dict, setup=None):
        super().__init__()
        self.rx, self.cfg = rx, cfg
        self.setup = setup                       # configure(...) args, run here, off the GUI thread
        self.single = False
        self.period = 0.0                           # seconds between captures (0 = max)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self.captures = 0

    def stop(self):
        self._stop.set()

    def take(self):
        with self._lock:
            f, self._latest = self._latest, None
            return f

    def run(self):
        try:
            if self.setup is not None:            # instrument I/O never blocks the window
                self.rx.configure(*self.setup)
                self.ready.emit()
            while not self._stop.is_set():
                t0 = time.perf_counter()
                frame = self._process(self.rx.acquire_iq())
                self.captures += 1
                with self._lock:
                    self._latest = frame
                if self.single:
                    break
                rate.pace(t0, self.period, self._stop)   # honour 'Update rate'; let the GUI run
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))

    def _process(self, iq: np.ndarray) -> dict:
        c = dict(self.cfg)
        rate = self.rx.iq_rate
        frame = {"iq": iq, "rate": rate, "mode": c["mode"], "error": None}
        try:
            if c["mode"] == MODES[0]:
                frame["vsa"] = analyze(iq, rate, c["mod"], c["srate"], c["filter"], c["alpha"], self.rx.cf,
                                       ref_symbols=tx_state.tx_symbols(c["mod"], c["srate"]))
            elif c["mode"] == MODES[2]:
                frame["analog"] = analyze_analog(iq, rate, c["analog"])
                frame["spec"] = spectrum(iq, rate, self.rx.cf)
            else:
                frame["pulse"] = analyze_pulse(iq, rate)
                frame["spec"] = spectrum(iq, rate, self.rx.cf)
        except Exception as e:  # noqa: BLE001 - keep running, show why this capture failed
            frame["error"] = str(e)
            frame["spec"] = spectrum(iq, rate, self.rx.cf)
        return frame


class Panel(FollowAI, QWidget):
    follows = "vsg"                          # play this kind from the AI -> copy TX and run

    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        self.worker: _Capture | None = None
        self.rx: rf.IQReceiver | None = None
        self.cfg: dict = {}
        self._frames, self._t0 = 0, time.perf_counter()

        d = DEFAULTS
        self.ch = QComboBox()
        self.ch.addItems(["1", "2"])
        self.cf = _spin(0, 9, d["cf_ghz"], 6, " GHz", 0.01)
        self.adc = _spin(0.5, 5.4, d["adc_gsps"], 4, " GS/s", 0.25)
        self.length = QSpinBox(minimum=960, maximum=10_000_000, value=d["length"], singleStep=960)
        self.rng = QComboBox()
        self.rng.addItems(["HIGH", "MED", "LOW"])
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mod = QComboBox()
        self.mod.addItems(MODULATIONS)
        self.mod.setCurrentText(d["mod"])
        self.srate = _spin(0.001, 500, d["srate_msps"], 4, " MS/s", 1)
        self.filt = QComboBox()
        self.filt.addItems(FILTERS)
        self.alpha = _spin(0.0, 1.0, d["alpha"], 3, "", 0.05)
        self.analog = QComboBox()
        self.analog.addItems(ANALOG)
        self.analog.setCurrentText("AM")
        self.match_btn = QPushButton("Copy settings from TX")
        self.match_btn.setProperty("role", "secondary")
        self.match_btn.setToolTip("Copy centre frequency, channel and signal type from what was last played (TX: VSG tab or AI assistant)")
        self.match_btn.clicked.connect(self.match_tx)
        self.run_btn, self.single_btn, self.stop_btn = (QPushButton(t) for t in ("Run", "Single", "Stop"))
        self.run_btn.setProperty("role", "run")
        self.single_btn.setProperty("role", "secondary")
        self.stop_btn.setProperty("role", "secondary")
        self.defaults_btn = QPushButton("Defaults")
        self.defaults_btn.setProperty("role", "secondary")
        self.run_btn.clicked.connect(lambda: self.start(False))
        self.single_btn.clicked.connect(lambda: self.start(True))
        self.stop_btn.clicked.connect(self.stop)
        self.defaults_btn.clicked.connect(self.reset_defaults)
        self.status = QLabel("Stopped")
        self.status.setWordWrap(True)
        self.rate_lbl = QLabel()
        self.update_rate = rate.combo(d["rate"])
        self.update_rate.currentTextChanged.connect(self._rate_pick)

        form = QFormLayout()
        self._digital = []

        def section(name):
            form.addRow(QLabel(name, objectName="sectionTitle"))

        section("Input (DDC)")
        for label, w in [("RX channel", self.ch), ("Centre frequency", self.cf), ("ADC clock", self.adc),
                         ("Record length", self.length), ("Range", self.rng), ("IQ sample rate", self.rate_lbl)]:
            form.addRow(label, w)
        section("Measurement")
        form.addRow("Mode", self.mode)
        for label, w in [("Modulation", self.mod), ("Symbol rate", self.srate), ("Filter", self.filt),
                         ("Roll-off α / BT", self.alpha)]:
            form.addRow(label, w)
            self._digital.append(w)
        form.addRow("Signal", self.analog)
        section("Display")
        form.addRow("Update rate", self.update_rate)
        self._form = form
        btns = QHBoxLayout()
        for b in (self.run_btn, self.single_btn, self.stop_btn):
            btns.addWidget(b)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addWidget(self.match_btn)
        left.addLayout(btns)
        left.addWidget(self.defaults_btn)
        left.addWidget(self.status)
        left.addStretch()
        side_body = QWidget()
        side_body.setLayout(left)
        side = theme.scrolling(side_body, 300)          # scrolls on short screens

        # ---- four displays + polling timer ------------------------------------
        self.view = FourView()
        lay = QGridLayout(self)
        lay.addWidget(side, 0, 0)
        lay.addWidget(self.view, 0, 1)
        lay.setColumnStretch(1, 1)
        # the screen picks up the newest frame on a timer (never more than ~40/s),
        # so a fast capture loop can't flood the event queue and freeze the window
        self._poll = QTimer(interval=25)
        self._poll.timeout.connect(self._draw)

        self.mode.currentTextChanged.connect(self._mode_changed)
        for w in (self.adc,):
            w.valueChanged.connect(self._rate_changed)
        for w in (self.cf, self.adc, self.length):
            w.editingFinished.connect(self._capture_changed)
        for w in (self.ch, self.rng):
            w.currentTextChanged.connect(self._capture_changed)
        for w in (self.mod, self.filt, self.analog):
            w.currentTextChanged.connect(self._cfg_changed)
        for w in (self.srate, self.alpha):
            w.valueChanged.connect(self._cfg_changed)
        self._mode_changed(self.mode.currentText())
        self._rate_changed()

        self._init_follow()

    # ---- settings ------------------------------------------------------------------

    def _rate_changed(self, *_):
        dec = self.rx.decimation if self.rx else rf.DEFAULT_DECIMATION
        known = "" if (self.rx and self.rx.decimation_known) else " (assumed)"
        self.rate_lbl.setText(f"{eng(self.adc.value() * 1e9 / dec, 'S/s')}  ÷{dec}{known}")

    def _mode_changed(self, mode):
        digital = mode == MODES[0]
        for w in self._digital:
            self._form.setRowVisible(w, digital)
        self._form.setRowVisible(self.analog, mode == MODES[2])
        self._cfg_changed()

    def _cfg_changed(self, *_):
        self.cfg.update(mode=self.mode.currentText(), mod=self.mod.currentText(),
                        srate=self.srate.value() * 1e6, filter=self.filt.currentText(),
                        alpha=self.alpha.value(), analog=self.analog.currentText())
        kind = {MODES[0]: "digital", MODES[1]: "pulse", MODES[2]: "analog"}[self.cfg["mode"]]
        self.view.set_mode(kind, self.cfg["mod"])

    def _capture_changed(self, *_):
        if self.worker is not None:
            self.start(False)

    def match_tx(self):
        tx = tx_state.LAST_TX
        if not tx:
            self.status.setText("Play something on TX: VSG first")
            return
        self.cf.setValue(tx["cf"] / 1e9)
        self.ch.setCurrentText(str(min(tx["channel"], 2)))
        if tx.get("signal") == "Pulse":
            self.mode.setCurrentText(MODES[1])
            if tx.get("pri"):                         # hold at least 2.5 PRIs
                dec = self.rx.decimation if self.rx else rf.DEFAULT_DECIMATION
                need = rf.record_length_for(tx["pri"], self.adc.value() * 1e9, dec)
                if need > self.length.value():
                    self.length.setValue(min(need, self.length.maximum()))
        elif tx.get("signal") in ANALOG:
            self.mode.setCurrentText(MODES[2])
            self.analog.setCurrentText(tx["signal"])
        else:
            self.mode.setCurrentText(MODES[0])
            self.mod.setCurrentText(tx["modulation"])
            self.srate.setValue(tx["symbol_rate"] / 1e6)
            self.filt.setCurrentText(tx["filter"])
            self.alpha.setValue(tx["alpha"])
        self.status.setText("Settings copied from TX: VSG")
        self._capture_changed()

    def _rate_pick(self, text: str):
        if self.worker is not None:
            self.worker.period = rate.period(text)

    def reset_defaults(self):
        running = self.worker is not None and not self.worker.single
        self.stop()
        d = DEFAULTS
        self.ch.setCurrentText(str(d["channel"]))
        self.cf.setValue(d["cf_ghz"])
        self.adc.setValue(d["adc_gsps"])
        self.length.setValue(d["length"])
        self.rng.setCurrentText(d["range"])
        self.mode.setCurrentText(d["mode"])
        self.mod.setCurrentText(d["mod"])
        self.srate.setValue(d["srate_msps"])
        self.filt.setCurrentText(d["filter"])
        self.alpha.setValue(d["alpha"])
        self.update_rate.setCurrentText(d["rate"])
        self.view.autorange()
        if running:
            self.start(False)
        else:
            self.status.setText("Settings reset to defaults")

    # ---- run control -----------------------------------------------------------------
    def _auto_length(self) -> str:
        """Lengthen the record so digital demod gets ~400 symbols (and pulses 2.5 PRIs)."""
        dec = self.rx.decimation if self.rx else rf.DEFAULT_DECIMATION
        if self.mode.currentText() == MODES[0]:
            need = rf.record_length_for_symbols(self.srate.value() * 1e6, self.adc.value() * 1e9, dec)
        else:
            return ""
        if need > self.length.value():
            self.length.setValue(min(need, self.length.maximum()))
            return f" (record length raised to {self.length.value()} to hold enough symbols)"
        return ""

    def start(self, single=False):
        p = self.get_inst()
        if p is None:
            self.status.setText("Not connected")
            return
        self.stop()
        note = self._auto_length()
        if self.rx is None or self.rx.inst is not p:
            self.rx = rf.IQReceiver(p)
        setup = (int(self.ch.currentText()), self.cf.value() * 1e9, self.adc.value() * 1e9,
                 self.length.value(), self.rng.currentText())
        self._cfg_changed()                       # analysis settings: no instrument I/O
        self.worker = _Capture(self.rx, self.cfg, setup)
        self.worker.ready.connect(lambda n=note, w=self.worker: self._configured(w, n))
        self.worker.period = rate.period(self.update_rate.currentText())
        self.worker.single = single
        self.worker.failed.connect(lambda m: self.status.setText(f"Error: {m}"))
        self._frames, self._t0 = 0, time.perf_counter()
        self.worker.start()
        self._poll.start()
        self.status.setText("Setting up…" + note)

    def _configured(self, worker, note: str):
        """The capture thread has set up the DDC: show the real IQ rate."""
        if worker is not self.worker:
            return
        self._rate_changed()
        self.status.setText(("Single…" if worker.single else "Running") + note)

    def stop(self):
        self._poll.stop()
        if self.worker is not None:
            self.worker.stop()
            threads.retire(self.worker)            # never destroy a capture that's still running
            self.worker = None
            self.status.setText("Stopped")

    def hideEvent(self, e):
        self.stop()
        super().hideEvent(e)

    # ---- drawing ---------------------------------------------------------------------
    def _draw(self):
        if self.worker is None:
            return
        fr = self.worker.take()
        if fr is None:
            if self.worker.single and self.worker.isFinished():
                self._poll.stop()
            return
        iq, rate, v = fr["iq"], fr["rate"], self.view
        if "vsa" in fr:
            v.show_digital(iq, rate, fr["vsa"])
            rows = list(fr["vsa"].metrics.items())
        elif "analog" in fr:
            v.show_analog(iq, rate, fr["analog"], fr["spec"])
            rows = list(fr["analog"].metrics.items())
        elif "pulse" in fr:
            v.show_pulse(iq, rate, fr["pulse"], fr["spec"])
            rows = list(fr["pulse"].metrics.items())
        else:
            v.show_spectrum(*fr["spec"])
            v.show_iq(iq, rate)
            rows = []
        if fr["error"]:
            v.show_message(f"Can't analyse this capture: {fr['error']}")
        else:
            v.show_table(rows)

        self._frames += 1
        dt = time.perf_counter() - self._t0
        if self.worker.single:
            self._poll.stop()
            self.status.setText("Single capture done" + (f": {fr['error']}" if fr["error"] else ""))
        elif dt >= 0.5:
            self.status.setText(f"Running: {self._frames / dt:.1f} updates/s, "
                                f"{self.worker.captures / dt:.1f} captures/s")
            self._frames, self._t0, self.worker.captures = 0, time.perf_counter(), 0
