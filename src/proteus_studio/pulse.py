"""Basic pulse modulation (TX: VSG) and pulse analysis (RX: VSA).

    from proteus_studio.pulse import generate_pulse, analyze_pulse
    w = generate_pulse(iq_rate=1.125e9, width=1e-6, pri=10e-6, chirp_bw=5e6)
    r = analyze_pulse(captured_iq, iq_rate=140.625e6)
    r.metrics["Pulse width (s)"], r.metrics["PRI (s)"]

The pulse is built at complex baseband, so the DUC puts it on the carrier.
Edges are raised-cosine shaped (rise time = 10 to 90 %), and the pulse can carry
a linear FM chirp. One segment holds one PRI, so the instrument repeats it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .modulation import IQ_PAIRS_GRANULARITY, MAX_IQ_PAIRS, IQWaveform

# -- generation ---------------------------------------------------------------------
PULSE_SHAPES = ("Rectangular", "Gaussian")
GAUSS_SPAN = 2.1            # a Gaussian pulse is generated out to +/- this many widths (< -100 dB)


def generate_pulse(iq_rate: float = 1.125e9, width: float = 1e-6, pri: float = 10e-6,
                   rise: float = 20e-9, chirp_bw: float = 0.0, freq_offset: float = 0.0,
                   scale: float = 0.9, shape: str = "Rectangular") -> IQWaveform:
    """One PRI of a pulsed carrier (complex baseband).

    width: pulse width at the 50 % points (s); pri: pulse repetition interval (s);
    rise: 10-90 % rise and fall time (s, Rectangular only); chirp_bw: LFM sweep across
    the pulse (Hz, 0 = plain CW pulse); freq_offset: carrier offset from the centre (Hz).
    shape: "Rectangular" (flat top, raised-cosine edges) or "Gaussian" (bell-shaped
    envelope whose width is measured at the 50 % amplitude points, like the analyser).
    The PRI is rounded so the segment length is legal; the actual value is in extra.
    """
    shape = shape.strip().capitalize()
    if shape not in PULSE_SHAPES:
        raise ValueError(f"pulse shape must be one of {PULSE_SHAPES}")
    if not 0 < width < pri:
        raise ValueError("pulse width must be positive and shorter than the PRI")
    if shape == "Gaussian" and 2 * GAUSS_SPAN * width > pri:
        raise ValueError(f"a Gaussian pulse needs a PRI of at least {2 * GAUSS_SPAN:.1f}x its width")
    m = round(pri * iq_rate / IQ_PAIRS_GRANULARITY) * IQ_PAIRS_GRANULARITY
    if m < IQ_PAIRS_GRANULARITY or m > MAX_IQ_PAIRS:
        raise ValueError("PRI gives an illegal segment length at this IQ rate")
    t = np.arange(m) / iq_rate
    if shape == "Gaussian":
        tcen = GAUSS_SPAN * width                         # centre, so the leading tail fits
        env = np.exp(-4 * np.log(2) * ((t - tcen) / width) ** 2)   # 50 % amplitude at +/- width/2
        t0 = tcen - width / 2
        rise = 0.0
    else:
        t0 = 0.5 * rise / 0.8 + 2 / iq_rate               # leave room for the rising edge
        env = _envelope(t, t0, width, rise)
    tc = t - (t0 + width / 2)                            # time from pulse centre
    phase = 2 * np.pi * (freq_offset * t + 0.5 * (chirp_bw / width) * tc ** 2)
    iq = scale * env * np.exp(1j * phase)
    peak = max(np.abs(iq.real).max(), np.abs(iq.imag).max())
    iq *= scale / peak if peak > 0 else 1
    return IQWaveform(iq, np.array([]), "PULSE", 1 / width, iq_rate, "None", 0.0,
                      extra={"pri_s": m / iq_rate, "width_s": width, "rise_s": rise, "shape": shape,
                             "chirp_bw_hz": chirp_bw, "duty": width / (m / iq_rate)})


def _envelope(t, t0, width, rise):
    """Raised-cosine edges whose 50 % points are `width` apart (10-90 % = rise)."""
    edge = max(rise / 0.59, 1e-15)                       # full cosine-edge length for a 10-90 % time
    a = np.clip((t - (t0 - edge / 2)) / edge, 0, 1)
    b = np.clip(((t0 + width + edge / 2) - t) / edge, 0, 1)
    return np.minimum(0.5 - 0.5 * np.cos(np.pi * a), 0.5 - 0.5 * np.cos(np.pi * b))


# -- analysis -----------------------------------------------------------------------
@dataclass
class PulseResult:
    envelope_db: np.ndarray               # |x| in dB relative to pulse-top
    t: np.ndarray                         # time axis (s)
    inst_freq_t: np.ndarray               # time axis inside the first full pulse
    inst_freq: np.ndarray                 # instantaneous frequency inside that pulse (Hz)
    edges: list = field(default_factory=list)   # (rise_time_s, fall_time_s) 50 % crossings
    metrics: dict = field(default_factory=dict)


def _crossings(x: np.ndarray, level: float, rising: bool, hyst: float = 0.0) -> np.ndarray:
    """Fractional sample indices where x crosses `level`, with hysteresis.

    A crossing only counts once x has gone at least `hyst` beyond the level on the
    far side, after having been `hyst` on the near side, so noise on a slow edge
    (e.g. a Gaussian pulse) can't create extra edges. The reported time is the
    exact `level` crossing next to the confirmed transition.
    """
    if not rising:
        x, level = -x, -level
    hi, lo = level + hyst, level - hyst
    out, armed = [], bool(x[0] <= lo)
    up = np.flatnonzero((x[1:] >= hi) & (x[:-1] < hi)) + 1      # candidate confirmations
    down = np.flatnonzero(x <= lo)
    for i in up:
        if not armed:
            # re-arm only if x went down to lo since the last confirmed edge
            prev = out[-1] if out else -1
            j = np.searchsorted(down, prev + 1)
            if j >= down.size or down[j] >= i:
                continue
        k = i
        while k > 0 and x[k - 1] >= level:                      # back to the exact level crossing
            k -= 1
        if k == 0:
            continue
        out.append(k - 1 + (level - x[k - 1]) / (x[k] - x[k - 1]))
        armed = False
    return np.array(out)


def analyze_pulse(iq: np.ndarray, iq_rate: float) -> PulseResult:
    x = np.asarray(iq, dtype=complex)
    a = np.abs(x)
    t = np.arange(x.size) / iq_rate
    # pulse-top level: median of samples in the top part of the envelope
    hi = float(np.percentile(a, 99.9))
    top = float(np.median(a[a > 0.7 * hi])) if np.any(a > 0.7 * hi) else hi
    flat = top > 0.97 * hi              # flat-top pulse; a Gaussian (bell) pulse is referenced to its peak
    if not flat:
        top = hi
    base = float(np.median(a[a < 0.3 * top])) if np.any(a < 0.3 * top) else 0.0
    env_db = 20 * np.log10(a / max(top, 1e-12) + 1e-5)        # display floor -100 dB
    m: dict = {}
    h = 0.05 * top                                       # hysteresis against noise on slow edges
    r50, f50 = _crossings(a, 0.5 * top, True, h), _crossings(a, 0.5 * top, False, h)
    if r50.size == 0 or f50.size == 0 or top <= 2 * base:
        m["Pulses found"] = 0
        return PulseResult(env_db, t, np.array([]), np.array([]), [], m)
    f50 = f50[f50 > r50[0]]                               # start with a complete pulse
    n = min(r50.size, f50.size)
    pairs = [(r, f) for r, f in zip(r50[:n], f50[:n]) if f > r]
    widths = np.array([f - r for r, f in pairs]) / iq_rate
    pri = np.diff(r50) / iq_rate
    h2 = 0.03 * top
    rise10, rise90 = _crossings(a, 0.1 * top, True, h2), _crossings(a, 0.9 * top, True, h2)
    fall90, fall10 = _crossings(a, 0.9 * top, False, h2), _crossings(a, 0.1 * top, False, h2)

    def edge_time(start, stop):
        out = []
        for s in start:
            later = stop[stop > s]
            if later.size and later[0] - s < 1.2 * widths.mean() * iq_rate:
                out.append((later[0] - s) / iq_rate)
        return np.array(out)

    tr, tf = edge_time(rise10, rise90), edge_time(fall90, fall10)

    # inside the first complete pulse: power, overshoot, droop, instantaneous frequency
    r0, f0 = pairs[0]
    margin = max(int(0.1 * (f0 - r0)), 1)
    i0, i1 = int(np.ceil(r0)) + margin, int(np.floor(f0)) - margin
    inside = x[i0:i1]
    inst_t = np.array([])
    inst_f = np.array([])
    if inside.size > 8:
        ph = np.unwrap(np.angle(inside))
        tt = t[i0:i1] - t[i0:i1].mean()
        c2, c1, _ = np.polyfit(tt, ph, 2)               # phase = pi*k*t^2 + 2*pi*f*t + phi0
        f_c, k_rate = c1 / (2 * np.pi), c2 / np.pi
        # instantaneous frequency for display, lightly smoothed
        raw = np.diff(ph) * iq_rate / (2 * np.pi)
        w = max(1, raw.size // 50)
        inst_f = np.convolve(raw, np.ones(w) / w, mode="valid")   # no edge artefacts
        inst_t = (t[i0:i1 - 1] - t[i0])[(w - 1) // 2:(w - 1) // 2 + inst_f.size]
        t_mid = (r0 + f0) / 2 / iq_rate - t[i0:i1].mean()   # exact pulse centre in the fit's time
        m["Carrier offset (Hz)"] = float(f_c + k_rate * t_mid)
        m["Chirp rate (Hz/s)"] = float(k_rate)
        m["Chirp bandwidth (Hz)"] = float(k_rate * widths[0])
        m["Freq. deviation rms (Hz)"] = float(np.std(raw - (f_c + k_rate * (tt[:-1] + 0.5 / iq_rate))))
        aa = np.abs(inside)
        m["Droop (%)"] = float(100 * (aa[: aa.size // 8].mean() - aa[-aa.size // 8:].mean()) / top)
    a_pulse = a[int(r0):int(f0) + 1]
    m.update({
        "Pulse shape": "Flat-top" if flat else "Bell (Gaussian-like)",
        "Pulses found": len(pairs),
        "Pulse width (s)": float(widths.mean()),
        "PRI (s)": float(pri.mean()) if pri.size else float("nan"),
        "PRF (Hz)": float(1 / pri.mean()) if pri.size else float("nan"),
        "Duty cycle (%)": float(100 * widths.mean() / pri.mean()) if pri.size else float("nan"),
        "Rise time 10-90% (s)": float(tr.mean()) if tr.size else float("nan"),
        "Fall time 90-10% (s)": float(tf.mean()) if tf.size else float("nan"),
        "Overshoot (%)": float(100 * (a_pulse.max() - top) / top),
        "Pulse-top power (dBFS)": float(20 * np.log10(top + 1e-12)),
        "On/off ratio (dB)": float(20 * np.log10(top / max(base, 1e-9))),
    })
    edges = [(r / iq_rate, f / iq_rate) for r, f in pairs]
    return PulseResult(env_db, t, inst_t, inst_f, edges, m)
