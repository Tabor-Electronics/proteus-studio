"""SCPI command registry used by Wave Design Studio.

WDS never hard-codes SCPI in its GUI code; it looks up symbolic keys
(e.g. 'TRIGGER_SOURCE_ENABLE_TRG1' -> ':TRIG:SOUR:ENAB TRG1'). We keep the
same keys so behaviour can be compared 1:1 with the old GUI.

    from proteus_studio.commands import CMD
    CMD.build("STANDARD_FREQUENCY", 1e6)   # ':FREQ 1000000.0'
    CMD["OUTP_ON"]                         # ':OUTP ON'
"""
from __future__ import annotations

import json
from importlib import resources


class CommandRegistry:
    def __init__(self, table: dict[str, str]):
        self._t = dict(table)

    @classmethod
    def load_default(cls) -> CommandRegistry:
        txt = resources.files(__package__).joinpath("wds_commands.json").read_text("utf-8")
        return cls(json.loads(txt))

    def __getitem__(self, key: str) -> str:
        return self._t[key].rstrip()

    def __contains__(self, key: str) -> bool:
        return key in self._t

    def __len__(self) -> int:
        return len(self._t)

    def keys(self):
        return self._t.keys()

    def is_query(self, key: str) -> bool:
        return self._t[key].rstrip().endswith("?")

    def needs_value(self, key: str) -> bool:
        raw = self._t[key]
        return raw.endswith((" ", "#"))

    def build(self, key: str, *values) -> str:
        """Return the full SCPI line for `key`, appending values if it takes any."""
        raw = self._t[key]
        if not values:
            if self.needs_value(key):
                raise ValueError(f"{key} ({raw.strip()!r}) needs a value")
            return raw.rstrip()
        if not self.needs_value(key):
            raise ValueError(f"{key} ({raw.strip()!r}) takes no value")
        return raw + ",".join(_fmt(v) for v in values)

    def search(self, text: str) -> dict[str, str]:
        t = text.upper()
        return {k: v.rstrip() for k, v in self._t.items() if t in k or t in v.upper()}


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "ON" if v else "OFF"
    if isinstance(v, float):
        return repr(v)
    return str(v)


CMD = CommandRegistry.load_default()
