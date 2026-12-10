"""Digitizer (ADC) capture for Proteus AWT models — the engine behind the Scope tab.

    from proteus_studio import Proteus
    from proteus_studio.digitizer import Digitizer, ScopeSettings

    with Proteus.connect("lan", host="192.168.1.50") as p:
        dig = Digitizer(p)
        dig.configure(ScopeSettings(channel=1, sample_rate=5.4e9, length=19200))
        codes = dig.acquire()            # numpy uint16, raw ADC codes (12-bit: 0..4095)

The capture sequence is one proven on a P9484M:
configure once, then each capture is just INIT ON / TRIG:IMM / INIT OFF and a
binary read into a reused buffer. That keeps each capture as short as the
interface allows.

Note: a few hardware-verified spellings differ from the WDS command table
(':DIG:CHAN:SEL 1' vs ':DIG:CHAN CH1', ':DIG:ACQ:FRAM:DEF' vs ':DIG:ACQ:DEF'), so
this module sends the verified SCPI directly. See docs/WDS_NOTES.md.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

ADC_BITS = 12
ADC_MAX = (1 << ADC_BITS) - 1          # 4095
ADC_MID = (ADC_MAX + 1) // 2           # 2048

RANGES = ("HIGH", "MED", "LOW")


@dataclass
class ScopeSettings:
    channel: int = 1                   # digitizer input 1 or 2
    sample_rate: float = 5.4e9         # ADC sample clock, samples/s
    length: int = 19200                # samples per capture (frame length)
    range: str = "HIGH"                # input range: HIGH / MED / LOW


class Digitizer:
    """Configure once, then call acquire() as often as you like."""

    def __init__(self, inst):
        self.inst = inst
        self.settings: ScopeSettings | None = None
        self.num_bytes = 0

    # -- setup ---------------------------------------------------------------
    def configure(self, s: ScopeSettings) -> None:
        if s.channel not in (1, 2):
            raise ValueError("digitizer channel must be 1 or 2")
        if s.range.upper() not in RANGES:
            raise ValueError(f"range must be one of {RANGES}")
        w = self.inst.write
        with self.inst.lock:
            w(":DIG:INIT OFF")
            w(":DIG:MODE SING")
            w(":DIG:DDC:MODE REAL")                # direct samples: undo the VSA's complex DDC
            w(f":DIG:FREQ {s.sample_rate:g}")
            w(f":DIG:CHAN:SEL {s.channel}")
            w(":DIG:CHAN:STATE ENAB")
            w(f":DIG:CHAN:RANG {s.range.upper()}")
            w(":DIG:TRIG:SOURCE CPU")              # free-run; triggering is done in software
            w(f":DIG:ACQuire:FRAM:DEF 1,{int(s.length)}")
            w(":DIG:ACQuire:FRAM:CAPT 1,1")
            w(":DIG:DATA:SEL ALL")
            w(":DIG:DATA:TYPE FRAM")
            self.num_bytes = int(float(self.inst.query(":DIG:DATA:SIZE?")))
            # use the rate the digitizer actually runs at, in case it didn't accept the request
            try:
                self.actual_rate = float(self.inst.query(":DIG:FREQ?"))
            except (ValueError, TypeError):
                self.actual_rate = s.sample_rate
        if self.num_bytes <= 0:
            raise RuntimeError("digitizer reported a data size of 0 bytes")
        self.settings = s

    # -- capture -------------------------------------------------------------
    def acquire_raw(self) -> bytes:
        """Capture one frame and return the bytes exactly as read."""
        if self.settings is None:
            raise RuntimeError("call configure() first")
        w = self.inst.write
        with self.inst.lock:                       # keep the sequence atomic
            w(":DIG:INIT ON")
            w(":DIG:TRIG:IMM")
            w(":DIG:INIT OFF")
            w(f":DIG:CHAN:SEL {self.settings.channel}")
            return self.inst.t.read_binary(":DIG:DATA:READ?", self.num_bytes)

    def acquire(self) -> np.ndarray:
        """Capture one frame and return it as raw ADC codes (uint16)."""
        return np.frombuffer(self.acquire_raw(), dtype="<u2")

    def stop(self) -> None:
        with self.inst.lock:
            self.inst.write(":DIG:INIT OFF")


# -- processing helpers (pure numpy, used by the Scope tab and in scripts) -------
def find_trigger(x: np.ndarray, level: float, slope: str = "rising",
                 start: int = 0, stop: int | None = None) -> int | None:
    """Index of the first crossing of `level` in x[start:stop], or None.

    A software trigger: capture free-running, then line the display up on the
    first edge so a periodic signal stands still on screen.
    """
    seg = x[start:stop].astype(np.int32)
    if slope == "rising":
        hits = np.flatnonzero((seg[:-1] < level) & (seg[1:] >= level))
    else:
        hits = np.flatnonzero((seg[:-1] > level) & (seg[1:] <= level))
    return None if hits.size == 0 else int(hits[0]) + 1 + start


def spectrum_dbfs(x: np.ndarray, sample_rate: float) -> tuple[np.ndarray, np.ndarray]:
    """Blackman-windowed magnitude spectrum in dBFS (0 dBFS = full-scale sine).

    Returns (freqs_hz, dbfs).
    """
    v = x.astype(np.float64)
    v -= v.mean()
    w = np.blackman(v.size)
    mag = np.abs(np.fft.rfft(v * w)) * 2.0 / w.sum()
    dbfs = 20.0 * np.log10(mag / ADC_MID + 1e-12)
    return np.fft.rfftfreq(v.size, 1.0 / sample_rate), dbfs
