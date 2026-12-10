"""Shared 'Update rate' choice for the live displays (scope, VSA)."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QComboBox

RATES = ("Max", "20 /s", "10 /s", "5 /s", "2 /s", "1 /s")
DEFAULT_RATE = "5 /s"


def period(text: str) -> float:
    """Seconds between captures; 0 means as fast as the connection allows."""
    return 0.0 if text == "Max" else 1.0 / float(text.split()[0])


def combo(value: str = DEFAULT_RATE) -> QComboBox:
    c = QComboBox()
    c.addItems(RATES)
    c.setCurrentText(value)
    c.setToolTip("How often the display refreshes. 'Max' = as fast as the connection allows.")
    return c


def pace(t_start: float, seconds: float, stop) -> None:
    """Sleep out the rest of the period after a capture that began at t_start.

    Sleeps in short steps so Stop stays responsive; always yields briefly to the GUI."""
    end = t_start + seconds
    while not stop.is_set():
        left = end - time.perf_counter()
        if left <= 0:
            break
        time.sleep(min(left, 0.05))
    time.sleep(0.001)
