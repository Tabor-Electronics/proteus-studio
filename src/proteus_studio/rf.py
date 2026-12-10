"""RF signal paths on a Proteus AWT: DUC on TX (the VSG) and DDC on RX (the VSA).

    from proteus_studio import Proteus
    from proteus_studio.modulation import generate
    from proteus_studio.rf import VSG, IQReceiver

    with Proteus.connect("lan", host="192.168.1.50") as p:
        w = generate("16QAM", symbol_rate=20e6, iq_rate=1.125e9)
        VSG(p).play(w, channel=1, cf=2.2e9, interpolation=8)          # DAC clock = 9 GS/s
        rx = IQReceiver(p)
        rx.configure(channel=1, cf=2.2e9, adc_rate=2.25e9, length=9600)
        iq = rx.acquire_iq()                                          # complex baseband
        print(rx.iq_rate)

The command sequences follow a DUC/DDC script proven on a P9484M:
  TX: segment written with the DAC at 2.5 GS/s, then :SOUR:MODE DUC, :SOUR:INT,
      :SOUR:IQM ONE, :FREQ:RAST = IQ rate x interpolation, :SOUR:NCO:CFR1.
  RX: :DIG:MODE DUAL, :DIG:DDC:MODE COMP, :DIG:DDC:CFR<n>, :DIG:DDC:CLKS AWG;
      I and Q come back interleaved as offset-binary words (mid-scale 16384).
To check on hardware: the RX word size and the decimation (read from :DIG:DDC:DEC?).
"""
from __future__ import annotations

import re

import numpy as np

from .digitizer import Digitizer, ScopeSettings
from .modulation import IQWaveform

INTERPOLATIONS = (2, 4, 8)

#: what the TX: VSG last played, so the RX: VSA can match it with one click
LAST_TX: dict = {}
DDC_MIDSCALE = 16384
DEFAULT_DECIMATION = 16          # used only if :DIG:DDC:DEC? can't be read


def record_length_for(pri: float, adc_rate: float, decimation: int = DEFAULT_DECIMATION,
                      periods: float = 2.5, maximum: int = 2_000_000) -> int:
    """RX record length (multiple of 96) holding `periods` PRIs at the DDC output rate."""
    n = periods * pri * adc_rate / decimation * 2          # x2: I and Q words per sample
    return int(min(maximum, max(960, -(-n // 96) * 96)))


class VSG:
    """Plays an IQ waveform through the digital up-converter of one TX channel."""

    def __init__(self, inst):
        self.inst = inst

    def play(self, w: IQWaveform, channel: int = 1, cf: float = 1e9, interpolation: int = 8,
             segment: int | None = None, six_db: bool = False, output: bool = True) -> dict:
        if interpolation not in INTERPOLATIONS:
            raise ValueError(f"interpolation must be one of {INTERPOLATIONS}")
        seg = segment or channel
        codes = w.interleaved_codes(16)
        wr = self.inst.write
        with self.inst.lock:
            wr(f":INST:CHAN {channel}")
            wr(":FREQ:RAST 2.5e9")                       # 16-bit DAC mode while writing
            wr(":INIT:CONT ON")
            wr(f":TRAC:DEF {seg},{codes.size}")
            wr(f":TRAC:SEL {seg}")
            self.inst.t.write_binary(":TRAC:DATA 0,#", codes.astype("<u2").tobytes())
            wr(":SOUR:MODE DUC")
            wr(f":SOUR:INT X{interpolation}")
            wr(":SOUR:IQM ONE")
            wr(f":FREQ:RAST {w.iq_rate * interpolation:.12g}")
            wr(f":SOUR:NCO:CFR1 {cf:.12g}")
            wr(f":SOUR:NCO:SIXD1 {'ON' if six_db else 'OFF'}")
            wr(f":FUNC:MODE:SEGM {seg}")
            if output:
                wr(":OUTP ON")
        return {"dac_rate": w.iq_rate * interpolation, "iq_pairs": w.iq.size, "segment": seg}

    def stop(self, channel: int = 1) -> None:
        with self.inst.lock:
            self.inst.write(f":INST:CHAN {channel}")
            self.inst.write(":OUTP OFF")


class IQReceiver(Digitizer):
    """Digitizer with the complex DDC on: returns baseband IQ around a centre frequency."""

    def __init__(self, inst):
        super().__init__(inst)
        self.cf = 0.0
        self.decimation = DEFAULT_DECIMATION
        self.decimation_known = False

    @property
    def iq_rate(self) -> float:
        return self.settings.sample_rate / self.decimation if self.settings else 0.0

    def configure(self, channel: int = 1, cf: float = 1e9, adc_rate: float = 2.25e9,
                  length: int = 9600, range: str = "HIGH") -> None:
        if channel not in (1, 2):
            raise ValueError("RX channel must be 1 or 2")
        length = int(length) // 96 * 96                  # frame length: multiple of 96
        w = self.inst.write
        with self.inst.lock:
            w(":DIG:INIT OFF")
            w(":DIG:MODE DUAL")
            w(f":DIG:FREQ {adc_rate:.12g}")
            w(f":DIG:CHAN:SEL {channel}")
            w(f":DIG:CHAN:RANG {range.upper()}")
            w(":DIG:DDC:MODE COMP")
            w(f":DIG:DDC:CFR{channel} {cf:.12g}")
            w(f":DIG:DDC:PHAS{channel} 0")
            w(":DIG:DDC:CLKS AWG")
            w(":DIG:CHAN:STATE ENAB")
            w(":DIG:TRIG:SOURCE CPU")
            w(f":DIG:ACQuire:FRAM:DEF 1,{length}")
            w(":DIG:ACQuire:FRAM:CAPT 1,1")
            w(":DIG:DATA:SEL ALL")
            w(":DIG:DATA:TYPE FRAM")
            self.num_bytes = int(float(self.inst.query(":DIG:DATA:SIZE?")))
            try:
                self.decimation = int(re.sub(r"\D", "", self.inst.query(":DIG:DDC:DEC?")) or 0)
                self.decimation_known = self.decimation > 0
            except Exception:  # noqa: BLE001
                self.decimation_known = False
            if not self.decimation_known:
                self.decimation = DEFAULT_DECIMATION
        if self.num_bytes <= 0:
            raise RuntimeError("digitizer reported a data size of 0 bytes")
        self.cf = cf
        self.settings = ScopeSettings(channel=channel, sample_rate=adc_rate, length=length,
                                      range=range)

    def acquire_iq(self) -> np.ndarray:
        return decode_ddc(self.acquire_raw())


def decode_ddc(raw: bytes) -> np.ndarray:
    """Interleaved I,Q DDC words -> complex samples (scaled to about +/-1).

    Words may arrive as 32-bit (upper half unused) or 16-bit; both are detected.
    Offset-binary data (all values 0..32767) has mid-scale 16384 removed;
    anything else is read as signed 16-bit.
    """
    w32 = np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<u4")
    if w32.size and not np.any(w32 >> 16):
        words = w32.astype(np.int64)
    else:
        words = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<u2").astype(np.int64)
    if words.size and words.max() < 2 * DDC_MIDSCALE:
        v = words - DDC_MIDSCALE
    else:
        v = words.astype(np.uint16).view(np.int16).astype(np.int64)
    n = v.size // 2
    return (v[0:2 * n:2] + 1j * v[1:2 * n:2]) / DDC_MIDSCALE
