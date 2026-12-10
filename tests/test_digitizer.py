import numpy as np
import pytest

from proteus_studio import Proteus
from proteus_studio.digitizer import ADC_MID, Digitizer, ScopeSettings, find_trigger, spectrum_dbfs


def _loopback_sine(p, cycles=4, length=4096, rate=2.5e9):
    c = p.channel(1)
    c.sample_rate = rate
    c.amplitude = 0.5
    c.play_standard("sine", length, cycles=cycles)
    c.output = True
    return rate * cycles / length                     # expected frequency, Hz


def test_configure_sends_verified_sequence():
    with Proteus.connect("sim") as p:
        d = Digitizer(p)
        d.configure(ScopeSettings(channel=2, sample_rate=2.7e9, length=9600, range="LOW"))
        h = p.t.history
        for cmd in (":DIG:MODE SING", ":DIG:FREQ 2.7e+09", ":DIG:CHAN:SEL 2", ":DIG:CHAN:RANG LOW",
                    ":DIG:TRIG:SOURCE CPU", ":DIG:ACQuire:FRAM:DEF 1,9600", ":DIG:DATA:TYPE FRAM"):
            assert cmd in h
        assert d.num_bytes == 9600 * 2


def test_acquire_returns_codes_of_requested_length():
    with Proteus.connect("sim") as p:
        _loopback_sine(p)
        d = Digitizer(p)
        d.configure(ScopeSettings(length=4800))
        x = d.acquire()
        assert x.dtype == np.uint16 and x.size == 4800
        assert 0 <= x.min() and x.max() <= 4095
        assert x.max() - x.min() > 1000                # a real signal, not just noise


def test_acquire_needs_configure():
    with Proteus.connect("sim") as p, pytest.raises(RuntimeError):
        Digitizer(p).acquire()


def test_spectrum_peak_at_loopback_frequency():
    with Proteus.connect("sim") as p:
        f0 = _loopback_sine(p)
        d = Digitizer(p)
        d.configure(ScopeSettings(sample_rate=5.4e9, length=96000))
        f, db = spectrum_dbfs(d.acquire(), 5.4e9)
        k = int(np.argmax(db[3:])) + 3
        assert abs(f[k] - f0) <= 2 * (f[1] - f[0])
        assert -9 < db[k] < -3                         # 0.5 Vpp into a 1 Vpp range = -6 dBFS


def test_find_trigger():
    x = np.array([0, 100, 3000, 3000, 100, 3000], dtype=np.uint16)
    assert find_trigger(x, ADC_MID, "rising") == 2
    assert find_trigger(x, ADC_MID, "falling") == 4
    assert find_trigger(x, ADC_MID, "rising", start=3) == 5
    assert find_trigger(np.zeros(10, np.uint16), ADC_MID) is None


def test_scope_panel_runs_on_simulator(qtbot=None):
    pytest.importorskip("pyqtgraph")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication

    from proteus_studio.gui.panels import scope

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    p = Proteus.connect("sim")
    _loopback_sine(p)
    panel = scope.Panel(lambda: p)
    panel.length.setValue(4800)
    panel.start(single=True)
    panel.worker.wait(5000)
    QCoreApplication.processEvents()
    panel._draw()                               # what the display timer does
    assert panel.tcurve.getData()[1] is not None
    panel.stop()
    p.close()
    del app


def test_scope_defaults_button_resets_settings():
    pytest.importorskip("pyqtgraph")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from proteus_studio.gui.panels import scope

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    panel = scope.Panel(lambda: None)
    panel.chan.setCurrentText("2")
    panel.length.setValue(960)
    panel.rng.setCurrentText("LOW")
    panel.trig.setCurrentText("Free run")
    panel.fft.setChecked(True)                      # FFT is off by default
    panel.x1.setValue(5)
    panel.reset_defaults()
    d = scope.DEFAULTS
    assert panel.settings().channel == int(d["channel"])
    assert panel.settings().length == d["length"]
    assert panel.settings().range == d["range"]
    assert panel.view["trig"] == d["trig"] and panel.view["fft"] is False
    assert panel.x1.value() == d["x1"]
    del app


def test_scope_cursor_drag_updates_readout():
    pytest.importorskip("pyqtgraph")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from proteus_studio.gui.panels import scope

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    panel = scope.Panel(lambda: None)
    assert all(c.movable for c in panel._cursor_items)
    panel.x1.setValue(100)
    panel.x2.setValue(640)                      # what a mouse drag does
    assert "ΔX        540 samples" in panel.readout.text()
    del app
