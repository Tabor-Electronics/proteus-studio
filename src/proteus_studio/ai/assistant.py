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

from ..commands import CMD
from ..standard_waves import SHAPES

DEFAULT_MODEL = os.environ.get("PROTEUS_AI_MODEL", "claude-sonnet-4-5")
DEFAULT_GEMINI_MODEL = os.environ.get("PROTEUS_GEMINI_MODEL", "gemini-2.5-flash")
PROVIDERS = ("auto", "claude", "gemini")

SYSTEM = """You operate a Tabor Proteus arbitrary waveform generator for an application engineer.
Use the tools; never invent SCPI - look commands up with search_commands first when unsure.
Prefer play_standard and set_channel over raw SCPI. Channels are 1-based.
Amplitude is volts peak-to-peak (typical max 1.2), sample rate in samples/s.
After changing settings, call check_errors. Finish with a short summary of what you set."""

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

    def _wrap_dry_run(self):
        """Swap in a simulator so the model can plan without touching hardware."""
        from ..instrument import Proteus
        self.inst = Proteus.connect("sim")
