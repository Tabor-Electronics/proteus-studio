"""Standard waveforms — vectorised NumPy versions of the Wave Design Studio waveforms.

Formulas, phase conventions, clipping and rounding
(round-half-to-even) match WDS bit-for-bit
(see tests/test_standard_waves.py). Each waveform is one vector operation held in
memory - no per-sample loop and no temp files on disk, unlike WDS.

    codes = sine(length=4096, cycles=4, phase_deg=90)          # uint16 DAC codes
    codes = square(4096, cycles=1, duty=25, dac_bits=8)        # uint8 for P908x
"""
from __future__ import annotations

import numpy as np


def dac_scale(dac_bits: int = 16, vmin: float | None = None, vmax: float | None = None,
              offset: float = 0.0, amplitude: float | None = None) -> tuple[float, float, int]:
    """Return (dac_amp, dac_mid, max_dac) the way WDS does.

    With no arguments: full-scale (whole DAC range).
    With vmin/vmax/offset/amplitude: the WDS 'amplitude toggle' mapping.
    """
    max_dac = (1 << dac_bits) - 1
    mid_dac = (max_dac + 1) // 2
    if vmin is None or vmax is None or amplitude is None:
        return max_dac / 2.0, max_dac / 2.0, max_dac
    lo = (vmin - offset) / amplitude * max_dac + mid_dac
    hi = (vmax - offset) / amplitude * max_dac + mid_dac
    return (hi - lo) / 2.0, (hi + lo) / 2.0, max_dac


def _to_codes(unit: np.ndarray, dac_bits: int, dac_amp=None, dac_mid=None) -> np.ndarray:
    """unit-scale (-1..1) -> DAC codes with WDS rounding and clipping."""
    amp, mid, max_dac = dac_scale(dac_bits)
    amp = amp if dac_amp is None else dac_amp
    mid = mid if dac_mid is None else dac_mid
    codes = np.clip(np.round(unit * amp + mid), 0, max_dac)
    return codes.astype(np.uint16 if dac_bits > 8 else np.uint8)


def sine(length: int, cycles: float = 1, phase_deg: float = 0, dac_bits: int = 16, **kw):
    n = np.arange(length)
    return _to_codes(np.sin(n * cycles * 2 * np.pi / length + np.deg2rad(phase_deg)), dac_bits, **kw)


def triangle(length: int, cycles: float = 1, phase_deg: float = 0, dac_bits: int = 16, **kw):
    ph = (phase_deg + np.arange(length) * 360.0 / (length / cycles)) % 360.0
    k = 0.01111111  # WDS constant (~1/90)
    u = np.where(ph <= 90, ph * k, np.where(ph <= 270, -ph * k + 2.0, ph * k - 4.0))
    return _to_codes(u, dac_bits, **kw)


def square(length: int, cycles: float = 1, duty: float = 50, dac_bits: int = 16, **kw):
    period = length / cycles
    u = np.where(np.arange(length) % period < period * duty / 100.0, 1.0, -1.0)
    return _to_codes(u, dac_bits, **kw)


def ramp(length: int, cycles: float = 1, delay: float = 0, rise: float = 60, fall: float = 30,
         dac_bits: int = 16, **kw):
    """delay/rise/fall in % of the period (WDS Ramp tab)."""
    p = length / cycles
    t = np.arange(length) % p
    d0, r = p * delay / 100, p * rise / 100
    f0, f = p * (delay + rise) / 100, p * fall / 100
    up = 2.0 / r if r >= 1e-4 else 0.0
    dn = -2.0 / f if f >= 1e-4 else 0.0
    u = np.full(length, -1.0)
    u = np.where((t >= f0) & (t <= f0), 1.0, u)
    u = np.where((t >= f0) & (t <= f0 + f), dn * (t - f0) + 1.0, u)
    u = np.where((t >= d0) & (t <= d0 + r), up * (t - d0) - 1.0, u)
    return _to_codes(u, dac_bits, **kw)


def sinc(length: int, cycles: float = 1, zero_crossings: int = 10, dac_bits: int = 16, **kw):
    """Matches WDS's state machine: x sweeps pi->0, peak, 0->pi, then repeats."""
    period = length / cycles
    half = zero_crossings // 2
    step = 2 * np.pi / period
    xs = np.empty(length)
    i, x = 0, np.pi
    while i < length:
        k = max(int(np.floor((x - 1e-12) / step)) + 1, 0) if x > 1e-12 else 0
        seg = x - step * np.arange(min(k, length - i))  # descending part
        xs[i:i + len(seg)] = seg
        i += len(seg)
        x -= step * len(seg)
        if i >= length:
            break
        xs[i] = 0.0  # the peak
        i += 1
        x += step
        k = max(int(np.ceil((np.pi - x) / step)), 0)
        seg = x + step * np.arange(min(k, length - i))  # ascending part
        xs[i:i + len(seg)] = seg
        i += len(seg)
        x += step * len(seg)
        x = np.pi - (x % np.pi)
    with np.errstate(invalid="ignore", divide="ignore"):
        u = np.where(xs == 0, 1.0, np.sin(half * xs) / (xs * half))
    return _to_codes(u, dac_bits, **kw)


def gaussian(length: int, cycles: float = 1, exponent: float = 20, dac_bits: int = 16, **kw):
    p = length / cycles
    x = ((np.arange(length) % p) - p / 2) / exponent
    return _to_codes(2 * np.exp(-(x * x)) - 1, dac_bits, **kw)


def exponential(length: int, cycles: float = 1, exponent: float = -20, dac_bits: int = 16, **kw):
    p = length / cycles
    base = 0.5 if exponent < 0 else 1.5
    u = np.clip(2 * (np.exp((np.arange(length) % p) / exponent) - base), -1, 1)
    return _to_codes(u, dac_bits, **kw)


def dc(length: int, level_code: float, dac_bits: int = 16):
    max_dac = (1 << dac_bits) - 1
    v = int(np.clip(np.round(level_code), 0, max_dac))
    return np.full(length, v, dtype=np.uint16 if dac_bits > 8 else np.uint8)


def noise(length: int, dac_bits: int = 16, seed: int | None = None, **kw):
    rng = np.random.default_rng(seed)
    return _to_codes(rng.random(length) * 2 - 1, dac_bits, **kw)


# --- PRBS (same LFSR taps as WDS) -------------------------------------------
_PRBS = {9: (8, 4), 11: (10, 8), 15: (14, 13), 23: (22, 17), 31: (30, 27)}


def prbs_bits(order: int, n: int) -> np.ndarray:
    """PRBS bit sequence, bit-exact with WDS."""
    if order == 7:  # WDS uses its own tap form for PRBS7, seed 1
        out, reg = np.empty(n, dtype=np.uint8), 1
        for i in range(n):
            bit = (reg ^ (reg >> 2) ^ (reg >> 3) ^ (reg >> 5)) & 1
            out[i] = bit
            reg = ((reg << 1) | bit) & 0x7F
        return out
    a, b = _PRBS[order]
    mask = (1 << order) - 1
    reg = mask
    out = np.empty(n, dtype=np.uint8)
    for i in range(n):  # LFSR is inherently serial; fine for pattern lengths
        fb = ((reg >> a) ^ (reg >> b)) & 1
        out[i] = reg & 1
        reg = ((reg << 1) | fb) & mask
    return out


def prbs(order: int, baud: float, dac_bits: int = 16, **kw) -> tuple[np.ndarray, float]:
    """Return (codes, sample_rate). Like WDS: sclk = baud*ceil(1e9/baud),
    length = lcm(2^order-1, 64) bits."""
    nbits = int(np.lcm(2 ** order - 1, 64))
    spb = int(np.ceil(1e9 / baud))
    bits = np.repeat(prbs_bits(order, nbits), spb).astype(float)
    return _to_codes(bits * 2 - 1, dac_bits, **kw), baud * spb


SHAPES = {
    "sine": sine, "triangle": triangle, "square": square, "ramp": ramp, "sinc": sinc,
    "gaussian": gaussian, "exponential": exponential, "noise": noise,
}
