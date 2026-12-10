"""Pick a segment length and cycle count that best hit a requested frequency.

A looping segment of L samples holding c whole cycles plays at exactly
    f = c * fs / L
so for a requested f we search every allowed L (a multiple of the segment
granularity) for the integer c that gets closest, and keep the best. Whole cycles
mean the loop joins seamlessly, so there is no spur from a broken last cycle.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

GRANULARITY = 64            # segment length step (samples)
MIN_LENGTH = 1024           # shortest segment the plan will choose
MAX_LENGTH = 1 << 20        # longest searched by default (1 M samples)


@dataclass
class Plan:
    length: int
    cycles: int
    frequency: float        # what will actually play
    error: float            # frequency - requested (Hz)

    @property
    def ppm(self) -> float:
        req = self.frequency - self.error
        return self.error / req * 1e6 if req else 0.0


def best_length_cycles(freq: float, fs: float, *, granularity: int = GRANULARITY,
                       min_length: int = MIN_LENGTH, max_length: int = MAX_LENGTH) -> Plan:
    """Length (multiple of `granularity`) and whole cycles giving the frequency closest to `freq`.

    Ties go to the shortest segment. Frequencies so low that one cycle exceeds
    `max_length` get one cycle in the shortest segment that fits it."""
    if freq <= 0 or fs <= 0:
        raise ValueError("frequency and sample rate must be positive")
    if freq > fs / 2:
        raise ValueError(f"{freq:g} Hz is above Nyquist ({fs / 2:g} Hz) for this sample rate")
    one_cycle = fs / freq
    hi = max(max_length, int(np.ceil(one_cycle / granularity)) * granularity)
    lo = max(granularity, -(-min_length // granularity) * granularity)
    L = np.arange(lo, hi + 1, granularity, dtype=np.int64)
    c = np.maximum(1, np.rint(freq * L / fs)).astype(np.int64)
    f = c * fs / L
    err = np.round(np.abs(f - freq), 6)              # ignore float noise so ties really tie
    i = int(np.argmin(err))                       # argmin returns the first, i.e. shortest, on ties
    return Plan(int(L[i]), int(c[i]), float(f[i]), float(f[i] - freq))
