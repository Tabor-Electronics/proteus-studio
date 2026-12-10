"""Engineering-notation formatting for readouts (1.25 GHz, 820 ns, -3.2 kHz)."""
from __future__ import annotations

import math

_PREFIX = {-15: "f", -12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}


def eng(value: float, unit: str = "", digits: int = 4) -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "—"
    if value == 0:
        return f"0 {unit}".strip()
    exp = int(math.floor(math.log10(abs(value)) / 3) * 3)
    exp = max(min(exp, 12), -15)
    scaled = value / 10 ** exp
    return f"{scaled:.{digits}g} {_PREFIX[exp]}{unit}".strip()
