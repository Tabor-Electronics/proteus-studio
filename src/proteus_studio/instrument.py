"""High-level Proteus API — the layer application engineers script against.

    from proteus_studio import Proteus
    with Proteus.connect("dll") as p:          # or "lan", host="192.168.0.10"; or "sim"
        print(p.idn)
        ch = p.channel(1)
        ch.sample_rate = 2.5e9
        ch.download_segment(1, my_numpy_wave)
        ch.play_segment(1)
        ch.amplitude = 0.5
        ch.output = True

Each property maps onto one WDS command key (see commands/wds_commands.json),
so behaviour matches the old GUI. Add features by adding properties/methods here
and a panel in gui/panels — nothing else needs to change.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

import numpy as np

from .commands import CMD
from .generated import Commands
from .transport import ScpiError, Transport, make_transport


class _LockedTransport:
    """Wraps a transport so calls from different threads (e.g. the Scope tab's
    capture thread and the other tabs) never interleave on the wire."""

    MAX_SENT = 20_000

    def __init__(self, t: Transport, lock: threading.RLock):
        self._t, self._lock = t, lock
        #: every command sent, on any connection (LAN, DLL or simulator)
        self.sent: list[str] = []

    def _record(self, line: str):
        self.sent.append(line)
        if len(self.sent) > self.MAX_SENT:
            del self.sent[: len(self.sent) - self.MAX_SENT]

    def send_scpi(self, cmd):
        with self._lock:
            self._record(cmd)
            return self._t.send_scpi(cmd)

    def write_binary(self, header, data):
        with self._lock:
            self._record(f"{header.rstrip('#')}<{len(data)} bytes of binary data>")
            return self._t.write_binary(header, data)

    def read_binary(self, cmd, num_bytes):
        with self._lock:
            self._record(cmd)
            return self._t.read_binary(cmd, num_bytes)

    def __getattr__(self, name):  # open, close, history, segments, ...
        return getattr(self._t, name)


class Proteus:
    def __init__(self, transport: Transport):
        #: hold this to send several commands with nothing else in between
        self.lock = threading.RLock()
        self.t = _LockedTransport(transport, self.lock)
        #: every WDS command as a method, e.g. p.cmd.trigger.set_level(0.3)
        self.cmd = Commands(self)

    # -- connection -----------------------------------------------------------
    @classmethod
    def connect(cls, kind: str = "sim", **kw) -> Proteus:
        p = cls(make_transport(kind, **kw))
        p.t.open()
        return p

    def close(self):
        self.t.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- raw access -----------------------------------------------------------
    def write(self, scpi: str) -> None:
        self.t.send_scpi(scpi)

    def query(self, scpi: str) -> str:
        return self.t.send_scpi(scpi).response

    def run(self, key: str, *values) -> str:
        """Execute a WDS command key, e.g. p.run('TRIGGER_LEVEL', 0.3)."""
        return self.t.send_scpi(CMD.build(key, *values)).response

    def check_errors(self) -> None:
        err = self.query(CMD["SYSTEM_ERROR"])
        if not err.startswith("0"):
            raise ScpiError(err)

    # -- system ---------------------------------------------------------------
    @property
    def idn(self) -> str:
        return self.query(CMD["IDN"])

    @property
    def options(self) -> str:
        return self.query(CMD["OPT"])

    @property
    def temperature(self) -> float:
        return float(self.query(CMD["SYSTEM_TEMPERATURE_QUERY"]))

    def reset(self) -> None:
        self.run("RESET")
        self.run("CLEAR_ERRORS")

    def channel(self, n: int) -> Channel:
        return Channel(self, n)


class Channel:
    """One AWG channel. Every access first selects the channel (:INST:CHAN n)."""

    def __init__(self, inst: Proteus, n: int):
        self.inst, self.n = inst, n

    @contextmanager
    def _sel(self):
        # :INST:CHAN is the selector proven on hardware; the shared table's :INST:SEL gave
        # error 208 (syntax error) on a P9484M. Hold the lock so nothing reselects in between.
        with self.inst.lock:
            self.inst.write(f":INST:CHAN {self.n}")
            yield

    def _set(self, key, *v):
        with self._sel():
            self.inst.run(key, *v)

    def _get(self, key) -> str:
        with self._sel():
            return self.inst.run(key)

    # --- output -------------------------------------------------------------
    @property
    def output(self) -> bool:
        return self._get("OUTP_QUERY").upper() in ("1", "ON")

    @output.setter
    def output(self, on: bool):
        self._set("OUTP_ON" if on else "OUTP_OFF")

    @property
    def amplitude(self) -> float:
        return float(self._get("STANDARD_AMPLITUDE_QUERY"))

    @amplitude.setter
    def amplitude(self, vpp: float):
        self._set("STANDARD_AMPLITUDE", vpp)

    @property
    def offset(self) -> float:
        return float(self._get("OFFSET_QUERY"))

    @offset.setter
    def offset(self, v: float):
        self._set("OFFSET", v)

    # --- clock --------------------------------------------------------------
    @property
    def sample_rate(self) -> float:
        return float(self._get("ADVANCED_SCLK_QUERY"))

    @sample_rate.setter
    def sample_rate(self, hz: float):
        self._set("ADVANCED_SCLK", hz)

    # --- arbitrary waveforms ---------------------------------------------------
    def download_segment(self, seg: int, wave, dac_bits: int = 16) -> None:
        """Download a waveform (floats in -1..1, or raw DAC codes) into segment `seg`."""
        codes = to_dac_codes(wave, dac_bits)
        with self._sel():
            self.inst.run("DEFINE_SEGMENT", seg, len(codes))
            self.inst.run("SELECT_SEGMENT", seg)
            self.inst.t.write_binary(":TRAC:DATA 0,#", codes.tobytes())

    def play_standard(self, shape: str, length: int = 4096, cycles: float = 1,
                      dac_bits: int = 16, **params) -> None:
        """WDS Quick Start > Standard: generate, download and play in one call.

        Same as WDS: the standard
        waveform for channel N lives in segment N.
            p.channel(1).play_standard("square", 4096, cycles=4, duty=25)
        """
        from . import standard_waves as sw

        codes = sw.SHAPES[shape](length, cycles=cycles, dac_bits=dac_bits, **params) \
            if shape != "noise" else sw.noise(length, dac_bits=dac_bits, **params)
        self.download_segment(self.n, codes, dac_bits=dac_bits)
        self.play_segment(self.n)

    def play_segment(self, seg: int) -> None:
        with self._sel():
            self.inst.run("SEGMENT_SELECTED_TO_PLAY_BACK", seg)
            self.inst.run("ARBITRARY_MODE")


def to_dac_codes(wave, dac_bits: int = 16) -> np.ndarray:
    """Convert float samples (-1..1) to unsigned DAC codes (uint16 / uint8)."""
    w = np.asarray(wave)
    dtype = np.uint16 if dac_bits == 16 else np.uint8
    if np.issubdtype(w.dtype, np.integer):
        return w.astype(dtype)
    full = (1 << dac_bits) - 1
    w = np.clip(w, -1.0, 1.0)
    return np.round((w + 1.0) / 2.0 * full).astype(dtype)
