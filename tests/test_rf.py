"""TX: VSG / RX: VSA chain: modulation, demodulation, pulses, DDC decoding, simulator loopback."""
import numpy as np
import pytest

from proteus_studio import Proteus
from proteus_studio.modulation import MODULATIONS, constellation, generate
from proteus_studio.pulse import analyze_pulse, generate_pulse
from proteus_studio.rf import VSG, IQReceiver, decode_ddc
from proteus_studio.vsa import analyze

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


def test_constellation_sizes_and_power():
    for name, n in zip(MODULATIONS, (4, 8, 16, 32, 64, 128)):
        pts = constellation(name)
        assert pts.size == n and np.unique(np.round(pts, 9)).size == n
        assert np.isclose(np.mean(np.abs(pts) ** 2), 1.0)


def test_waveform_loops_and_fits_dac():
    w = generate("16QAM", 20e6, 1.125e9, 1000, "RRC", 0.35)
    assert w.iq.size % 32 == 0
    assert np.isclose(w.iq.size, w.symbols.size * w.iq_rate / w.symbol_rate)
    codes = w.interleaved_codes()
    assert codes.dtype == np.uint16 and codes.size == 2 * w.iq.size


def test_too_wide_signal_is_rejected():
    with pytest.raises(ValueError):
        generate("QPSK", 200e6, 140e6)


@pytest.mark.parametrize("mod", MODULATIONS)
def test_every_preset_demodulates_through_an_impaired_channel(mod):
    w = generate(mod, 20e6, 1.125e9, 1024, "RRC", 0.35)
    m = analyze(_channel(w, 9600), RX_RATE, mod, 20e6, "RRC", 0.35).metrics
    assert m["EVM rms (%)"] < 0.5
    assert abs(m["Frequency error (Hz)"] - 37e3) < 50


def test_iq_impairments_are_measured():
    w = generate("64QAM", 20e6, 1.125e9, 1024, "RRC", 0.35)
    y = _channel(w, 9600, gain_db=0.5, quad_deg=2.0, offset=10 ** (-30 / 20), snr_db=50)
    m = analyze(y, RX_RATE, "64QAM", 20e6, ref_symbols=w.symbols).metrics
    assert m["IQ sign from"] == "TX symbols"
    assert abs(m["IQ gain imbalance (dB)"] - 0.5) < 0.05
    assert abs(abs(m["Quadrature error (deg)"]) - 2.0) < 0.2
    assert abs(m["IQ offset (dB)"] + 30) < 1.0


def test_rc_filter_needs_no_matched_filter():
    w = generate("16QAM", 20e6, 1.125e9, 1024, "RC", 0.35)
    assert analyze(_channel(w, 9600, snr_db=50), RX_RATE, "16QAM", 20e6, "RC", 0.35).metrics["EVM rms (%)"] < 0.5


def test_pulse_parameters_are_measured():
    w = generate_pulse(1.125e9, width=1e-6, pri=10e-6, rise=20e-9, chirp_bw=5e6, freq_offset=1e6)
    m = analyze_pulse(_channel(w, 9600, df=0, snr_db=50), RX_RATE).metrics
    assert m["Pulses found"] >= 5
    assert abs(m["Pulse width (s)"] - 1e-6) < 10e-9
    assert abs(m["PRI (s)"] - w.extra["pri_s"]) < 5e-9
    assert abs(m["Chirp bandwidth (Hz)"] - 5e6) < 0.1e6
    assert abs(m["Carrier offset (Hz)"] - 1e6) < 20e3
    assert 10e-9 < m["Rise time 10-90% (s)"] < 35e-9


def test_decode_ddc_handles_32_and_16_bit_words():
    i, q = np.array([16384 + 100, 16384 - 50]), np.array([16384 - 7, 16384 + 3])
    words = np.empty(4, dtype=np.int64)
    words[0::2], words[1::2] = i, q
    for dt in ("<u4", "<u2"):
        z = decode_ddc(words.astype(dt).tobytes()) * 16384
        assert np.allclose(z, [100 - 7j, -50 + 3j])


def test_vsg_sends_proven_duc_sequence():
    with Proteus.connect("sim") as p:
        VSG(p).play(generate("QPSK", 10e6, 1.125e9), channel=1, cf=2.2e9, interpolation=8)
        h = p.t.history
        for cmd in (":SOUR:MODE DUC", ":SOUR:INT X8", ":SOUR:IQM ONE", ":FREQ:RAST 9000000000",
                    ":SOUR:NCO:CFR1 2200000000", ":OUTP ON"):
            assert cmd in h
        assert h.index(":FREQ:RAST 2.5e9") < h.index(":SOUR:MODE DUC")


@pytest.mark.parametrize("mod", ["QPSK", "128QAM"])
def test_simulator_rf_loopback(mod):
    with Proteus.connect("sim") as p:
        VSG(p).play(generate(mod, 20e6, 1.125e9), channel=2, cf=2.2e9, interpolation=8)
        rx = IQReceiver(p)
        rx.configure(channel=2, cf=2.2e9 + 50e3, adc_rate=2.25e9, length=9600)
        assert rx.decimation_known and np.isclose(rx.iq_rate, 2.25e9 / 16)
        m = analyze(rx.acquire_iq(), rx.iq_rate, mod, 20e6).metrics
        assert m["EVM rms (%)"] < 1.0
        assert abs(m["Frequency error (Hz)"] + 50e3) < 50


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


@pytest.mark.parametrize("kind,kw,key,want,tol", [
    ("AM", {"mod_freq": 5e6, "am_depth": 60}, "AM depth (%)", 60, 1.0),
    ("FM", {"mod_freq": 1e6, "fm_deviation": 3e6}, "FM deviation peak (Hz)", 3e6, 30e3),
    ("PM", {"mod_freq": 2e6, "pm_deviation_deg": 60}, "PM deviation peak (deg)", 60, 1.0),
    ("Two-tone", {"spacing": 2e6}, "Tone spacing (Hz)", 2e6, 20e3),
])
def test_analog_signals_measure_back(kind, kw, key, want, tol):
    from proteus_studio.analog import analyze_analog, generate_analog
    w = generate_analog(kind, 1.125e9, **kw)
    m = analyze_analog(_channel(w, 19200, df=25e3, snr_db=50), RX_RATE, kind).metrics
    assert abs(m[key] - want) < tol


def test_analog_loop_is_exact_for_round_frequencies():
    from proteus_studio.analog import generate_analog
    w = generate_analog("AM", 1.125e9, mod_freq=5e6, am_depth=60)
    assert w.extra["mod_freq_hz"] == 5e6 and w.iq.size % 32 == 0
    assert np.isclose(w.iq[0], w.iq[-1] * np.exp(0), atol=0.05)     # continuous across the loop


@pytest.mark.parametrize("shape", ["Gaussian", "Rectangular"])
def test_pulse_shapes_measure_back_through_loopback(shape):
    """10 us pulses every 100 us at 1 GHz: the request that once came back as the wrong shape."""
    from proteus_studio import rf
    from proteus_studio.signals import build_signal
    with Proteus.connect("sim") as p:
        w = build_signal("Pulse", 1.125e9, pulse_width=10e-6, pri=100e-6, pulse_shape=shape)
        VSG(p).play(w, channel=1, cf=1e9, interpolation=8)
        rx = IQReceiver(p)
        rx.configure(1, 1e9, 2.25e9, rf.record_length_for(100e-6, 2.25e9))
        m = analyze_pulse(rx.acquire_iq(), rx.iq_rate).metrics
        assert m["Pulse shape"].startswith("Bell" if shape == "Gaussian" else "Flat")
        assert abs(m["Pulse width (s)"] - 10e-6) < 0.1e-6
        assert abs(m["PRI (s)"] - 100e-6) < 0.1e-6


def test_noisy_slow_edges_give_one_edge_each():
    from proteus_studio.pulse import generate_pulse
    w = generate_pulse(1.125e9, width=10e-6, pri=100e-6, shape="Gaussian")
    y = _channel(w, 70000, df=0, snr_db=25)              # plenty of noise on the slow edges
    m = analyze_pulse(y, RX_RATE).metrics
    assert m["Pulses found"] in (4, 5)                   # 498 us capture: 4 or 5 whole pulses
    assert abs(m["PRI (s)"] - w.extra["pri_s"]) < 0.2e-6


def test_signal_wider_than_rx_is_refused_with_a_reason():
    w = generate("QPSK", 200e6, 1.125e9, 1024, "RC", 0.35)
    with pytest.raises(ValueError, match="too wide for the receiver.*about 94 MS/s"):
        analyze(_channel(w, 9600), RX_RATE, "QPSK", 200e6, "RC", 0.35)
