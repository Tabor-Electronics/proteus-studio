"""Impairments: each IQ one is read back by the VSA; AFG noise/spur; AI plumbing."""
import json
from types import SimpleNamespace as NS

import numpy as np
from proteus_driver import Proteus, vsa
from proteus_driver.impairments import Impairments, impair_waveform
from proteus_driver.modulation import generate

from proteus_studio import tx_state
from proteus_studio.ai import Assistant

W = generate("16QAM", 10e6, 1.125e9, 1024, "RRC", 0.35)


def _measure(imp):
    wi = impair_waveform(W, Impairments.from_dict(imp))
    return vsa.analyze(np.tile(wi.iq, 2)[:200_000], W.iq_rate, "16QAM", 10e6, "RRC", 0.35).metrics, wi


def _tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    def create(self, **kw):
        return NS(content=next(self.turns))


def test_ai_impairments_reach_the_vsa_through_the_simulator():
    """Loopback: AI plays 16QAM with quadrature error and gain imbalance; the VSA reads them back."""
    script = [[_tool("1", "play_rf_signal", {"channel": 1, "center_freq_hz": 1.2e9, "signal": "16QAM",
                                             "params": {"symbol_rate": 10e6},
                                             "impairments": {"quadrature_error_deg": 2.0,
                                                             "gain_imbalance_db": 0.5}})],
              [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        a = Assistant(p, client=FakeClient(script))
        a.ask("16QAM with impairments")
        res = json.loads(a._measure_rx(p, {"channel": 1, "center_freq_hz": 1.2e9, "mode": "digital",
                                           "signal": "16QAM", "symbol_rate": 10e6}))
    assert tx_state.LAST_TX["impairments"] == {"gain_imbalance_db": 0.5, "quadrature_error_deg": 2.0}
    m = res.get("metrics", res)
    assert abs(m["Quadrature error (deg)"] - 2.0) < 0.3, m
    assert abs(m["IQ gain imbalance (dB)"] - 0.5) < 0.1, m


def test_ai_keeps_and_clears_afg_impairments():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 100e6,
                                            "impairments": {"snr_db": 30}})],
              [_tool("2", "play_standard", {"channel": 1, "shape": "square"})],
              [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        Assistant(p, client=FakeClient(script)).ask("noisy sine, then square")
    assert tx_state.LAST_QUICKSTART["impairments"] == {"snr_db": 30.0} and tx_state.LAST_QUICKSTART["shape"] == "square"
    script = [[_tool("1", "play_standard", {"channel": 1, "impairments": {}})], [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        Assistant(p, client=FakeClient(script)).ask("remove the noise")
    assert tx_state.LAST_QUICKSTART["impairments"] == {}
