"""RX (analysis) - Scope tab: live digitizer display for Proteus AWT models.

Captures run in a background thread as fast as the interface allows; the
screen always shows the newest capture (older ones are skipped if drawing
falls behind). Time trace: x = sample number, y = raw ADC code (0..4095).
Measurement cursors: two vertical (samples) and two horizontal (ADC codes).
Move them with the mouse: drag a cursor (it highlights when you can grab it),
or double-click in the time plot to bring the nearest vertical and horizontal
cursor to that point.

Run only this tab:  proteus-studio --only scope
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pyqtgraph as pg
from proteus_driver.digitizer import (
    ADC_MAX,
    ADC_MID,
    Digitizer,
    ScopeSettings,
    find_trigger,
    spectrum_dbfs,
)
from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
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

from .. import rate, theme, threads
from ..follow import FollowAI

TITLE = "RX: Scope"
VIEW = "direct"                    # paired view this panel lives in
ORDER = 50

TRIG_MODES = ("Free run", "Rising edge", "Falling edge")

#: what "Defaults" puts back: capture settings, display, cursors and zoom
DEFAULTS = {
    "channel": "1", "rate_gsps": 5.4, "length": 19200, "range": "HIGH",
    "trig": "Rising edge", "level": ADC_MID, "fft": False, "cursors": True,
    "x1": 1000, "x2": 3000, "y1": 1024, "y2": 3072, "rate": rate.DEFAULT_RATE,
}


class _Capture(QThread):
    """Acquire + process in the background; hand the newest frame to the GUI."""

    failed = Signal(str)
    ready = Signal(float)                       # digitizer configured: its actual sample rate

    def __init__(self, dig: Digitizer, view, settings=None):
        super().__init__()
        self.dig, self.view = dig, view          # view: dict of display settings
        self.settings = settings                 # configured here, off the GUI thread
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
            frame, self._latest = self._latest, None
            return frame

    def run(self):
        try:
            if self.settings is not None:        # instrument I/O never blocks the window
                self.dig.configure(self.settings)
                self.ready.emit(float(getattr(self.dig, "actual_rate", self.settings.sample_rate)))
            while not self._stop.is_set():
                t0 = time.perf_counter()
                frame = self._process(self.dig.acquire())
                self.captures += 1
                with self._lock:
                    self._latest = frame
                if self.single:
                    break
                rate.pace(t0, self.period, self._stop)   # honour 'Update rate'; let the GUI run
        except Exception as e:  # noqa: BLE001 - report instrument errors in the tab
            self.failed.emit(str(e))

    def _process(self, x: np.ndarray) -> dict:
        v = dict(self.view)
        n = x.size
        shown = n // 2 if v["trig"] != "Free run" else n
        start, trig = 0, False
        if v["trig"] != "Free run":
            pre = shown // 10
            i = find_trigger(x, v["level"], "rising" if v["trig"] == "Rising edge" else "falling",
                             start=pre, stop=n - shown + pre)
            if i is not None:
                start, trig = i - pre, True
        frame = {"y": x[start:start + shown], "triggered": trig}
        if v["fft"]:
            frame["f"], frame["db"] = spectrum_dbfs(x, getattr(self.dig, "actual_rate", self.dig.settings.sample_rate))
        return frame


class Panel(FollowAI, QWidget):
    follows = "afg"                          # play this kind from the AI -> copy TX and run

    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        self.worker: _Capture | None = None
        self.dig: Digitizer | None = None
        self.view = {"trig": DEFAULTS["trig"], "level": float(DEFAULTS["level"]), "fft": DEFAULTS["fft"]}
        self._frames, self._t0 = 0, time.perf_counter()
        self._fs = 5.4e9

        # ---- controls -------------------------------------------------------
        self.chan = QComboBox()
        self.chan.addItems(["1", "2"])
        self.rate = QDoubleSpinBox(decimals=3, minimum=0.1, maximum=5.4, value=5.4, suffix=" GS/s")
        self.length = QSpinBox(minimum=96, maximum=10_000_000, value=19200, singleStep=96)
        self.rng = QComboBox()
        self.rng.addItems(["HIGH", "MED", "LOW"])
        self.trig = QComboBox()
        self.trig.addItems(TRIG_MODES)
        self.trig.setCurrentText(self.view["trig"])
        self.level = QSpinBox(minimum=0, maximum=ADC_MAX, value=ADC_MID)
        self.fft = QCheckBox("Show FFT", checked=DEFAULTS["fft"])
        self.cursors = QCheckBox("Cursors", checked=True)
        self.update_rate = rate.combo(DEFAULTS["rate"])
        self.update_rate.currentTextChanged.connect(self._rate_pick)
        self.run_btn, self.single_btn, self.stop_btn = (QPushButton(t) for t in ("Run", "Single", "Stop"))
        self.defaults_btn = QPushButton("Defaults")
        self.match_btn = QPushButton("Copy settings from TX")
        self.match_btn.setProperty("role", "secondary")
        self.match_btn.setToolTip("Set channel, length and trigger to suit what TX: AFG or TX: VSG last played")
        self.match_btn.clicked.connect(self.match_tx)
        self.defaults_btn.setToolTip("Reset every scope setting, the cursors and the zoom to their defaults")
        self.defaults_btn.clicked.connect(self.reset_defaults)
        self.run_btn.clicked.connect(lambda: self.start(single=False))
        self.single_btn.clicked.connect(lambda: self.start(single=True))
        self.stop_btn.clicked.connect(self.stop)
        self.status = QLabel("Stopped")
        self.readout = QLabel(objectName="readout")
        self.run_btn.setProperty("role", "run")
        self.stop_btn.setProperty("role", "secondary")
        self.single_btn.setProperty("role", "secondary")
        self.defaults_btn.setProperty("role", "secondary")

        form = QFormLayout()
        sections = [("Acquisition", [("RX channel", self.chan), ("Sample rate", self.rate),
                                     ("Length (samples)", self.length), ("Range", self.rng)]),
                    ("Trigger", [("Mode", self.trig), ("Level (code)", self.level)]),
                    ("Display", [("Update rate", self.update_rate), ("", self.fft), ("", self.cursors)])]
        for name, rows in sections:
            form.addRow(QLabel(name, objectName="sectionTitle"))
            for label, w in rows:
                form.addRow(label, w)
        btns = QHBoxLayout()
        for b in (self.run_btn, self.single_btn, self.stop_btn):
            btns.addWidget(b)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addWidget(self.match_btn)
        left.addLayout(btns)
        left.addWidget(self.defaults_btn)
        left.addWidget(self.status)
        left.addWidget(QLabel("Cursors", objectName="sectionTitle"))
        left.addWidget(self.readout)
        left.addStretch()

        # ---- plots ----------------------------------------------------------
        self.glw = pg.GraphicsLayoutWidget()
        self.tplot = self.glw.addPlot(row=0, col=0)
        self.tplot.setLabel("bottom", "Sample")
        self.tplot.setLabel("left", "ADC code")
        self.tplot.setYRange(0, ADC_MAX, padding=0.02)
        self.tplot.showGrid(x=True, y=True, alpha=0.3)
        self.tplot.setClipToView(True)
        self.tplot.setDownsampling(auto=True, mode="peak")
        self.tcurve = self.tplot.plot(pen=pg.mkPen(theme.TRACE, width=1), skipFiniteCheck=True)
        self.trig_line = pg.InfiniteLine(ADC_MID, angle=0, pen=pg.mkPen(theme.TRIGGER, style=pg.QtCore.Qt.DotLine))
        self.tplot.addItem(self.trig_line)

        self.fplot = self.glw.addPlot(row=1, col=0)
        self.fplot.setLabel("bottom", "Frequency", units="Hz")
        self.fplot.setLabel("left", "dBFS")
        self.fplot.setYRange(-120, 5, padding=0)
        self.fplot.showGrid(x=True, y=True, alpha=0.3)
        self.fplot.setClipToView(True)
        self.fplot.setDownsampling(auto=True, mode="peak")
        self.fcurve = self.fplot.plot(pen=pg.mkPen(theme.SPECTRUM, width=1), skipFiniteCheck=True)

        # ---- cursors (time plot) -------------------------------------------
        cur = {"movable": True, "label": "{value:.0f}", "labelOpts": {"position": 0.95, "color": "w"}}
        grab = pg.mkPen("w", width=3)                    # highlight when the mouse can grab it
        self.x1 = pg.InfiniteLine(1000, angle=90, pen=pg.mkPen(theme.CURSOR_X, width=2), hoverPen=grab, **cur)
        self.x2 = pg.InfiniteLine(3000, angle=90, pen=pg.mkPen(theme.CURSOR_X, width=2), hoverPen=grab, **cur)
        self.y1 = pg.InfiniteLine(1024, angle=0, pen=pg.mkPen(theme.CURSOR_Y, width=2), hoverPen=grab, **cur)
        self.y2 = pg.InfiniteLine(3072, angle=0, pen=pg.mkPen(theme.CURSOR_Y, width=2), hoverPen=grab, **cur)
        self._cursor_items = (self.x1, self.x2, self.y1, self.y2)
        for c in self._cursor_items:
            c.setZValue(10)                              # above the trace, so it is the one grabbed
            self.tplot.addItem(c)
            c.sigPositionChanged.connect(self._update_readout)
        self.tplot.scene().sigMouseClicked.connect(self._plot_clicked)
        # newest frame is picked up on a timer (max ~40/s): a fast capture loop
        # can't flood the event queue and freeze the window
        self._poll = QTimer(interval=25)
        self._poll.timeout.connect(self._draw)

        lay = QHBoxLayout(self)
        side_body = QWidget()
        side_body.setLayout(left)
        side = theme.scrolling(side_body, 280)          # scrolls on short screens
        lay.addWidget(side)
        lay.addWidget(self.glw, 1)

        # settings that only change the display apply live; capture settings restart
        self.trig.currentTextChanged.connect(self._view_changed)
        self.level.valueChanged.connect(self._view_changed)
        self.fft.toggled.connect(self._view_changed)
        self.cursors.toggled.connect(self._cursors_toggled)
        for w in (self.rate, self.length):
            w.editingFinished.connect(self._capture_changed)
        for w in (self.chan, self.rng):
            w.currentTextChanged.connect(self._capture_changed)
        self._update_readout()

        self.fplot.setVisible(DEFAULTS["fft"])          # FFT starts off; tick Show FFT to see it
        self._init_follow()

    # ---- defaults ---------------------------------------------------------------

    def _rate_pick(self, text: str):
        if self.worker is not None:
            self.worker.period = rate.period(text)

    def reset_defaults(self):
        """Put every setting, cursor and the zoom back to DEFAULTS.

        If the scope is running it restarts once with the default settings."""
        d = DEFAULTS
        was_running = self.worker is not None and not self.worker.single
        self.stop()
        widgets = (self.chan, self.rate, self.length, self.rng, self.trig, self.level, self.fft, self.cursors)
        for w in widgets:
            w.blockSignals(True)                 # apply everything first, react once
        self.chan.setCurrentText(d["channel"])
        self.rate.setValue(d["rate_gsps"])
        self.length.setValue(d["length"])
        self.rng.setCurrentText(d["range"])
        self.trig.setCurrentText(d["trig"])
        self.level.setValue(d["level"])
        self.fft.setChecked(d["fft"])
        self.cursors.setChecked(d["cursors"])
        self.update_rate.setCurrentText(d["rate"])
        for w in widgets:
            w.blockSignals(False)
        for c, key in zip(self._cursor_items, ("x1", "x2", "y1", "y2")):
            c.setValue(d[key])
        self._cursors_toggled(d["cursors"])
        self._view_changed()
        self.tplot.enableAutoRange(axis="x")
        self.tplot.setYRange(0, ADC_MAX, padding=0.02)
        self.fplot.enableAutoRange(axis="x")
        self.fplot.setYRange(-120, 5, padding=0)
        self._update_readout()
        if was_running:
            self.start(single=False)
        else:
            self.status.setText("Settings reset to defaults")

    # ---- run control ---------------------------------------------------------
    def settings(self) -> ScopeSettings:
        return ScopeSettings(channel=int(self.chan.currentText()), sample_rate=self.rate.value() * 1e9,
                             length=self.length.value(), range=self.rng.currentText())

    def match_tx(self):
        """Point the scope at whatever TX played last (AFG or VSG)."""
        qs, vsg = tx_state.LAST_QUICKSTART, tx_state.LAST_TX
        if not qs and not vsg:
            self.status.setText("Play something on TX: AFG or TX: VSG first")
            return
        running = self.worker is not None and not self.worker.single
        use_qs = bool(qs) and qs.get("t", 0) >= vsg.get("t", -1)
        src = qs if use_qs else vsg
        self.chan.setCurrentText(str(min(int(src["channel"]), 2)))
        fs = self.rate.value() * 1e9
        if use_qs:
            if qs["freq"] > 0:                  # show about 5 periods, or the whole segment if it is shorter
                span = 5 / qs["freq"] if qs["cycles"] >= 5 else qs["length"] / qs["fs"]
                note = f"{qs['shape']} at {qs['freq'] / 1e6:.6g} MHz"
                if qs["freq"] > fs / 2:
                    note += f" (above this rate's Nyquist, {fs / 2e9:g} GHz: it will alias)"
            else:                                # noise: one segment
                span = qs["length"] / qs["fs"]
                note = "noise"
            if self.trig.currentText() != "Free run" or qs["freq"] > 0:
                span *= 2                        # a triggered capture shows its second half
            n = int(np.ceil(span * fs / 96.0) * 96)
            self.length.setValue(int(min(max(n, 9600), self.length.maximum())))   # >= 9600 for a usable FFT
            self.trig.setCurrentText("Rising edge" if qs["freq"] > 0 else "Free run")
            self.level.setValue(ADC_MID)
            msg = f"Copied from TX: AFG: CH{src['channel']}, {note}"
        else:
            msg = (f"Copied channel from TX: VSG (CH{src['channel']}). An IQ/RF signal at "
                   f"{src['cf'] / 1e9:.4g} GHz is easier to read on RX: VSA")
        if running:
            self.start(False)
        self.status.setText(msg)

    def start(self, single: bool = False):
        p = self.get_inst()
        if p is None:
            self.status.setText("Not connected")
            return
        self.stop()
        try:
            if self.dig is None or self.dig.inst is not p:
                self.dig = Digitizer(p)
            s = self.settings()
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"Error: {e}")
            return
        self._fs = s.sample_rate
        self._view_changed()
        self.worker = _Capture(self.dig, self.view, s)
        self.worker.ready.connect(self._configured)
        self.worker.period = rate.period(self.update_rate.currentText())
        self.worker.single = single
        self.worker.failed.connect(lambda m: self.status.setText(f"Error: {m}"))
        self._frames, self._t0 = 0, time.perf_counter()
        self.worker.start()
        self._poll.start()
        self._rate_note = ""
        self.status.setText("Setting up…")

    def _configured(self, actual: float):
        """The capture thread has set up the digitizer: use the rate it really runs at."""
        s = self.worker.settings if self.worker is not None else None
        if s is None:
            return
        self._fs = actual
        if abs(actual - s.sample_rate) > 1e3:
            self._rate_note = f" · digitizer runs at {actual / 1e9:.4g} GS/s, not {s.sample_rate / 1e9:.4g}"
        self.status.setText(("Single…" if self.worker.single else "Running") + self._rate_note)

    def stop(self):
        self._poll.stop()
        if self.worker is not None:
            self.worker.stop()
            threads.retire(self.worker)            # never destroy a capture that's still running
            self.worker = None
            self.status.setText("Stopped")

    def hideEvent(self, e):  # leaving the tab / closing the window stops capture
        self.stop()
        super().hideEvent(e)

    def _capture_changed(self, *_):
        if self.worker is not None:
            self.start(single=False)

    def _view_changed(self, *_):
        self.view.update(trig=self.trig.currentText(), level=float(self.level.value()),
                         fft=self.fft.isChecked())
        self.trig_line.setValue(self.level.value())
        self.trig_line.setVisible(self.view["trig"] != "Free run")
        self.fplot.setVisible(self.view["fft"])

    def _cursors_toggled(self, on):
        for c in self._cursor_items:
            c.setVisible(on)
        self.readout.setVisible(on)

    # ---- drawing ---------------------------------------------------------------
    def _draw(self):
        if self.worker is None:
            return
        frame = self.worker.take()
        if frame is None:
            if self.worker.single and self.worker.isFinished():
                self._poll.stop()
            return
        self.tcurve.setData(frame["y"])
        if "db" in frame and self.view["fft"]:
            self.fcurve.setData(frame["f"], frame["db"])
        self._frames += 1
        dt = time.perf_counter() - self._t0
        if dt >= 0.5:
            caps = self.worker.captures
            tag = "" if frame["triggered"] or self.view["trig"] == "Free run" else "  (no trigger)"
            self.status.setText(f"Running: {self._frames / dt:.0f} screens/s, {caps / dt:.0f} captures/s{tag}{getattr(self, '_rate_note', '')}")
            self._frames, self._t0, self.worker.captures = 0, time.perf_counter(), 0
        if self.worker is not None and self.worker.single:
            self._poll.stop()
            self.status.setText("Single capture done" + ("" if frame["triggered"] or
                                self.view["trig"] == "Free run" else " (no trigger found)"))

    def _plot_clicked(self, ev):
        """Double-click in the time plot: move the nearest X and Y cursor there."""
        if not ev.double() or not self.cursors.isChecked():
            return
        vb = self.tplot.vb
        if not vb.sceneBoundingRect().contains(ev.scenePos()):
            return
        pt = vb.mapSceneToView(ev.scenePos())
        x, y = round(pt.x()), round(pt.y())
        min((self.x1, self.x2), key=lambda c: abs(c.value() - x)).setValue(x)
        min((self.y1, self.y2), key=lambda c: abs(c.value() - y)).setValue(y)
        ev.accept()

    def _update_readout(self, *_):
        x1, x2, y1, y2 = (c.value() for c in self._cursor_items)
        dx, dy = x2 - x1, y2 - y1
        dt = dx / self._fs
        freq = f"{1 / abs(dt) / 1e6:10.3f} MHz" if dx else "         -"
        self.readout.setText(
            f"X1 {x1:10.0f}  X2 {x2:10.0f}\n"
            f"ΔX {dx:10.0f} samples\n"
            f"Δt {dt * 1e9:10.3f} ns\n"
            f"1/Δt {freq}\n"
            f"Y1 {y1:10.0f}  Y2 {y2:10.0f}\n"
            f"ΔY {dy:10.0f} codes")
