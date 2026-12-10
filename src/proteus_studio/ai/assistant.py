"""Natural-language assistant: an AI model drives the Proteus API through tool calls.

    from proteus_driver import Proteus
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
import time
from dataclasses import dataclass, field

from proteus_driver import afg, rf
from proteus_driver.commands import CMD
from proteus_driver.impairments import IQ_KEYS, Impairments, impair_waveform
from proteus_driver.signals import SIGNALS, build_signal
from proteus_driver.standard_waves import SHAPES

from proteus_studio import tx_state

DEFAULT_MODEL = os.environ.get("PROTEUS_AI_MODEL", "claude-sonnet-4-5")
DEFAULT_GEMINI_MODEL = os.environ.get("PROTEUS_GEMINI_MODEL", "gemini-3.5-flash-lite")
PROVIDERS = ("auto", "claude", "gemini")

SYSTEM = """You operate a Tabor Proteus arbitrary waveform transceiver (AWT) for an application engineer.
TX channels generate; RX channels (the digitizer) capture. RX channel N is normally cabled to TX channel N.

Two ways to generate. Pick by what is asked, and never mix them up:
1. AFG (play_standard): plain waveforms - sine, square, triangle, ramp, sinc, gaussian, exponential,
   noise - given by frequency (or length and cycles). The whole waveform is built and played directly:
   no IQ, no NCO, no up-converter. Pass frequency_hz and the tool picks the segment length and whole
   cycles closest to it (it returns the actual frequency and the error; report them). Sample rate up to
   9 GS/s; the tool reads the DAC's sample size (16 or 8 bit) from the instrument and reports it. If you
   don't get a sample rate, the tool uses 2.5 GS/s up to 1 GHz and 9 GS/s above. This is the
   default for "a 100 MHz sine", "a 10 MHz square", and anything asked from the TX: AFG tab.
   To change the frequency (or shape, duty, phase...) of an AFG waveform, call play_standard again with
   the new frequency_hz: the waveform is rebuilt and the length and cycles recalculated. shape and
   params may be left out to keep the ones last played on that channel; frequency_hz (and
   sample_rate_hz) may be left out to keep the current frequency, e.g. "make it a square".
   To change the sample rate of an AFG waveform, call play_standard with sample_rate_hz (max 9e9)
   and no frequency_hz: it is rebuilt at the new rate and keeps its frequency. Never use the NCO, DUC or
   interpolation for a channel in direct (AFG) mode; those commands are refused for it.
   The tool's actual frequency and error describe the waveform that was built, not a measurement of the
   output: report them as "built for", and never say the output is clean or correct unless you measured it.
2. RF / IQ (play_rf_signal): modulated or carrier-based signals - AM, FM, PM, two-tone, QPSK..128QAM,
   pulses, chirps - and a CW tone only when the user asks for the NCO, up-converter, IQ or an RF carrier.
   It tunes the DUC's NCO to center_freq_hz and plays complex baseband IQ, e.g. AM is
   I = 1 + m*cos(2*pi*fm*t), Q = 0. IQ samples run at <= 2.5 GS/s; higher DAC clocks come only from
   interpolation. Default DAC clock 9 GS/s with x8 interpolation (IQ rate 1.125 GS/s, baseband within
   about +/-500 MHz). x2 at 9 GS/s would be 4.5 GS/s IQ and is refused.
Impairments ("add noise", "30 dB SNR", "2 degrees quadrature error", "carrier leakage", "a spur"):
pass impairments to play_standard (AFG: snr_db, spur_freq_hz + spur_dbc) or play_rf_signal (IQ: snr_db,
gain_imbalance_db, quadrature_error_deg, iq_offset_dbc, freq_offset_hz, phase_noise_deg_rms), replaying
the signal that is on now with only the impairments changed. Omitting impairments keeps the current ones;
{} removes them. Report what the tool says was applied (frequency offsets and spurs are snapped; the
signal may be lowered a little so noise peaks don't clip).
To check what is being sent, or when asked to measure, call measure_rx with the same centre frequency:
mode "analog" (AM/FM/PM/tone/two-tone), "digital" (QPSK..128QAM: EVM etc.) or "pulse".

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
     "description": "AFG: build a standard waveform and play it directly (no IQ / NCO / up-converter). "
                    "Give frequency_hz (length and whole cycles are chosen for you) or length + cycles. "
                    "params: sine/triangle {phase_deg}, square {duty}, ramp {delay,rise,fall}, "
                    "sinc {zero_crossings}, gaussian/exponential {exponent}.",
     "input_schema": {"type": "object", "properties": {
         "channel": {"type": "integer"}, "shape": {"type": "string", "enum": list(SHAPES)},
         "frequency_hz": {"type": "number", "description": "waveform repetition frequency"},
         "sample_rate_hz": {"type": "number", "description": "DAC clock, max 9e9"},
         "length": {"type": "integer"}, "cycles": {"type": "number"},
         "params": {"type": "object", "properties": {
             "phase_deg": {"type": "number"}, "duty": {"type": "number"},
             "delay": {"type": "number"}, "rise": {"type": "number"}, "fall": {"type": "number"},
             "zero_crossings": {"type": "integer"}, "exponent": {"type": "number"}}},
         "impairments": {"type": "object", "description": "omit to keep the channel's current ones, "
                         "{} to remove all", "properties": {
             "snr_db": {"type": "number", "description": "added noise, SNR over the whole DAC band"},
             "spur_freq_hz": {"type": "number"}, "spur_dbc": {"type": "number"}}}},
         "required": ["channel"]}},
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
         "interpolation": {"type": "integer", "enum": [2, 4, 8], "description": "default 8"},
         "impairments": {"type": "object", "description": "omit to keep the channel's current ones, "
                         "{} to remove all", "properties": {
             "snr_db": {"type": "number", "description": "added noise; for QPSK..128QAM the SNR in the "
                        "signal's band, which RX: VSA reads as MER"},
             "gain_imbalance_db": {"type": "number"}, "quadrature_error_deg": {"type": "number"},
             "iq_offset_dbc": {"type": "number", "description": "carrier leakage"},
             "freq_offset_hz": {"type": "number", "description": "snapped to whole cycles per loop"},
             "phase_noise_deg_rms": {"type": "number"}}}},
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
    #: seconds spent waiting for the AI service vs. running tools on the instrument (last ask)
    timing: dict = field(default_factory=lambda: {"ai_s": 0.0, "instrument_s": 0.0, "ai_calls": 0})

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
        self.timing.update(ai_s=0.0, instrument_s=0.0, ai_calls=0)
        if self.provider == "gemini":
            return self._ask_gemini(request)
        return self._ask_claude(request)

    def _model(self, fn, **kw):
        """Call the AI service and add the wait to timing['ai_s']."""
        t0 = time.perf_counter()
        try:
            return fn(**kw)
        finally:
            self.timing["ai_s"] += time.perf_counter() - t0
            self.timing["ai_calls"] += 1

    def _call(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one tool; errors go back to the model as text instead of raising."""
        t0 = time.perf_counter()
        try:
            return str(self._run_tool(name, dict(args or {}))), False
        except Exception as e:  # noqa: BLE001
            return f"ERROR: {e}", True
        finally:
            self.timing["instrument_s"] += time.perf_counter() - t0

    def _ask_claude(self, request: str) -> str:
        msgs = [{"role": "user", "content": request}]
        for _ in range(self.max_turns):
            resp = self._model(self.client.messages.create, model=self.model, max_tokens=2048,
                               system=SYSTEM, tools=TOOLS, messages=msgs)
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
            resp = self._model(self.client.models.generate_content, model=self.model,
                               contents=contents, config=config)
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
        start = len(p.t.sent)
        if name == "search_commands":
            hits = CMD.search(a["text"])
            return json.dumps(dict(list(hits.items())[:40]))
        if name == "run_command":
            scpi = CMD[a["key"]] if a["key"] in CMD else a["key"]
            self._refuse_iq_on_direct(p, scpi)
            rebuilt = self._clock_change_on_direct(p, scpi, a.get("values") or [])
            out = rebuilt if rebuilt is not None else p.run(a["key"], *a.get("values", []))
        elif name == "set_channel":
            ch = p.channel(a["channel"])
            last = tx_state.LAST_QUICKSTART
            if "sample_rate" in a and rf.CHANNEL_MODE.get(a["channel"]) == "DIR" \
                    and last.get("channel") == a["channel"]:
                # direct mode: a new clock means a rebuilt waveform, or the frequency would move
                self._play_afg(p, {"channel": a["channel"], "sample_rate_hz": a["sample_rate"],
                                   "frequency_hz": last.get("requested_freq") or last.get("freq") or None,
                                   "length": last["length"], "cycles": last["cycles"]})
            elif "sample_rate" in a:
                ch.sample_rate = a["sample_rate"]
            if "amplitude_vpp" in a:
                ch.amplitude = a["amplitude_vpp"]
            if "offset_v" in a:
                ch.offset = a["offset_v"]
            if "output_on" in a:
                ch.output = a["output_on"]
            out = "ok"
        elif name == "play_standard":
            out = self._play_afg(p, a)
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
        self.log.extend(p.t.sent[start:])
        return out

    # -- AFG (direct mode) -------------------------------------------------------------
    @staticmethod
    def _refuse_iq_on_direct(p, scpi: str) -> None:
        """A channel in direct (AFG) mode changes frequency by rebuilding, never via the NCO/DUC."""
        u = str(scpi).upper()
        if not any(k in u for k in ("NCO", ":SOUR:MODE DUC", ":MODE DUC", ":SOUR:INT", ":IQM")):
            return
        try:
            ch = int(float(p.query(":INST:CHAN?")))
        except (ValueError, TypeError):
            ch = 1
        if rf.CHANNEL_MODE.get(ch) == "DIR":
            raise ValueError(f"TX channel {ch} is in direct (AFG) mode, so NCO/DUC/interpolation commands are "
                             "not used. To change its frequency, call play_standard again with the new "
                             "frequency_hz (shape and params can be left out to keep the current ones).")

    def _clock_change_on_direct(self, p, scpi: str, values: list) -> str | None:
        """A new DAC clock on a channel playing an AFG waveform: rebuild it at the new rate so the
        frequency stays put (a bare :FREQ:RAST would move it). Returns the result, or None."""
        u = str(scpi).upper().replace(" ", "")
        if ":FREQ:RAST" not in u or u.endswith("?") or (values and str(values[0]).strip().endswith("?")):
            return None
        try:
            ch = int(float(p.query(":INST:CHAN?")))
        except (ValueError, TypeError):
            ch = 1
        last = tx_state.LAST_QUICKSTART
        if rf.CHANNEL_MODE.get(ch) != "DIR" or last.get("channel") != ch:
            return None
        arg = str(values[0]).strip().upper() if values else u.split(":FREQ:RAST", 1)[1].strip()
        if arg.startswith("MAX"):
            fs = afg.MAX_RATE
        elif arg.startswith("MIN"):
            fs = afg.MIN_RATE
        else:
            fs = float(arg)
        return self._play_afg(p, {"channel": ch, "sample_rate_hz": fs})

    def _play_afg(self, p, a: dict) -> str:
        freq = a.get("frequency_hz")
        last = tx_state.LAST_QUICKSTART if tx_state.LAST_QUICKSTART.get("channel") == int(a.get("channel", 1)) else {}
        if not a.get("shape"):                    # "move it to 1.5 GHz": keep what is playing
            if not last:
                raise ValueError("no AFG waveform on this channel yet: give shape")
            a = {**a, "shape": last["shape"], "params": a.get("params") or last.get("params") or {}}
        if last and not freq and not a.get("length"):
            # "make it a square": keep the frequency and sample rate that are playing now
            freq = last.get("requested_freq") or last.get("freq") or None
            if not a.get("sample_rate_hz"):
                a = {**a, "sample_rate_hz": last["fs"]}
            if not freq:
                a = {**a, "length": last["length"], "cycles": last["cycles"]}
        if not a.get("sample_rate_hz") and last and freq and freq <= last["fs"] / 2.5:
            a = {**a, "sample_rate_hz": last["fs"]}   # keep the rate the user/AI chose before
        fs = float(a.get("sample_rate_hz") or (2.5e9 if not freq or freq <= 1e9 else afg.MAX_RATE))
        ch, shape = int(a.get("channel", 1)), a["shape"]
        result: dict = {}
        if freq and shape != "noise":
            plan = afg.plan_for(float(freq), fs)
            length, cycles = plan.length, plan.cycles
            result.update(requested_hz=float(freq), error_hz=plan.error, error_ppm=plan.ppm)
        else:
            length, cycles = int(a.get("length", 4096)), float(a.get("cycles", 1))
        impair = a["impairments"] if "impairments" in a else (last.get("impairments") or {})
        info = afg.play(p, ch, shape, fs, length, cycles, a.get("params") or {}, impairments=impair)
        tx_state.LAST_QUICKSTART.clear()
        tx_state.LAST_QUICKSTART.update(info, t=time.monotonic(), source="ai",
                                  requested_freq=float(freq) if freq and shape != "noise" else None)
        tx_state.notify_tx("afg")
        result.update(playing=shape, tx_channel=ch, mode="AFG direct (no IQ)", sample_rate_hz=fs,
                      dac_bits=info["dac_bits"], length=info["length"], cycles=cycles,
                      actual_frequency_hz=info["freq"])
        if info["impairments"]:
            result.update(impairments=info["impairments"], impairments_applied=info["impairments_applied"])
        return json.dumps(_plain(result))

    # -- RF tools (DUC on TX, DDC on RX) ---------------------------------------------
    def _play_rf(self, p, a: dict) -> str:
        interp = int(a.get("interpolation", 8))
        dac = float(a.get("dac_rate_hz", 9e9))
        ch, cf = int(a.get("channel", 1)), float(a["center_freq_hz"])
        params = {_PARAM_MAP[k]: v for k, v in (a.get("params") or {}).items() if k in _PARAM_MAP}
        last = tx_state.LAST_TX if tx_state.LAST_TX.get("channel") == ch else {}
        impair = a["impairments"] if "impairments" in a else last.get("impairments") or {}
        w = build_signal(a["signal"], dac / interp, **params)
        w = impair_waveform(w, Impairments.from_dict(impair, allowed=IQ_KEYS))
        info = rf.VSG(p).play(w, channel=ch, cf=cf, interpolation=interp)
        sig = a["signal"]
        tx_state.LAST_TX["t"] = time.monotonic()
        tx_state.LAST_TX.update(channel=ch, cf=cf, modulation=w.modulation, symbol_rate=w.symbol_rate,
                          filter=w.filter, alpha=w.alpha, pri=w.extra.get("pri_s"),
                          signal=sig if sig.upper() not in {m.upper() for m in _DIGITAL} else "Digital modulation",
                          dac_rate=dac, interpolation=interp, params=params,
                          impairments=Impairments.from_dict(impair).as_dict(), symbols=w.symbols, source="ai")
        tx_state.notify_tx("vsg")
        return json.dumps(_plain({"playing": sig, "tx_channel": ch, "center_freq_hz": cf,
                                  "dac_rate_hz": info["dac_rate"], "iq_rate_hz": w.iq_rate,
                                  "iq_pairs": w.iq.size, "actual": w.extra}))

    def _measure_rx(self, p, a: dict) -> str:
        from proteus_driver.analog import analyze_analog
        from proteus_driver.pulse import analyze_pulse
        from proteus_driver.vsa import analyze

        rx = rf.IQReceiver(p)
        ch = min(int(a.get("channel", 1)), 2)
        adc = float(a.get("adc_rate_hz", 2.25e9))
        length = int(a.get("record_length", 19200))
        if a["mode"].lower() == "pulse" and tx_state.LAST_TX.get("pri"):
            length = max(length, rf.record_length_for(tx_state.LAST_TX["pri"], adc))   # >= 2.5 PRIs
        rx.configure(ch, float(a["center_freq_hz"]), adc, length)
        iq = rx.acquire_iq()
        mode = a["mode"].lower()
        if mode == "digital":
            mod, rs = a.get("signal", "QPSK"), float(a.get("symbol_rate", 20e6))
            r = analyze(iq, rx.iq_rate, mod, rs, a.get("filter", "RRC"), float(a.get("alpha", 0.35)), rx.cf,
                        ref_symbols=tx_state.tx_symbols(mod, rs))
        elif mode == "pulse":
            r = analyze_pulse(iq, rx.iq_rate)
        else:
            r = analyze_analog(iq, rx.iq_rate, a.get("signal", "AM"))
        return json.dumps(_plain({"rx_channel": ch, "iq_rate_hz": rx.iq_rate,
                                  "decimation_assumed": not rx.decimation_known, "metrics": r.metrics}))

    def _wrap_dry_run(self):
        """Swap in a simulator so the model can plan without touching hardware."""
        from proteus_driver.instrument import Proteus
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
