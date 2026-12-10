"""In-memory Proteus simulator — lets everyone develop and run tests without hardware.

It keeps a dict of last-set values per (channel, header) so set/query round-trips
behave like the instrument. Extend `RESPONSES` when you need a richer fake.
"""
from __future__ import annotations

import re

import numpy as np

from .base import ScpiError, ScpiResult, Transport

RESPONSES = {
    "*IDN?": "Tabor Electronics,P2584M,000000000,1.240.36 (simulated)",
    "*OPT?": "SIM",
    ":SYST:ERR?": '0, "no error"',
    ":SYST:TEMP?": "45.0",
    "*OPC?": "1",
    ":INST:CHAN?": "1",
}

# Simulator assumption: full-scale RX input (Vpp) per range. Not hardware data.
_RANGE_VPP = {"HIGH": 1.0, "MED": 0.6, "LOW": 0.25}

_HDR = re.compile(r"^\s*([:*]?[A-Za-z:]+)\s*(.*)$")


class SimulatedTransport(Transport):
    description = "Simulator"

    def __init__(self, model: str = "P2584M", channels: int = 4):
        self.model, self.channels = model, channels
        self._open = False
        self.state: dict[tuple[int, str], str] = {}
        self.channel = 1
        self.segments: dict[int, bytes] = {}
        self.history: list[str] = []  # handy in tests
        # digitizer (AWT) state: input n is looped back from AWG channel n
        self.dig = {"freq": 5.4e9, "chan": 1, "frames": 1, "length": 19200, "range": "HIGH"}
        self._rng = np.random.default_rng(1)

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    def send_scpi(self, cmd: str) -> ScpiResult:
        if not self._open:
            raise ScpiError("simulator not open")
        self.history.append(cmd)
        out = ""
        for part in cmd.split(";"):
            out = self._one(part.strip())
        return ScpiResult(out)

    def _one(self, cmd: str) -> str:
        if cmd in RESPONSES:
            return RESPONSES[cmd]
        m = _HDR.match(cmd)
        if not m:
            raise ScpiError(f"bad command {cmd!r}")
        hdr, arg = m.group(1).upper(), m.group(2).strip()
        if arg == "?":  # ':VOLT?' splits as hdr=':VOLT', arg='?'
            hdr, arg = hdr + "?", ""
        if hdr in (":INST:CHAN", ":INST:SEL", ":INST:CHAN?", ":INST:SEL?"):
            if hdr.endswith("?") or not arg:
                return str(self.channel)
            ch = int(arg)
            if not 1 <= ch <= self.channels:
                raise ScpiError(f"channel {ch} out of range")
            self.channel = ch
            return ""
        if hdr.startswith(":DIG"):
            return self._dig(hdr, arg)
        if hdr.endswith("?"):
            return self.state.get((self.channel, hdr[:-1]), "0")
        if arg.endswith("?"):  # e.g. ':VOLT MAX?'
            return "1.2" if "MAX" in arg.upper() else "0"
        self.state[(self.channel, hdr)] = arg
        return ""

    def write_binary(self, header: str, data: bytes) -> ScpiResult:
        self.history.append(f"{header}<{len(data)} bytes>")
        seg = int(self.state.get((self.channel, ":TRAC:SEL"), "1"))
        self.segments[seg] = bytes(data)
        return ScpiResult("")

    def read_binary(self, cmd: str, num_bytes: int) -> bytes:
        self.history.append(cmd)
        if cmd.upper().startswith(":DIG:DATA:READ"):
            return self._capture(num_bytes // 2).astype("<u2").tobytes()
        return bytes(num_bytes)

    # -- digitizer -------------------------------------------------------------
    def _dig(self, hdr: str, arg: str) -> str:
        d = self.dig
        if hdr == ":DIG:DATA:SIZE?":
            return str(d["frames"] * d["length"] * 2)
        if hdr == ":DIG:FREQ?":
            return repr(d["freq"])
        if hdr == ":DIG:CHAN:RANG?":
            return d["range"]
        if hdr == ":DIG:FREQ" and arg:
            d["freq"] = float(arg)
        elif hdr in (":DIG:CHAN:SEL", ":DIG:CHAN") and arg:
            d["chan"] = int(arg.upper().replace("CH", ""))
        elif hdr == ":DIG:CHAN:RANG":
            d["range"] = arg.upper()[:4].replace("MEDI", "MED")
        elif hdr in (":DIG:ACQUIRE:FRAM:DEF", ":DIG:ACQ:FRAM:DEF", ":DIG:ACQ:DEF"):
            frames, length = (int(v) for v in arg.split(","))
            d["frames"], d["length"] = frames, length
        return ""

    def _capture(self, n: int) -> np.ndarray:
        """What a loopback cable from AWG channel N to digitizer input N would show."""
        d, ch = self.dig, self.dig["chan"]
        noise = self._rng.normal(0, 2.0, n)
        st = lambda h, default: self.state.get((ch, h), default)
        seg = int(st(":FUNC:MODE:SEGM", "0") or 0)
        if st(":OUTP", "OFF").upper() not in ("ON", "1") or seg not in self.segments:
            return np.clip(np.round(2048 + noise), 0, 4095).astype(np.uint16)
        wave = np.frombuffer(self.segments[seg], dtype="<u2").astype(np.float64)
        wave = wave / 32767.5 - 1.0                          # -1..1
        awg_rate = float(st(":FREQ:RAST", "2.5e9"))
        vpp = float(st(":VOLT", "0.5"))
        # random start phase each capture, like a free-running real capture
        t = (self._rng.uniform(0, len(wave)) + np.arange(n) * awg_rate / d["freq"]) % len(wave)
        v = np.interp(t, np.arange(len(wave) + 1), np.append(wave, wave[0])) * vpp / 2
        codes = 2048 + v / (_RANGE_VPP.get(d["range"], 1.0) / 2) * 2048 + noise
        return np.clip(np.round(codes), 0, 4095).astype(np.uint16)
