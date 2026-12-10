"""One entry point for every TX: VSG signal, used by the GUI and by the AI assistant.

    from proteus_studio.signals import SIGNALS, build_signal
    w = build_signal("AM", iq_rate=1.125e9, mod_freq=5e6, am_depth=60)
    w = build_signal("64QAM", iq_rate=1.125e9, symbol_rate=20e6, filter="RRC", alpha=0.35)
    w = build_signal("Pulse", iq_rate=1.125e9, pulse_width=1e-6, pri=10e-6, chirp_bw=5e6)
    w = build_signal("Pulse", iq_rate=1.125e9, pulse_width=10e-6, pri=100e-6, pulse_shape="Gaussian")
"""
from __future__ import annotations

from .analog import ANALOG, generate_analog
from .modulation import MODULATIONS, IQWaveform, generate
from .pulse import generate_pulse

SIGNALS = (*ANALOG, *MODULATIONS, "Pulse")


def build_signal(signal: str, iq_rate: float, *, offset: float = 0.0,
                 # analog
                 mod_freq: float = 1e6, am_depth: float = 50.0, fm_deviation: float = 1e6,
                 pm_deviation_deg: float = 90.0, spacing: float = 1e6,
                 # digital
                 symbol_rate: float = 20e6, symbols: int = 1024, filter: str = "RRC", alpha: float = 0.35,
                 # pulse
                 pulse_width: float = 1e-6, pri: float = 10e-6, rise: float = 20e-9,
                 chirp_bw: float = 0.0, pulse_shape: str = "Rectangular") -> IQWaveform:
    s = signal.strip()
    up = s.upper()
    if up in MODULATIONS:
        return generate(up, symbol_rate, iq_rate, int(symbols), filter, alpha)
    if up == "PULSE":
        return generate_pulse(iq_rate, pulse_width, pri, rise, chirp_bw, offset, shape=pulse_shape)
    for a in ANALOG:
        if up == a.upper():
            return generate_analog(a, iq_rate, offset=offset, mod_freq=mod_freq, am_depth=am_depth,
                                   fm_deviation=fm_deviation, pm_deviation_deg=pm_deviation_deg,
                                   spacing=spacing)
    raise ValueError(f"unknown signal {signal!r}; choose from {SIGNALS}")
