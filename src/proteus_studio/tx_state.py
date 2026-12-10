"""What Proteus Studio's TX tabs (or the AI) last played, shared by the GUI and the AI tools.

This is application state, not driver state, so it lives here rather than in proteus_driver.
"""
from __future__ import annotations

#: what the TX: VSG last played, so the RX: VSA can match it with one click
LAST_TX: dict = {}
#: what TX: AFG last played (channel, fs, freq, length, cycles, shape, t)
LAST_QUICKSTART: dict = {}
#: callables(kind) told when the AI plays something: kind "vsg" (LAST_TX) or "afg" (LAST_QUICKSTART).
#: The GUI tabs use this to show what the AI set up.
TX_LISTENERS: list = []


def notify_tx(kind: str) -> None:
    for f in list(TX_LISTENERS):
        try:
            f(kind)
        except RuntimeError:            # a closed tab's Qt object
            TX_LISTENERS.remove(f)


def tx_symbols(modulation: str, symbol_rate: float):
    """The symbol pattern our VSG last played, if it matches what is being analysed (else None).

    Lets the VSA settle which way round I and Q are (a square constellation can't on its own)."""
    sym = LAST_TX.get("symbols")
    if sym is None or str(LAST_TX.get("modulation", "")).upper() != modulation.upper():
        return None
    rs = LAST_TX.get("symbol_rate") or 0
    return sym if rs and abs(rs - symbol_rate) <= 1e-6 * symbol_rate else None
