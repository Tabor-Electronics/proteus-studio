"""TX: VSG / RX: VSA chain: modulation, demodulation, pulses, DDC decoding, simulator loopback."""
import numpy as np
import pytest
from proteus_driver import Proteus

RX_RATE = 140.625e6


def _channel(w, n, df=37e3, phase=0.7, t0=0.123e-6, snr_db=45, gain_db=0.0, quad_deg=0.0,
             offset=0.0, seed=2):
    """Loopback: transmitter IQ imbalance, carrier offset, timing offset, LO leakage and noise."""
    rng = np.random.default_rng(seed)
    x, m = w.iq, w.iq.size
    t = t0 + np.arange(n) / RX_RATE
    idx = (t * w.iq_rate) % m
    k = np.arange(m + 1)
    y = np.interp(idx, k, np.append(x.real, x.real[0])) + 1j * np.interp(idx, k, np.append(x.imag, x.imag[0]))
    # transmitter IQ imbalance (signal frame), then the carrier offset and phase of the link
    g, q = 10 ** (gain_db / 20), np.radians(quad_deg)
    y = y.real * np.sqrt(g) + 1j * (y.imag * np.cos(q) + y.real * np.sin(q)) / np.sqrt(g)
    y = y * np.exp(1j * (2 * np.pi * df * t + phase))
    p = np.mean(np.abs(y) ** 2)
    y = y + offset * np.sqrt(p)
    return y + np.sqrt(p / 10 ** (snr_db / 10) / 2) * (rng.normal(size=n) + 1j * rng.normal(size=n))


def test_vsg_and_vsa_panels_on_simulator():
    pytest.importorskip("pyqtgraph")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication

    from proteus_studio.gui.panels import vsa, vsg

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    p = Proteus.connect("sim")
    tx, rx = vsg.Panel(lambda: p), vsa.Panel(lambda: p)
    tx.mod.setCurrentText("32QAM")
    tx.rebuild()
    tx.play()
    assert tx.status.text().startswith("Playing")
    rx.match_tx()
    assert rx.mod.currentText() == "32QAM"
    rx.start(single=True)
    rx.worker.wait(10000)
    QCoreApplication.processEvents()
    rx._draw()                                  # what the display timer does
    t = rx.view.table
    assert t.rowCount() > 5 and t.item(0, 0).text() == "EVM rms (%)"
    assert float(t.item(0, 1).text()) < 1.0
    rx.stop()
    p.close()
    del app


