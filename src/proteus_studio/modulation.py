"""Digital modulation for the TX: VSG — QAM presets, pulse-shaping filters, IQ data.

    from proteus_studio.modulation import generate
    w = generate("16QAM", symbol_rate=20e6, iq_rate=1.125e9, filter="RRC", alpha=0.35)
    codes = w.interleaved_codes()   # uint16 I,Q,I,Q,... ready for :TRAC:DATA in DUC mode

How the waveform is made (all numpy, no SciPy):
  1. Random symbols are drawn from the chosen constellation.
  2. Pulse shaping is applied in the frequency domain to the *periodic* symbol
     sequence, so the segment loops on the instrument with no glitch at the seam.
  3. The shaped spectrum is evaluated directly at the IQ sample rate, so any
     symbol rate works, not only whole samples-per-symbol.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

# Segment length granularity for interleaved IQ (I and Q both count): 64 words
IQ_PAIRS_GRANULARITY = 32
MAX_IQ_PAIRS = 16_000_000

FILTERS = ("RRC", "RC", "Gaussian", "None")


# -- constellations --------------------------------------------------------------
def _square(m: int) -> np.ndarray:
    k = round(np.sqrt(m))
    levels = np.arange(-(k - 1), k, 2, dtype=float)
    i, q = np.meshgrid(levels, levels)
    return (i + 1j * q).ravel()


def _cross(m: int) -> np.ndarray:
    """32QAM and 128QAM: a square grid with the corners removed."""
    k = {32: 6, 128: 12}[m]
    corner = {32: 1, 128: 2}[m]
    pts = _square(k * k)
    lim = k - 1 - 2 * (corner - 1)                  # outermost level kept at corners
    keep = ~((np.abs(pts.real) >= lim) & (np.abs(pts.imag) >= lim))
    return pts[keep]


def _star8() -> np.ndarray:
    """8QAM, star form: 4 points at 45/135/... degrees, 4 on the axes, outer/inner = 1+sqrt(3)."""
    inner = np.exp(1j * np.pi / 4 * np.array([1, 3, 5, 7]))
    outer = (1 + np.sqrt(3)) / np.sqrt(2) * np.exp(1j * np.pi / 2 * np.arange(4))
    return np.concatenate([inner, outer])


def constellation(name: str) -> np.ndarray:
    """Ideal points, scaled to an average power of 1."""
    name = name.upper()
    if name == "QPSK":
        pts = _square(4)
    elif name == "8QAM":
        pts = _star8()
    elif name in ("16QAM", "64QAM"):
        pts = _square(int(name[:-3]))
    elif name in ("32QAM", "128QAM"):
        pts = _cross(int(name[:-3]))
    else:
        raise ValueError(f"unknown modulation {name!r}; choose from {MODULATIONS}")
    return pts / np.sqrt(np.mean(np.abs(pts) ** 2))


MODULATIONS = ("QPSK", "8QAM", "16QAM", "32QAM", "64QAM", "128QAM")


# -- pulse shaping (frequency response) -------------------------------------------
def filter_response(f: np.ndarray, symbol_rate: float, kind: str = "RRC", alpha: float = 0.35) -> np.ndarray:
    """Frequency response H(f) of the pulse-shaping filter, H(0) = 1.

    kind: RRC (root raised cosine, alpha = roll-off), RC (raised cosine),
          Gaussian (alpha = BT product), None (rectangular symbols).
    """
    x = np.abs(f) / symbol_rate                    # frequency in units of the symbol rate
    kind = kind.upper()
    if kind in ("RRC", "RC"):
        a = max(float(alpha), 1e-6)
        lo, hi = (1 - a) / 2, (1 + a) / 2
        h = np.where(x <= lo, 1.0, 0.0)
        mid = (x > lo) & (x <= hi)
        h[mid] = 0.5 * (1 + np.cos(np.pi / a * (x[mid] - lo)))
        return np.sqrt(h) if kind == "RRC" else h
    if kind == "GAUSSIAN":
        bt = max(float(alpha), 1e-3)
        return np.exp(-(x / bt) ** 2 * np.log(2) / 2)
    if kind == "NONE":
        return np.sinc(x)
    raise ValueError(f"unknown filter {kind!r}; choose from {FILTERS}")


def occupied_bandwidth(symbol_rate: float, kind: str, alpha: float) -> float:
    if kind.upper() in ("RRC", "RC"):
        return symbol_rate * (1 + alpha)
    if kind.upper() == "GAUSSIAN":
        return symbol_rate * 2.0 * max(alpha, 0.3)
    return symbol_rate * 4.0


# -- waveform -----------------------------------------------------------------------
@dataclass
class IQWaveform:
    iq: np.ndarray                 # complex baseband at iq_rate, peak |I|,|Q| <= scale
    symbols: np.ndarray            # transmitted constellation points (one period)
    modulation: str
    symbol_rate: float
    iq_rate: float
    filter: str
    alpha: float
    extra: dict = field(default_factory=dict)

    @property
    def samples_per_symbol(self) -> float:
        return self.iq_rate / self.symbol_rate

    def interleaved_codes(self, dac_bits: int = 16) -> np.ndarray:
        """I,Q,I,Q,... as unsigned DAC codes (mid-scale = 0 V)."""
        full = 2**dac_bits - 1
        def code(v):
            return np.round((np.clip(v, -1, 1) + 1) / 2 * full)
        out = np.empty(2 * self.iq.size)
        out[0::2] = code(self.iq.real)
        out[1::2] = code(self.iq.imag)
        return out.astype(np.uint16 if dac_bits == 16 else np.uint8)


def symbol_count_for_loop(symbol_rate: float, iq_rate: float, wanted: int) -> tuple[int, int]:
    """Smallest symbol count >= wanted whose length in IQ samples is a whole, legal number.

    Returns (n_symbols, n_iq_samples).
    """
    ratio = Fraction(iq_rate / symbol_rate).limit_denominator(100_000)
    step = ratio.denominator                       # symbols per whole number of samples
    n = max(step, -(-wanted // step) * step)
    while True:
        m = n * ratio.numerator // ratio.denominator
        if m % IQ_PAIRS_GRANULARITY == 0:
            break
        n += step
        if n > 64 * max(wanted, step):
            raise ValueError("can't find a loop length; try a rounder symbol rate")
    if m > MAX_IQ_PAIRS:
        raise ValueError(f"waveform too long ({m} IQ samples); use fewer symbols")
    return int(n), int(m)


def generate(modulation: str = "16QAM", symbol_rate: float = 20e6, iq_rate: float = 1.125e9,
             n_symbols: int = 1024, filter: str = "RRC", alpha: float = 0.35,
             scale: float = 0.9, seed: int = 1) -> IQWaveform:
    """Build one seamlessly-looping IQ waveform."""
    if symbol_rate <= 0 or iq_rate <= 0:
        raise ValueError("rates must be positive")
    bw = occupied_bandwidth(symbol_rate, filter, alpha)
    if bw > iq_rate:
        raise ValueError(f"signal bandwidth {bw / 1e6:.1f} MHz is wider than the IQ rate "
                         f"{iq_rate / 1e6:.1f} MS/s; lower the symbol rate or interpolation")
    pts = constellation(modulation)
    n, m = symbol_count_for_loop(symbol_rate, iq_rate, n_symbols)
    rng = np.random.default_rng(seed)
    sym = pts[rng.integers(0, pts.size, n)]

    # spectrum of the periodic impulse train, evaluated on the M-point output grid
    k = np.rint(np.fft.fftfreq(m) * m).astype(np.int64)   # integer frequency bins (exact)
    f = k * symbol_rate / n                         # Hz
    spec = np.fft.fft(sym)[np.mod(k, n)]
    iq = np.fft.ifft(spec * filter_response(f, symbol_rate, filter, alpha))
    peak = max(np.abs(iq.real).max(), np.abs(iq.imag).max())
    iq *= scale / peak
    return IQWaveform(iq, sym, modulation.upper(), symbol_rate, iq_rate, filter, alpha,
                      extra={"papr_db": 10 * np.log10(np.max(np.abs(iq) ** 2) / np.mean(np.abs(iq) ** 2)),
                             "bandwidth_hz": bw})
