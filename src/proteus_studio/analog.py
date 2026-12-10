"""Analog IQ signals for the TX: VSG (tone, two-tone, AM, FM, PM) and their analysis.

The carrier frequency comes from the DUC's NCO; these functions only build the
complex baseband. For AM with I = 1 + m*cos(2*pi*fm*t) and Q = 0, the NCO puts
the carrier at the centre frequency and the tone appears as AM sidebands.

    from proteus_studio.analog import generate_analog, analyze_analog
    w = generate_analog("AM", iq_rate=1.125e9, mod_freq=5e6, am_depth=60)
    r = analyze_analog(captured_iq, iq_rate=140.625e6)
    r.metrics["AM depth (%)"]

Every frequency is snapped so the segment holds whole cycles and loops cleanly;
the values actually used are returned in `extra`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .modulation import IQ_PAIRS_GRANULARITY, MAX_IQ_PAIRS, IQWaveform

ANALOG = ("Tone", "Two-tone", "AM", "FM", "PM")
MIN_IQ_PAIRS = 4096


def _loop_length(iq_rate: float, *freqs: float) -> tuple[int, float]:
    """Segment length M holding whole cycles of every frequency, if one fits.

    M must be a multiple of the IQ granularity and >= MIN_IQ_PAIRS. If no exact
    length fits in memory, a long segment is used and the frequencies are
    snapped to its resolution (iq_rate / M).
    Returns (M, resolution).
    """
    from fractions import Fraction
    from math import lcm

    den = IQ_PAIRS_GRANULARITY
    exact = True
    for f in freqs:
        if f:
            r = Fraction(abs(f) / iq_rate).limit_denominator(1 << 22)
            if abs(float(r) - abs(f) / iq_rate) > 1e-12:
                exact = False
            den = lcm(den, r.denominator)
    if exact and den <= MAX_IQ_PAIRS:
        m = den * max(1, -(-MIN_IQ_PAIRS // den))
    else:
        m = 1 << 18
    return m, iq_rate / m


def _snap(f: float, res: float) -> float:
    return round(f / res) * res


def generate_analog(kind: str, iq_rate: float = 1.125e9, offset: float = 0.0, mod_freq: float = 1e6,
                    am_depth: float = 50.0, fm_deviation: float = 1e6, pm_deviation_deg: float = 90.0,
                    spacing: float = 1e6, scale: float = 0.9) -> IQWaveform:
    """kind: Tone, Two-tone, AM, FM or PM.

    offset: tone/carrier offset from the centre frequency (Hz)
    mod_freq: modulating tone (AM/FM/PM, Hz); am_depth in %; fm_deviation peak (Hz);
    pm_deviation_deg peak (degrees); spacing: two-tone separation (Hz).
    """
    k = kind.strip().lower()
    names = {n.lower(): n for n in ANALOG}
    if k not in names:
        raise ValueError(f"unknown analog signal {kind!r}; choose from {ANALOG}")
    base = {"tone": offset, "two-tone": spacing}.get(k, mod_freq)
    if k != "tone" and base <= 0:
        raise ValueError("modulation / spacing frequency must be positive")
    if max(abs(offset) + abs(base) + (fm_deviation if k == "fm" else 0), abs(offset)) > 0.45 * iq_rate:
        raise ValueError("signal extends beyond the IQ bandwidth; lower the frequencies")
    m, res = _loop_length(iq_rate, offset, base)
    off, fmod = _snap(offset, res), _snap(base, res)
    t = np.arange(m) / iq_rate
    extra: dict = {"offset_hz": off}
    if k == "tone":
        iq = np.exp(2j * np.pi * off * t)
    elif k == "two-tone":
        sp = fmod
        iq = 0.5 * (np.exp(2j * np.pi * (off - sp / 2) * t) + np.exp(2j * np.pi * (off + sp / 2) * t))
        extra["spacing_hz"] = sp
    elif k == "am":
        d = np.clip(am_depth, 0, 100) / 100
        iq = (1 + d * np.cos(2 * np.pi * fmod * t)) * np.exp(2j * np.pi * off * t)
        extra.update(mod_freq_hz=fmod, am_depth_pct=100 * d)
    elif k == "fm":
        beta = fm_deviation / fmod
        iq = np.exp(1j * (2 * np.pi * off * t + beta * np.sin(2 * np.pi * fmod * t)))
        extra.update(mod_freq_hz=fmod, fm_deviation_hz=fm_deviation, mod_index=beta)
    else:  # PM
        iq = np.exp(1j * (2 * np.pi * off * t + np.radians(pm_deviation_deg) * np.cos(2 * np.pi * fmod * t)))
        extra.update(mod_freq_hz=fmod, pm_deviation_deg=pm_deviation_deg)
    peak = max(np.abs(iq.real).max(), np.abs(iq.imag).max())
    iq = iq * (scale / peak)
    bw = {"tone": 0.0, "two-tone": fmod, "am": 2 * fmod,
          "fm": 2 * (fm_deviation + fmod), "pm": 2 * fmod * (1 + np.radians(pm_deviation_deg))}[k]
    extra["bandwidth_hz"] = bw
    extra["papr_db"] = float(10 * np.log10(np.max(np.abs(iq) ** 2) / np.mean(np.abs(iq) ** 2)))
    return IQWaveform(iq, np.array([]), names[k].upper(), fmod or 1.0, iq_rate, "None", 0.0, extra=extra)


# -- analysis ---------------------------------------------------------------------
@dataclass
class AnalogResult:
    t: np.ndarray
    demod: np.ndarray              # AM: envelope (normalised); FM: freq (Hz); PM: phase (deg)
    demod_label: str
    metrics: dict = field(default_factory=dict)


def _tone(x: np.ndarray, rate: float, fmin: float = 0.0) -> tuple[float, float]:
    """Strongest tone above fmin in a real signal: (frequency, peak amplitude).

    Frequency from the FFT peak with parabolic refinement; amplitude from a direct
    least-squares fit at that frequency (no window scalloping error).
    """
    n = x.size
    x = x - x.mean()
    w = np.hanning(n)
    X = np.abs(np.fft.rfft(x * w))
    f = np.fft.rfftfreq(n, 1 / rate)
    X[f < fmin] = 0
    k = int(np.argmax(X))
    if 0 < k < X.size - 1:
        a, b, c = X[k - 1], X[k], X[k + 1]
        den = a - 2 * b + c
        k = k + (0.5 * (a - c) / den if den else 0.0)
    fr = float(k * rate / n)
    t = np.arange(n) / rate
    amp = 2 * abs(np.mean(x * np.exp(-2j * np.pi * fr * t)))
    return fr, float(amp)


def _peaks(x: np.ndarray, rate: float, count: int):
    """The `count` strongest spectral lines (freq, dBFS) of complex x, at least 4 bins apart."""
    w = np.blackman(x.size)
    X = np.abs(np.fft.fftshift(np.fft.fft(x * w))) / w.sum()
    f = np.fft.fftshift(np.fft.fftfreq(x.size, 1 / rate))
    out, Y = [], X.copy()
    for _ in range(count):
        k = int(np.argmax(Y))
        out.append((float(f[k]), float(20 * np.log10(X[k] + 1e-15))))
        Y[max(0, k - 4):k + 5] = 0
    return out, f, X


def _level_at(f, X, freq):
    return float(20 * np.log10(X[int(np.argmin(np.abs(f - freq)))] + 1e-15))


def analyze_analog(iq: np.ndarray, iq_rate: float, kind: str = "AM") -> AnalogResult:
    """Measurements for the chosen signal type (AM, FM, PM, Tone or Two-tone)."""
    x = np.asarray(iq, dtype=complex)
    t = np.arange(x.size) / iq_rate
    k = kind.strip().lower()
    fmin = 3 * iq_rate / x.size
    if k == "two-tone":
        (f1, l1), (f2, l2) = sorted(_peaks(x, iq_rate, 2)[0])
        _, f, X = _peaks(x, iq_rate, 1)
        sp = f2 - f1
        im3 = max(_level_at(f, X, f1 - sp), _level_at(f, X, f2 + sp))
        m = {"Tone 1 offset (Hz)": f1, "Tone 2 offset (Hz)": f2, "Tone spacing (Hz)": sp,
             "Tone 1 level (dBFS)": l1, "Tone 2 level (dBFS)": l2,
             "IMD3 (dBc)": im3 - max(l1, l2)}
        env = np.abs(x)
        return AnalogResult(t, env / env.max(), "Envelope (relative)", m)

    # carrier: strongest line, refined from the phase slope
    pk, f, X = _peaks(x, iq_rate, 1)
    fc = pk[0][0]
    ph = np.unwrap(np.angle(x * np.exp(-2j * np.pi * fc * t)))
    fc += np.polyfit(t, ph, 1)[0] / (2 * np.pi)
    ph = np.unwrap(np.angle(x * np.exp(-2j * np.pi * fc * t)))
    ph -= ph.mean()
    env = np.abs(x)
    a0 = env.mean()
    m = {"Carrier offset (Hz)": float(fc), "Carrier power (dBFS)": float(20 * np.log10(a0 + 1e-12))}
    if k == "tone":
        lines, f, X = _peaks(x, iq_rate, 2)
        m["SFDR (dBc)"] = lines[0][1] - lines[1][1]
        return AnalogResult(t, np.degrees(ph), "Phase (deg)", m)
    if k == "am":
        f_am, a_am = _tone(env, iq_rate, fmin)
        m.update({"AM depth (%)": 100 * a_am / a0 if a0 else 0.0, "AM rate (Hz)": f_am})
        return AnalogResult(t, env / a0 if a0 else env, "Envelope (relative)", m)
    if k == "pm":
        f_pm, a_pm = _tone(ph, iq_rate, fmin)
        m.update({"PM deviation peak (deg)": float(np.degrees(a_pm)), "PM rate (Hz)": f_pm})
        return AnalogResult(t, np.degrees(ph), "Phase (deg)", m)
    inst_f = np.diff(ph) * iq_rate / (2 * np.pi)
    f_fm, a_fm = _tone(inst_f, iq_rate, fmin)
    m.update({"FM deviation peak (Hz)": a_fm, "FM rate (Hz)": f_fm,
              "Modulation index": a_fm / f_fm if f_fm else 0.0})
    return AnalogResult(t[:-1], inst_f, "Frequency (Hz)", m)
