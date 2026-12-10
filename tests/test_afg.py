"""AFG plays directly (no IQ), 8-bit above 2.5 GS/s; IQ limited to 2.5 GS/s; AI updates the tabs."""
from types import SimpleNamespace as NS

import pytest


def _tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    def create(self, **kw):
        return NS(content=next(self.turns))

from proteus_studio import Proteus, afg, rf
from proteus_studio.ai import Assistant
from proteus_studio.modulation import generate
from proteus_studio.transport import simulated as sim


def _hist(p):
    return p.t._t.history if hasattr(p.t, "_t") else p.t.history


def test_rate_never_decides_the_sample_size():
    assert afg.dac_bits_for(2.5e9) == 16 and afg.dac_bits_for(9e9) == 16


def test_unanswered_dac_query_falls_back_to_model_and_is_retried(monkeypatch):
    monkeypatch.setitem(sim.RESPONSES, ":SYST:INF:DAC?", "")          # no usable answer
    with Proteus.connect("sim") as p:                                  # sim IDN: P2584M
        assert afg.dac_bits_for(9e9, p) == 16 and afg.dac_mode(p) is None
        monkeypatch.setitem(sim.RESPONSES, ":SYST:INF:DAC?", "M0")    # answers later: used
        assert afg.dac_mode(p) == "M0"
    monkeypatch.setitem(sim.RESPONSES, ":SYST:INF:DAC?", "")
    monkeypatch.setitem(sim.RESPONSES, "*IDN?", "Tabor Electronics,P9082M,1,1.0")
    with Proteus.connect("sim") as p:
        assert afg.dac_bits_for(1e9, p) == 8


def test_model_decides_the_sample_size(monkeypatch):
    monkeypatch.setitem(sim.RESPONSES, ":SYST:INF:DAC?", "M1")         # ignored for a known model
    for idn, bits in (("Tabor Electronics,P9484M,1,1.240", 16), ("Tabor Electronics,P9082M,1,1.0", 8)):
        monkeypatch.setitem(sim.RESPONSES, "*IDN?", idn)
        with Proteus.connect("sim") as p:
            assert afg.dac_bits_for(9e9, p) == bits


def test_unknown_model_asks_the_instrument(monkeypatch):
    monkeypatch.setitem(sim.RESPONSES, "*IDN?", "Someone,X1,1,1")
    monkeypatch.setitem(sim.RESPONSES, ":SYST:INF:DAC?", "M1")
    with Proteus.connect("sim") as p:
        assert afg.dac_bits_for(1e9, p) == 8


@pytest.mark.parametrize("fs,model,bits", [(2.5e9, "P9484M", 16), (9e9, "P9484M", 16), (9e9, "P9082M", 8)])
def test_afg_plays_direct_with_right_sample_size(monkeypatch, fs, model, bits):
    monkeypatch.setitem(sim.RESPONSES, "*IDN?", f"Tabor Electronics,{model},1,1.240")
    with Proteus.connect("sim") as p:
        info = afg.play(p, 1, "sine", fs, 1600, 64)
        h = _hist(p)
        assert info["dac_bits"] == bits
        assert h.index(":SOUR:MODE DIR") < h.index(":SOUR:INT NONE") < h.index(f":FREQ:RAST {fs:.12g}") \
            < h.index(":TRAC:DEF 1,1600")
        assert f"<{1600 * bits // 8} bytes>" in "".join(h)
        assert not any("NCO" in c or "DUC" in c for c in h)


def test_afg_rate_limit():
    with Proteus.connect("sim") as p, pytest.raises(ValueError):
        afg.play(p, 1, "sine", 10e9, 1600, 64)


def test_iq_rate_limits():
    rf.check_iq_rates(9e9 / 4, 4)                       # 2.25 GS/s IQ: fine
    with pytest.raises(ValueError, match="2.5 GS/s IQ limit"):
        rf.check_iq_rates(9e9 / 2, 2)                   # 4.5 GS/s IQ: refused
    w = generate("QPSK", 10e6, 4.5e9, 256)
    with Proteus.connect("sim") as p, pytest.raises(ValueError):
        rf.VSG(p).play(w, interpolation=2)


def test_ai_afg_request_is_direct_and_tells_the_tabs():
    seen = []
    rf.TX_LISTENERS.append(seen.append)
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 100e6})],
              [NS(type="text", text="Playing 100 MHz.")]]
    try:
        with Proteus.connect("sim") as p:
            a = Assistant(p, client=FakeClient(script))
            a.ask("100 MHz sine")
            assert ":SOUR:MODE DIR" in a.log and not any("NCO" in c for c in a.log)
        q = rf.LAST_QUICKSTART
        assert q["source"] == "ai" and q["requested_freq"] == 100e6 and q["freq"] == 100e6
        assert seen == ["afg"]
    finally:
        rf.TX_LISTENERS.remove(seen.append)


def test_ai_rf_signal_tells_the_vsg_tab():
    seen = []
    rf.TX_LISTENERS.append(seen.append)
    script = [[_tool("1", "play_rf_signal", {"center_freq_hz": 1e9, "signal": "16QAM",
                                             "params": {"symbol_rate": 20e6}})],
              [NS(type="text", text="ok")]]
    try:
        with Proteus.connect("sim") as p:
            Assistant(p, client=FakeClient(script)).ask("16QAM at 1 GHz")
        t = rf.LAST_TX
        assert seen == ["vsg"] and t["signal"] == "Digital modulation" and t["modulation"] == "16QAM"
        assert t["params"]["symbol_rate"] == 20e6 and t["interpolation"] == 8
    finally:
        rf.TX_LISTENERS.remove(seen.append)


def test_ai_moves_an_afg_frequency_by_rebuilding_not_the_nco():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 1e9,
                                            "sample_rate_hz": 9e9})],
              [_tool("2", "run_command", {"key": "NCO_CARRIER_FREQUENCY1", "values": ["1.5e9"]})],
              [_tool("3", "play_standard", {"channel": 1, "frequency_hz": 1.5e9})],
              [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        a = Assistant(p, client=FakeClient(script))
        seen = []
        orig = a._call
        a._call = lambda n, args: seen.append(orig(n, args)) or seen[-1]
        a.ask("1 GHz sine, then move it to 1.5 GHz")
    assert seen[1][1] and "direct (AFG) mode" in seen[1][0]          # NCO refused, with the way forward
    q = rf.LAST_QUICKSTART
    assert q["shape"] == "sine" and q["fs"] == 9e9 and q["freq"] == 1.5e9
    assert not any(":NCO" in c for c in a.log)


def test_ai_shape_change_keeps_the_frequency():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 123.456789e6,
                                            "sample_rate_hz": 9e9})],
              [_tool("2", "play_standard", {"channel": 1, "shape": "square", "params": {"duty": 25}})],
              [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        Assistant(p, client=FakeClient(script)).ask("sine, then make it a square")
    q = rf.LAST_QUICKSTART
    assert q["shape"] == "square" and q["fs"] == 9e9 and q["requested_freq"] == 123.456789e6
    assert abs(q["freq"] - 123.456789e6) < 10 and q["params"] == {"duty": 25}


def test_ai_raw_clock_change_rebuilds_the_afg_waveform():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 1e9,
                                            "sample_rate_hz": 2.5e9})],
              [_tool("2", "run_command", {"key": "ADVANCED_SCLK", "values": ["MAX"]})],
              [NS(type="text", text="ok")]]
    seen = []
    rf.TX_LISTENERS.append(seen.append)
    try:
        with Proteus.connect("sim") as p:
            Assistant(p, client=FakeClient(script)).ask("1 GHz sine, then max sample rate")
    finally:
        rf.TX_LISTENERS.remove(seen.append)
    q = rf.LAST_QUICKSTART
    assert q["fs"] == 9e9 and q["freq"] == 1e9 and q["shape"] == "sine"
    assert seen == ["afg", "afg"]                       # the AFG tab shows the new rate too


def test_busy_instrument_is_retried_once(monkeypatch):
    with Proteus.connect("sim") as p:
        replies = iter(["11, Resource temporarily unavailable"])
        real = p.query
        monkeypatch.setattr(p, "query", lambda c: next(replies, None) or real(c) if c == ":SYST:ERR?" else real(c))
        afg.play(p, 1, "sine", 2.5e9, 1600, 64)                      # first check busy, retry passes
        h = _hist(p)
        assert h.count(":INST:CHAN 1") == 2
