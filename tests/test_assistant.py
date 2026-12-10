"""Assistant tool loop, with a scripted fake Claude client (no network)."""
from types import SimpleNamespace as NS

from proteus_studio import Proteus
from proteus_studio.ai import Assistant


def _tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    def create(self, **kw):
        return NS(content=next(self.turns))


def test_assistant_drives_api_and_logs_scpi():
    script = [
        [_tool("1", "play_standard", {"channel": 2, "shape": "square", "length": 1024,
                                      "cycles": 4, "params": {"duty": 25}})],
        [_tool("2", "set_channel", {"channel": 2, "amplitude_vpp": 0.4, "output_on": True}),
         _tool("3", "check_errors", {})],
        [NS(type="text", text="Done: 25% square on CH2, 0.4 Vpp, output on.")],
    ]
    with Proteus.connect("sim") as p:
        a = Assistant(p, client=FakeClient(script))
        reply = a.ask("square on ch2")
        assert reply.startswith("Done")
        assert ":TRAC:DEF 2,1024" in a.log
        assert ":VOLT 0.4" in a.log and ":OUTP ON" in a.log


def test_tool_errors_are_returned_not_raised():
    script = [[_tool("1", "query", {"scpi": ":OUTP ON"})], [NS(type="text", text="ok")]]
    with Proteus.connect("sim") as p:
        assert Assistant(p, client=FakeClient(script)).ask("x") == "ok"


def test_dry_run_never_touches_real_instrument():
    script = [[_tool("1", "set_channel", {"channel": 1, "output_on": True})],
              [NS(type="text", text="planned")]]
    with Proteus.connect("sim") as real:
        a = Assistant(real, client=FakeClient(script), dry_run=True)
        a.ask("x")
        assert ":OUTP ON" not in real.t.history and ":OUTP ON" in a.log


# -- Gemini: same tool loop with a scripted fake google-genai client ---------------
class FakeGemini:
    """Mimics client.models.generate_content(...) from google-genai."""

    def __init__(self, turns):
        self.turns = iter(turns)
        self.models = self
        self.seen = []

    def generate_content(self, model, contents, config):
        self.seen.append((model, len(contents)))
        calls, text = next(self.turns)
        return NS(function_calls=[NS(name=n, args=a, id=None) for n, a in calls], text=text,
                  candidates=[NS(content=NS(role="model", parts=[]))])


def test_gemini_drives_api_and_logs_scpi():
    import pytest
    pytest.importorskip("google.genai")
    script = [
        ([("play_standard", {"channel": 1, "shape": "sine", "length": 2048, "cycles": 2})], None),
        ([("set_channel", {"channel": 1, "amplitude_vpp": 0.3, "output_on": True})], None),
        ([], "Done: sine on CH1."),
    ]
    with Proteus.connect("sim") as p:
        fake = FakeGemini(script)
        a = Assistant(p, provider="gemini", client=fake, model="gemini-test")
        assert a.ask("sine on ch1") == "Done: sine on CH1."
        assert ":TRAC:DEF 1,2048" in a.log and ":OUTP ON" in a.log
        assert fake.seen[0][0] == "gemini-test"


def test_auto_provider_picks_from_keys(monkeypatch):
    from proteus_studio.ai import available_provider
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert available_provider() is None
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert available_provider() == "gemini"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "y")
    assert available_provider() == "claude"


# -- RF tools: the AM-at-2-GHz request, through both providers ----------------------
AM_REQUEST = [
    ("play_rf_signal", {"channel": 1, "center_freq_hz": 2e9, "signal": "AM",
                        "params": {"am_depth_pct": 60, "mod_freq_hz": 5e6}}),
    ("measure_rx", {"channel": 1, "center_freq_hz": 2e9, "mode": "analog", "signal": "AM"}),
]


def _check_am(a, p):
    assert ":SOUR:MODE DUC" in a.log and ":SOUR:NCO:CFR1 2000000000" in a.log
    assert ":DIG:DDC:MODE COMP" in a.log


def test_claude_plays_am_through_the_duc_and_measures_it():
    import json
    script = [[_tool(str(i), n, args)] for i, (n, args) in enumerate(AM_REQUEST)]
    script.append([NS(type="text", text="AM at 2 GHz, 60 %, 5 MHz.")])
    with Proteus.connect("sim") as p:
        a = Assistant(p, client=FakeClient(script))
        seen = []
        orig = a._run_tool
        a._run_tool = lambda n, args: seen.append(orig(n, args)) or seen[-1]
        assert a.ask("make an AM signal 2GHz, 60% depth, tone 5MHz").startswith("AM at 2 GHz")
        _check_am(a, p)
        m = json.loads(seen[1])["metrics"]
        assert abs(m["AM depth (%)"] - 60) < 1.5 and abs(m["AM rate (Hz)"] - 5e6) < 5e3


def test_gemini_plays_am_through_the_duc():
    import pytest
    pytest.importorskip("google.genai")
    script = [([c], None) for c in AM_REQUEST] + [([], "done")]
    with Proteus.connect("sim") as p:
        a = Assistant(p, provider="gemini", client=FakeGemini(script), model="gemini-test")
        assert a.ask("make an AM signal 2GHz, 60% depth, tone 5MHz") == "done"
        _check_am(a, p)


def test_ai_tool_makes_a_gaussian_pulse():
    import json
    with Proteus.connect("sim") as p:
        a = Assistant(p, client=FakeClient([]))
        out = json.loads(a._run_tool("play_rf_signal", {
            "center_freq_hz": 1e9, "signal": "Pulse",
            "params": {"pulse_width_s": 10e-6, "pri_s": 100e-6, "pulse_shape": "Gaussian"}}))
        assert out["actual"]["shape"] == "Gaussian"
        m = json.loads(a._run_tool("measure_rx", {"center_freq_hz": 1e9, "mode": "pulse"}))["metrics"]
        assert m["Pulse shape"].startswith("Bell") and abs(m["Pulse width (s)"] - 10e-6) < 0.1e-6
