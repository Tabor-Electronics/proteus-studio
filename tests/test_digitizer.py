import pytest
from proteus_driver import Proteus


def _loopback_sine(p, cycles=4, length=4096, rate=2.5e9):
    c = p.channel(1)
    c.sample_rate = rate
    c.amplitude = 0.5
    c.play_standard("sine", length, cycles=cycles)
    c.output = True
    return rate * cycles / length                     # expected frequency, Hz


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
