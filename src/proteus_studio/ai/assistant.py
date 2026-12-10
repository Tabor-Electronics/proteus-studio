"""Natural-language assistant: an AI model drives the Proteus API through tool calls.

    from proteus_studio import Proteus
    from proteus_studio.ai import Assistant
    p = Proteus.connect("sim")
    a = Assistant(p)                      # uses whichever key is set (see below)
    print(a.ask("Play a 4-cycle 25% duty square on channel 2 at 0.4 Vpp and turn it on"))

Two providers, same tools and behaviour:
    provider="claude"   needs ANTHROPIC_API_KEY      pip install anthropic
    provider="gemini"   needs GEMINI_API_KEY         pip install google-genai
    provider="auto"     (default) Claude if its key is set, otherwise Gemini.
Models can be changed with PROTEUS_AI_MODEL (Claude) and PROTEUS_GEMINI_MODEL (Gemini).

Every instrument action goes through the same tested API the GUI uses, and every
SCPI line sent is recorded in `a.log`, so engineers can see (and copy into a
script) exactly what the AI did. Set `dry_run=True` to let it plan without
touching the instrument.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from .. import rf
from ..commands import CMD
from ..signals import SIGNALS, build_signal
from ..standard_waves import SHAPES

DEFAULT_MODEL = os.environ.get("PROTEUS_AI_MODEL", "claude-sonnet-4-5")
DEFAULT_GEMINI_MODEL = os.environ.get("PROTEUS_GEMINI_MODEL", "gemini-3.5-flash-lite")
PROVIDERS = ("auto", "claude", "gemini")

SYSTEM = """You operate a Tabor Proteus arbitrary waveform transceiver (AWT) for an application engineer.
TX channels generate; RX channels (the digitizer) capture. RX channel N is normally cabled to TX channel N.

For ANY signal at a carrier or centre frequency (CW tone, AM, FM, PM, two-tone, QPSK/QAM, pulses, chirps)
use play_rf_signal. It tunes the digital up-converter's NCO to center_freq_hz and plays complex baseband IQ
built for the signal, e.g. AM is I = 1 + m*cos(2*pi*fm*t), Q = 0. Defaults: DAC clock 9 GS/s with x8
interpolation, so the IQ rate is 1.125 GS/s and the baseband must fit within about +/-500 MHz.
To check what is being sent, or when asked to measure, call measure_rx with the same centre frequency:
mode "analog" (AM/FM/PM/tone/two-tone), "digital" (QPSK..128QAM: EVM etc.) or "pulse".
Use play_standard / set_channel only for plain baseband waveforms without the up-converter.

Receiver limit: the RX down-converter delivers IQ at ADC clock / 16 (140.6 MS/s at the default 2.25 GS/s),
so it can only measure signals narrower than about 125 MHz: digital up to ~90 MS/s with alpha 0.35.
The transmitter can go much wider (up to ~1 GHz), but such signals can't be checked with measure_rx; say so.
When the user gives a vague size, use: low symbol rate ~5 MS/s, medium ~25 MS/s, high ~80 MS/s (all measurable),
and state the value you chose. A measurement that errors, or shows EVM above ~10 % for a clean loopback, is
not a valid result: say it failed and why (e.g. too wide, wrong frequency, nothing cabled); don't report it
as the signal's quality.
If the tools can't produce exactly what was asked (a shape, a modulation, a parameter), say so plainly
and ask, or explain what you used instead and why. Never silently substitute something else.
Never invent SCPI - look commands up with search_commands first when unsure. Channels are 1-based.
Units: Hz, seconds, volts peak-to-peak, percent. After changing settings, call check_errors.
Finish with a short summary of what you set and, if you measured, the key numbers."""

TOOLS = [
    {"name": "search_commands",
     "description": "Search the 989 Wave Design Studio command keys/SCPI strings by keyword.",
     "input_schema": {"type": "object", "properties": {"text": {"type": "string"}},
                      "required": ["text"]}},
    {"name": "run_command",
     "description": "Run a WDS command key (from search_commands) with optional values.",
     "input_schema": {"type": "object", "properties": {
         "key": {"type": "string"},
         "values": {"type": "array", "items": {"type": "string"},
                    "description": "values as text, e.g. ['0.3'] or ['ON']"}},
         "required": ["key"]}},
    {"name": "set_channel",
     "description": "Configure one channel. Omit fields you don't want to change.",
     "input_schema": {"type": "object", "properties": {
         "channel": {"type": "integer"}, "amplitude_vpp": {"type": "number"},
         "offset_v": {"type": "number"}, "sample_rate": {"type": "number"},
         "output_on": {"type": "boolean"}}, "required": ["channel"]}},
    {"name": "play_standard",
     "description": "Generate, download and play a standard waveform on a channel. "
                    "params: sine/triangle {phase_deg}, square {duty}, ramp {delay,rise,fall}, "
                    "sinc {zero_crossings}, gaussian/exponential {exponent}.",
     "input_schema": {"type": "object", "properties": {
         "channel": {"type": "integer"}, "shape": {"type": "string", "enum": list(SHAPES)},
         "length": {"type": "integer"}, "cycles": {"type": "number"},
         "params": {"type": "object", "properties": {
             "phase_deg": {"type": "number"}, "duty": {"type": "number"},
             "delay": {"type": "number"}, "rise": {"type": "number"}, "fall": {"type": "number"},
             "zero_crossings": {"type": "integer"}, "exponent": {"type": "number"}}}},
         "required": ["channel", "shape"]}},
    {"name": "play_rf_signal",
     "description": "Generate a signal at a centre frequency through the DUC: tunes the NCO and plays IQ. "
                    f"signal is one of {list(SIGNALS)}. Returns the values actually used "
                    "(frequencies are snapped so the waveform loops cleanly).",
     "input_schema": {"type": "object", "properties": {
         "channel": {"type": "integer", "description": "TX channel, default 1"},
         "center_freq_hz": {"type": "number"},
         "signal": {"type": "string", "enum": list(SIGNALS)},
         "params": {"type": "object", "description": "only the ones the signal needs", "properties": {
             "offset_hz": {"type": "number", "description": "tone/carrier offset from centre"},
             "mod_freq_hz": {"type": "number", "description": "AM/FM/PM modulating tone"},
             "am_depth_pct": {"type": "number"},
             "fm_deviation_hz": {"type": "number", "description": "peak"},
             "pm_deviation_deg": {"type": "number", "description": "peak"},
             "spacing_hz": {"type": "number", "description": "two-tone separation"},
             "symbol_rate": {"type": "number"}, "symbols": {"type": "integer"},
             "filter": {"type": "string", "enum": ["RRC", "RC", "Gaussian", "None"]},
             "alpha": {"type": "number", "description": "roll-off, or BT for Gaussian"},
             "pulse_width_s": {"type": "number"}, "pri_s": {"type": "number"},
             "rise_s": {"type": "number", "description": "Rectangular pulses only"},
             "chirp_bw_hz": {"type": "number"},
             "pulse_shape": {"type": "string", "enum": ["Rectangular", "Gaussian"],
                             "description": "default Rectangular; width is at 50 % amplitude"}}},
         "dac_rate_hz": {"type": "number", "description": "default 9e9"},
         "interpolation": {"type": "integer", "enum": [2, 4, 8], "description": "default 8"}},
         "required": ["center_freq_hz", "signal"]}},
    {"name": "measure_rx",
     "description": "Capture on an RX channel through the DDC at a centre frequency and measure. "
                    "mode analog: carrier offset/power, AM depth, FM/PM deviation and rate, two-tone IMD3. "
                    "mode digital: EVM, MER, frequency error, IQ offset/imbalance. "
                    "mode pulse: width, PRI, rise/fall, chirp.",
     "input_schema": {"type": "object", "properties": {
         "channel": {"type": "integer", "description": "RX channel 1 or 2, default 1"},
         "center_freq_hz": {"type": "number"},
         "mode": {"type": "string", "enum": ["analog", "digital", "pulse"]},
         "signal": {"type": "string", "description": "analog: AM/FM/PM/Tone/Two-tone; digital: QPSK..128QAM"},
         "symbol_rate": {"type": "number"},
         "filter": {"type": "string", "enum": ["RRC", "RC", "Gaussian", "None"]},
         "alpha": {"type": "number"},
         "adc_rate_hz": {"type": "number", "description": "default 2.25e9"},
         "record_length": {"type": "integer", "description": "samples, default 19200"}},
         "required": ["center_freq_hz", "mode"]}},
    {"name": "query", "description": "Send a SCPI query (must end with '?') and return the reply.",
     "input_schema": {"type": "object", "properties": {"scpi": {"type": "string"}},
                      "required": ["scpi"]}},
    {"name": "check_errors", "description": "Read the instrument error queue.",
     "input_schema": {"type": "object", "properties": {}}},
]


def available_provider() -> str | None:
    """Which provider 'auto' would pick from the keys set in the environment."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    return None


@dataclass
class Assistant:
    inst: object
    provider: str = "auto"
    model: str | None = None
    dry_run: bool = False
    max_turns: int = 15
    client: object = None
    log: list[str] = field(default_factory=list)

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            raise ValueError(f"provider must be one of {PROVIDERS}")
        if self.provider == "auto":
            # a client handed in (tests) is a Claude-style client unless told otherwise
            self.provider = "claude" if self.client is not None else available_provider()
            if self.provider is None:
                raise RuntimeError("No AI key found: set ANTHROPIC_API_KEY (Claude) "
                                   "or GEMINI_API_KEY (Gemini).")
        if self.model is None:
            self.model = DEFAULT_MODEL if self.provider == "claude" else DEFAULT_GEMINI_MODEL
        if self.client is None:
            if self.provider == "claude":
                import anthropic
                self.client = anthropic.Anthropic()
            else:
                from google import genai
                self.client = genai.Client()      # reads GEMINI_API_KEY / GOOGLE_API_KEY
        if self.dry_run:
            self._wrap_dry_run()

    # -- main loop -------------------------------------------------------------
    def ask(self, request: str) -> str:
        if self.provider == "gemini":
            return self._ask_gemini(request)
        return self._ask_claude(request)

    def _call(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one tool; errors go back to the model as text instead of raising."""
        try:
            return str(self._run_tool(name, dict(args or {}))), False
        except Exception as e:  # noqa: BLE001
            return f"ERROR: {e}", True

    def _ask_claude(self, request: str) -> str:
        msgs = [{"role": "user", "content": request}]
        for _ in range(self.max_turns):
            resp = self.client.messages.create(model=self.model, max_tokens=2048, system=SYSTEM,
                                               tools=TOOLS, messages=msgs)
            msgs.append({"role": "assistant", "content": resp.content})
            calls = [b for b in resp.content if b.type == "tool_use"]
            if not calls:
                return "".join(b.text for b in resp.content if b.type == "text")
            results = []
            for c in calls:
                out, err = self._call(c.name, c.input)
                results.append({"type": "tool_result", "tool_use_id": c.id,
                                "content": out, "is_error": err})
            msgs.append({"role": "user", "content": results})
        return "Stopped: too many steps."

    def _ask_gemini(self, request: str) -> str:
        from google.genai import types

        decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                           parameters_json_schema=t["input_schema"]) for t in TOOLS]
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM,
            tools=[types.Tool(function_declarations=decls)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        contents = [types.Content(role="user", parts=[types.Part(text=request)])]
        for _ in range(self.max_turns):
            resp = self.client.models.generate_content(model=self.model, contents=contents,
                                                       config=config)
            contents.append(resp.candidates[0].content)     # keeps the model's own turn intact
            calls = resp.function_calls or []
            if not calls:
                return resp.text or ""
            parts = []
            for c in calls:
                out, err = self._call(c.name, c.args)
                parts.append(types.Part.from_function_response(
                    name=c.name, id=getattr(c, "id", None),
                    response={"error": out} if err else {"result": out}))
            contents.append(types.Content(role="user", parts=parts))
        return "Stopped: too many steps."

    # -- tools -------------------------------------------------------------------
    def _run_tool(self, name: str, a: dict):
        p = self.inst
        start = len(getattr(p.t, "history", []))
        if name == "search_commands":
            hits = CMD.search(a["text"])
            return json.dumps(dict(list(hits.items())[:40]))
        if name == "run_command":
            out = p.run(a["key"], *a.get("values", []))
        elif name == "set_channel":
            ch = p.channel(a["channel"])
            if "sample_rate" in a:
                ch.sample_rate = a["sample_rate"]
            if "amplitude_vpp" in a:
                ch.amplitude = a["amplitude_vpp"]
            if "offset_v" in a:
                ch.offset = a["offset_v"]
            if "output_on" in a:
                ch.output = a["output_on"]
            out = "ok"
        elif name == "play_standard":
            p.channel(a["channel"]).play_standard(a["shape"], a.get("length", 4096),
                                                  cycles=a.get("cycles", 1), **a.get("params", {}))
            out = "ok"
        elif name == "play_rf_signal":
            out = self._play_rf(p, a)
        elif name == "measure_rx":
            out = self._measure_rx(p, a)
        elif name == "query":
            if not a["scpi"].strip().endswith("?"):
                raise ValueError("query must end with '?'; use run_command for settings")
            out = p.query(a["scpi"])
        elif name == "check_errors":
            out = p.query(CMD["SYSTEM_ERROR"])
        else:
            raise ValueError(f"unknown tool {name}")
        self.log.extend(getattr(p.t, "history", [])[start:])
        return out

    # -- RF tools (DUC on TX, DDC on RX) ---------------------------------------------
    def _play_rf(self, p, a: dict) -> str:
        interp = int(a.get("interpolation", 8))
        dac = float(a.get("dac_rate_hz", 9e9))
        ch, cf = int(a.get("channel", 1)), float(a["center_freq_hz"])
        params = {_PARAM_MAP[k]: v for k, v in (a.get("params") or {}).items() if k in _PARAM_MAP}
        w = build_signal(a["signal"], dac / interp, **params)
        info = rf.VSG(p).play(w, channel=ch, cf=cf, interpolation=interp)
        sig = a["signal"]
        rf.LAST_TX.update(channel=ch, cf=cf, modulation=w.modulation, symbol_rate=w.symbol_rate,
                          filter=w.filter, alpha=w.alpha, pri=w.extra.get("pri_s"),
                          signal=sig if sig.upper() not in {m.upper() for m in _DIGITAL} else "Digital modulation")
        return json.dumps(_plain({"playing": sig, "tx_channel": ch, "center_freq_hz": cf,
                                  "dac_rate_hz": info["dac_rate"], "iq_rate_hz": w.iq_rate,
                                  "iq_pairs": w.iq.size, "actual": w.extra}))

    def _measure_rx(self, p, a: dict) -> str:
        from ..analog import analyze_analog
        from ..pulse import analyze_pulse
        from ..vsa import analyze

        rx = rf.IQReceiver(p)
        ch = min(int(a.get("channel", 1)), 2)
        adc = float(a.get("adc_rate_hz", 2.25e9))
        length = int(a.get("record_length", 19200))
        if a["mode"].lower() == "pulse" and rf.LAST_TX.get("pri"):
            length = max(length, rf.record_length_for(rf.LAST_TX["pri"], adc))   # >= 2.5 PRIs
        rx.configure(ch, float(a["center_freq_hz"]), adc, length)
        iq = rx.acquire_iq()
        mode = a["mode"].lower()
        if mode == "digital":
            r = analyze(iq, rx.iq_rate, a.get("signal", "QPSK"), float(a.get("symbol_rate", 20e6)),
                        a.get("filter", "RRC"), float(a.get("alpha", 0.35)), rx.cf)
        elif mode == "pulse":
            r = analyze_pulse(iq, rx.iq_rate)
        else:
            r = analyze_analog(iq, rx.iq_rate, a.get("signal", "AM"))
        return json.dumps(_plain({"rx_channel": ch, "iq_rate_hz": rx.iq_rate,
                                  "decimation_assumed": not rx.decimation_known, "metrics": r.metrics}))

    def _wrap_dry_run(self):
        """Swap in a simulator so the model can plan without touching hardware."""
        from ..instrument import Proteus
        self.inst = Proteus.connect("sim")


# AI tool parameter names -> signals.build_signal keyword names
_PARAM_MAP = {"offset_hz": "offset", "mod_freq_hz": "mod_freq", "am_depth_pct": "am_depth",
              "fm_deviation_hz": "fm_deviation", "pm_deviation_deg": "pm_deviation_deg",
              "spacing_hz": "spacing", "symbol_rate": "symbol_rate", "symbols": "symbols",
              "filter": "filter", "alpha": "alpha", "pulse_width_s": "pulse_width", "pri_s": "pri",
              "rise_s": "rise", "chirp_bw_hz": "chirp_bw",
              "pulse_shape": "pulse_shape"}

_DIGITAL = ("QPSK", "8QAM", "16QAM", "32QAM", "64QAM", "128QAM")


def _plain(x):
    """numpy values -> plain JSON-friendly Python, floats rounded to 6 significant digits."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if hasattr(x, "item"):
        x = x.item()
    if isinstance(x, float):
        return float(f"{x:.6g}")
    return x
