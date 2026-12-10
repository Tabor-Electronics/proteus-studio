"""Stopping a capture that is stuck in a slow transfer must not crash the app."""
import gc
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from proteus_driver import Proteus
from proteus_driver.digitizer import Digitizer


def test_stop_during_slow_capture_parks_the_thread(monkeypatch):
    from proteus_studio.gui import threads
    from proteus_studio.gui.panels import scope

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    real = Digitizer.acquire_raw

    def slow(self):
        time.sleep(1.5)                    # longer than retire()'s wait
        return real(self)
    monkeypatch.setattr(Digitizer, "acquire_raw", slow)
    with Proteus.connect("sim") as p:
        panel = scope.Panel(lambda: p)
        panel.start(False)
        time.sleep(0.2)
        panel.stop()                       # used to wait 3 s, then destroy the running thread
        assert panel.worker is None and len(threads._RETIRED) == 1
        del panel
        gc.collect()
        t = time.time()
        while threads._RETIRED and time.time() - t < 5:
            app.processEvents()
            time.sleep(0.05)
        assert not threads._RETIRED        # it finished and was released


@pytest.mark.parametrize("panel_name", ["scope", "vsa"])
def test_setup_runs_off_the_gui_thread(monkeypatch, panel_name):
    """A slow or dead instrument during setup must not freeze the window."""
    import importlib

    from proteus_driver import rf

    from proteus_studio.gui import threads

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    mod = importlib.import_module(f"proteus_studio.gui.panels.{panel_name}")
    target = Digitizer if panel_name == "scope" else rf.IQReceiver

    def stuck(self, *a, **k):
        time.sleep(1.0)
        raise TimeoutError("VI_ERROR_TMO: Timeout expired")
    monkeypatch.setattr(target, "configure", stuck)
    with Proteus.connect("sim") as p:
        panel = mod.Panel(lambda: p)
        t = time.perf_counter()
        panel.start(False)
        assert time.perf_counter() - t < 0.5            # start() returns at once
        assert panel.status.text().startswith("Setting up")
        t = time.time()
        while "Error" not in panel.status.text() and time.time() - t < 5:
            app.processEvents()
            time.sleep(0.02)
        assert "Timeout" in panel.status.text()
        panel.stop()
    t = time.time()
    while threads._RETIRED and time.time() - t < 5:
        app.processEvents()
        time.sleep(0.05)
