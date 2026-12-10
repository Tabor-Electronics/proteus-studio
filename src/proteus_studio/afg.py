"""Function-generator (AFG) playback: build the whole waveform and play it directly.

No IQ, no up-converter: the channel is put in direct mode, the sample clock is set,
and every DAC sample is computed here and downloaded. Interpolation is switched off too:
`:SOUR:MODE DIR` leaves an earlier X8 in place, which plays the samples at fs/8
(seen on a P9484M: a 1 GHz sine came out as a 125 MHz waveform).

DAC rules (Proteus):
  * direct mode runs up to 9 GS/s;
  * the sample size depends on the model: P908x take 8-bit samples, the other Proteus models
    16-bit at every rate (a P9484M plays 16-bit cleanly at 9 GS/s; 8-bit data there gives
    error 205 / "unfinished operation" or a garbled output);
  * IQ (DUC) playback is different: its samples are uploaded at <= 2.5 GS/s and higher
    DAC rates come only from interpolation (see rf.VSG).
"""
from __future__ import annotations

import time

import numpy as np

from . import rf
from . import standard_waves as sw
from .impairments import DIRECT_KEYS, Impairments, apply_direct
from .waveplan import best_length_cycles

MAX_RATE = 9e9                 # direct-mode DAC clock limit
MIN_RATE = 1e9 / 10            # lowest rate the tab offers


def dac_bits_for(fs: float, inst=None) -> int:
    """Sample size the DAC takes in direct mode.

    Decided by the model in *IDN?: P908x = 8-bit, every other Proteus = 16-bit at every rate
    (a P9484M plays 16-bit samples cleanly at 9 GS/s). :SYST:INF:DAC? is asked only for a
    model we don't recognise: on a P9484M its M0/M1 answer changed with the instrument's state,
    so it can't be trusted for this. With no instrument: 16-bit."""
    model = _model(inst) if inst is not None else ""
    if model.startswith("P908"):
        return 8
    if model.startswith("P"):
        return 16
    mode = dac_mode(inst) if inst is not None else None
    return 8 if mode == "M1" else 16


def _model(inst) -> str:
    """Model from *IDN?, asked once per connection (the preview calls this on every edit)."""
    cached = getattr(inst, "_afg_model", None)
    if cached is not None:
        return cached
    lock = getattr(inst, "lock", None)
    if lock is not None and not lock.acquire(timeout=0.1):
        return ""                        # instrument busy (e.g. a capture): don't block the window
    try:
        parts = [x.strip() for x in str(inst.idn).split(",")]
        model = parts[1].upper() if len(parts) > 1 else ""
    except Exception:  # noqa: BLE001
        return ""
    finally:
        if lock is not None:
            lock.release()
    try:
        inst._afg_model = model
    except AttributeError:
        pass
    return model


def dac_mode(inst) -> str | None:
    """'M0' or 'M1' from :SYST:INF:DAC?. A good answer is cached per connection; a failed or
    odd one is not, so the next download asks again."""
    if getattr(inst, "_afg_dac_mode", None):
        return inst._afg_dac_mode
    reply = ""
    for _ in range(2):
        try:
            with inst.lock:
                reply = str(inst.query(":SYST:INF:DAC?")).strip().strip('"').upper()
        except Exception:  # noqa: BLE001 - try once more, then fall back to the model
            reply = ""
        if reply in ("M0", "M1"):
            inst._afg_dac_mode = reply
            return reply
    inst._afg_dac_mode_last_reply = reply
    return None


def check_rate(fs: float) -> None:
    if not MIN_RATE <= fs <= MAX_RATE:
        raise ValueError(f"AFG sample rate {fs / 1e9:g} GS/s is outside {MIN_RATE / 1e9:g}-{MAX_RATE / 1e9:g} GS/s")


def build(shape: str, length: int, cycles: float, fs: float, params: dict | None = None,
          seed: int | None = None, bits: int | None = None, impairments: dict | None = None,
          applied: dict | None = None) -> np.ndarray:
    """DAC codes for one segment (uint16, or uint8 for an 8-bit DAC).

    impairments: noise (snr_db) and/or a spur (spur_freq_hz, spur_dbc), see impairments.py.
    `applied`, if given, is filled with what was actually added (snapped spur, scaling)."""
    bits = bits or dac_bits_for(fs)
    params = params or {}
    if shape == "noise":
        codes = sw.noise(length, dac_bits=bits, seed=seed)
    else:
        codes = sw.SHAPES[shape](length, cycles=cycles, dac_bits=bits, **params)
    imp = Impairments.from_dict(impairments, allowed=DIRECT_KEYS)
    if not imp.as_dict():
        return codes
    half = ((1 << bits) - 1) / 2
    y, done = apply_direct(codes / half - 1.0, fs, imp)
    if applied is not None:
        applied.update(done)
    return np.round((y + 1.0) * half).astype(codes.dtype)


def plan_for(freq: float, fs: float):
    """Segment length and whole cycles closest to `freq` (see waveplan)."""
    check_rate(fs)
    return best_length_cycles(freq, fs)


class InstrumentError(RuntimeError):
    pass


def _check(inst, cmd: str) -> None:
    reply = inst.query(":SYST:ERR?").strip()
    if reply and not reply.lstrip("+").startswith("0"):
        raise InstrumentError(f"the instrument rejected {cmd}: {reply}")


def play(inst, channel: int, shape: str, fs: float, length: int, cycles: float = 1,
         params: dict | None = None, segment: int | None = None, output: bool = True,
         impairments: dict | None = None) -> dict:
    """Direct-mode playback of a standard waveform. Returns what was played."""
    check_rate(fs)
    bits = dac_bits_for(fs, inst)
    applied: dict = {}
    codes = build(shape, length, cycles, fs, params, bits=bits, impairments=impairments, applied=applied)
    seg = segment or channel
    data = codes.astype("<u2").tobytes() if bits == 16 else codes.astype(np.uint8).tobytes()

    def wr(cmd: str) -> None:
        """Send one command and stop at the first one the instrument rejects.

        "Resource temporarily unavailable" means the instrument was busy: wait and try once more."""
        inst.write(cmd)
        try:
            _check(inst, cmd)
        except InstrumentError as e:
            if "temporarily unavailable" not in str(e).lower():
                raise
            time.sleep(0.3)
            inst.write("*CLS")
            inst.write(cmd)
            _check(inst, cmd)

    with inst.lock:
        inst.write("*CLS")                   # start with an empty error queue
        wr(f":INST:CHAN {channel}")
        wr(":SOUR:MODE DIR")                 # plain waveform: IQ / up-converter off
        wr(":SOUR:INT NONE")                 # DIR alone keeps the VSG's X8: samples would play at fs/8
        rf.CHANNEL_MODE[channel] = "DIR"
        wr(f":FREQ:RAST {fs:.12g}")
        wr(":INIT:CONT ON")
        wr(f":TRAC:DEF {seg},{codes.size}")
        wr(f":TRAC:SEL {seg}")
        inst.t.write_binary(":TRAC:DATA 0,#", data)
        _check(inst, f":TRAC:DATA ({len(data)} bytes, {bits}-bit)")
        wr(f":FUNC:MODE:SEGM {seg}")
        if output:
            wr(":OUTP ON")
    freq = cycles * fs / length if shape != "noise" else 0.0
    how = f"model ({_model(inst)})" if _model(inst).startswith("P") else "instrument (:SYST:INF:DAC?)"
    return {"channel": channel, "shape": shape, "fs": fs, "length": int(codes.size), "cycles": cycles,
            "freq": freq, "dac_bits": bits, "dac_bits_from": how, "segment": seg,
            "params": dict(params or {}),
            "impairments": Impairments.from_dict(impairments, allowed=DIRECT_KEYS).as_dict(),
            "impairments_applied": {k: float(v) for k, v in applied.items()}}
