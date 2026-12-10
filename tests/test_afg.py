"""AFG plays directly (no IQ), 8-bit above 2.5 GS/s; IQ limited to 2.5 GS/s; AI updates the tabs."""
from types import SimpleNamespace as NS


def _tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    def create(self, **kw):
        return NS(content=next(self.turns))

from proteus_driver import Proteus

from proteus_studio import tx_state
from proteus_studio.ai import Assistant


def _hist(p):
    return p.t._t.history if hasattr(p.t, "_t") else p.t.history


def test_ai_afg_request_is_direct_and_tells_the_tabs():
    seen = []
    tx_state.TX_LISTENERS.append(seen.append)
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 100e6})],
              [NS(type="text", text="Playing 100 MHz.")]]
    try:
        with Proteus.connect("sim") as p:
            a = Assistant(p, client=FakeClient(script))
            a.ask("100 MHz sine")
            assert ":SOUR:MODE DIR" in a.log and not any("NCO" in c for c in a.log)
        q = tx_state.LAST_QUICKSTART
        assert q["source"] == "ai" and q["requested_freq"] == 100e6 and q["freq"] == 100e6
        assert seen == ["afg"]
    finally:
        tx_state.TX_LISTENERS.remove(seen.append)


def test_ai_rf_signal_tells_the_vsg_tab():
    seen = []
    tx_state.TX_LISTENERS.append(seen.append)
    script = [[_tool("1", "play_rf_signal", {"center_freq_hz": 1e9, "signal": "16QAM",
                                             "params": {"symbol_rate": 20e6}})],
              [NS(type="text", text="ok")]]
    try:
        with Proteus.connect("sim") as p:
            Assistant(p, client=FakeClient(script)).ask("16QAM at 1 GHz")
        t = tx_state.LAST_TX
        assert seen == ["vsg"] and t["signal"] == "Digital modulation" and t["modulation"] == "16QAM"
        assert t["params"]["symbol_rate"] == 20e6 and t["interpolation"] == 8
    finally:
        tx_state.TX_LISTENERS.remove(seen.append)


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
    q = tx_state.LAST_QUICKSTART
    assert q["shape"] == "sine" and q["fs"] == 9e9 and q["freq"] == 1.5e9
    assert not any(":NCO" in c for c in a.log)


def test_ai_shape_change_keeps_the_frequency():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 123.456789e6,
                                            "sample_rate_hz": 9e9})],
              [_tool("2", "play_standard", {"channel": 1, "shape": "square", "params": {"duty": 25}})],
              [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        Assistant(p, client=FakeClient(script)).ask("sine, then make it a square")
    q = tx_state.LAST_QUICKSTART
    assert q["shape"] == "square" and q["fs"] == 9e9 and q["requested_freq"] == 123.456789e6
    assert abs(q["freq"] - 123.456789e6) < 10 and q["params"] == {"duty": 25}


def test_ai_raw_clock_change_rebuilds_the_afg_waveform():
    script = [[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 1e9,
                                            "sample_rate_hz": 2.5e9})],
              [_tool("2", "run_command", {"key": "ADVANCED_SCLK", "values": ["MAX"]})],
              [NS(type="text", text="ok")]]
    seen = []
    tx_state.TX_LISTENERS.append(seen.append)
    try:
        with Proteus.connect("sim") as p:
            Assistant(p, client=FakeClient(script)).ask("1 GHz sine, then max sample rate")
    finally:
        tx_state.TX_LISTENERS.remove(seen.append)
    q = tx_state.LAST_QUICKSTART
    assert q["fs"] == 9e9 and q["freq"] == 1e9 and q["shape"] == "sine"
    assert seen == ["afg", "afg"]                       # the AFG tab shows the new rate too


