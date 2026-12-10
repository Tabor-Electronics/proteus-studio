"""Vector signal analysis for the RX: VSA — demodulate captured IQ and measure quality.

    from proteus_studio.vsa import analyze
    r = analyze(iq, iq_rate=140.625e6, modulation="16QAM", symbol_rate=20e6, filter="RRC", alpha=0.35)
    r.metrics["EVM rms (%)"], r.symbols, r.ideal

What it does to a capture (blind: it does not need to know the data sent):
  1. Resample to a fixed number of samples per symbol and apply the measurement
     filter (matched RRC when the transmitter used RRC).
  2. Symbol timing from the Oerder & Meyr square-law estimator (blind to any
     carrier offset), then refined to 1/8 sample by minimum error.
  3. Carrier frequency and phase from the symbols: 4th-power spectral line
     (all presets have 90-degree symmetry; offsets up to symbol rate / 8),
     block phase tracking, then decision-directed refinement.
  5. A least-squares fit  r = a*d + b*conj(d) + c  against the decided ideal
     points gives gain (a), IQ imbalance (b) and IQ origin offset (c).
     EVM is measured after removing gain, phase, frequency and origin offset;
     The fit is done in the receiver's frame, so receiver IQ imbalance and LO
     leakage are measured correctly even with a carrier offset. IQ imbalance
     stays in the error, as on a 89600-style VSA by default.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from .modulation import constellation, filter_response, occupied_bandwidth

USABLE_FRACTION = 0.9      # signal bandwidth may use up to this fraction of the IQ rate

OVERSAMPLE = 16          # samples per symbol used internally
EDGE_SYMBOLS = 8         # symbols dropped at each end (filter start-up)


@dataclass
class VSAResult:
    symbols: np.ndarray                 # measured symbols, after compensation
    ideal: np.ndarray                   # nearest ideal point for each symbol
    error: np.ndarray                   # symbols - ideal
    metrics: dict = field(default_factory=dict)
    spectrum_f: np.ndarray | None = None
    spectrum_db: np.ndarray | None = None


# -- helpers ---------------------------------------------------------------------
def resample(x: np.ndarray, n_out: int) -> np.ndarray:
    """Band-limited resampling by zero-padding/truncating the spectrum."""
    n = x.size
    X = np.fft.fft(x)
    Y = np.zeros(n_out, dtype=complex)
    h = min(n, n_out) // 2
    Y[:h] = X[:h]
    Y[-h:] = X[-h:]
    return np.fft.ifft(Y) * (n_out / n)


def spectrum(iq: np.ndarray, iq_rate: float, center: float = 0.0):
    """Blackman-windowed spectrum in dB, frequencies centred on `center` (Hz)."""
    w = np.blackman(iq.size)
    X = np.fft.fftshift(np.fft.fft((iq - iq.mean() * 0) * w))
    p = np.abs(X) ** 2 / (np.sum(w) ** 2)
    f = np.fft.fftshift(np.fft.fftfreq(iq.size, 1 / iq_rate)) + center
    return f, 10 * np.log10(p + 1e-20)


def _nearest(r: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return pts[np.argmin(np.abs(r[:, None] - pts[None, :]), axis=1)]


def _ring_weighted_4th(r: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """r^4 weighted per amplitude ring so every symbol adds to the same spectral line.

    For each ring of the ideal constellation, w = mean(p^4)/mean(|p|^4) is real
    (90-degree symmetry). In cross QAM the rings have opposite signs and plain
    r^4 nearly cancels; multiplying by w lines them all up. Rings with w ~ 0
    (no 4-fold phase information) are ignored.
    """
    radii = np.unique(np.round(np.abs(pts), 6))
    w = np.array([np.real(np.mean(pts[np.isclose(np.abs(pts), rad, atol=1e-5)] ** 4)) / rad ** 4
                  for rad in radii])
    rn = r / np.sqrt(np.mean(np.abs(r) ** 2))
    ring = np.argmin(np.abs(np.abs(rn)[:, None] - radii[None, :]), axis=1)
    return rn ** 4 * w[ring]


# -- main entry ----------------------------------------------------------------------
def _carrier(r: np.ndarray, pts: np.ndarray, symbol_rate: float):
    """Frequency (Hz) and phase (rad) of the carrier from symbol samples r.

    4th-power spectral line for a coarse value (valid for |offset| < symbol_rate/8),
    then block-wise 4th-power phase to refine, then decision-directed refinement.
    """
    n = np.arange(r.size)
    z = _ring_weighted_4th(r, pts)
    nfft = 1 << int(np.ceil(np.log2(z.size * 8)))
    Z = np.abs(np.fft.fft(z * np.hanning(z.size), nfft))
    f = np.fft.fftfreq(nfft)[np.argmax(Z)] / 4                     # cycles/symbol
    # block phases (each mod 90 deg), unwrapped, then a straight-line fit
    B = 32
    nb = r.size // B
    if nb >= 4:
        zz = z[: nb * B] * np.exp(-8j * np.pi * f * n[: nb * B])
        ph4 = np.unwrap(np.angle(np.sum(zz.reshape(nb, B), axis=1)))
        slope, _ = np.polyfit(np.arange(nb) * B + B / 2, ph4 / 4, 1)
        f += slope / (2 * np.pi)
    phi = np.angle(np.sum(z * np.exp(-8j * np.pi * f * n))) / 4
    # decision-directed refinement of frequency and phase
    for _ in range(3):
        rr = r * np.exp(-1j * (2 * np.pi * f * n + phi))
        rr /= np.sqrt(np.mean(np.abs(rr) ** 2))
        d = _nearest(rr / _gain(rr, pts), pts)
        dph = np.unwrap(np.angle(rr * np.conj(d)))
        slope, icpt = np.polyfit(n, dph, 1)
        f += slope / (2 * np.pi)
        phi += icpt
    return f * symbol_rate, phi


def _gain(r, pts):
    d = _nearest(r, pts)
    return np.vdot(d, r) / np.vdot(d, d)


def _measure(r_raw: np.ndarray, pts: np.ndarray, f_hz: float, phi: float, symbol_rate: float):
    """Decide symbols and fit r_raw = A*u + B*conj(d)*rot + C, u = d*rot (ideal rotated by the carrier).

    B/A is the IQ imbalance in the signal's frame, as a transmitter's impairment is specified."""
    n = np.arange(r_raw.size)
    rot = np.exp(1j * (2 * np.pi * f_hz / symbol_rate * n + phi))
    r = r_raw / rot
    r = r / np.sqrt(np.mean(np.abs(r) ** 2))
    d = _nearest(r / _gain(r, pts), pts)
    u = d * rot
    # Transmitter impairments live in the signal's own frame: the image term is conj(d) carried by the
    # same carrier rotation (conj(u) would tie the IQ imbalance to the receiver's carrier phase).
    # The origin offset (carrier leakage) sits still at the carrier: a constant in r_raw.
    M = np.column_stack([u, np.conj(d) * rot, np.ones_like(u)])
    (A, B, C), *_ = np.linalg.lstsq(M, r_raw, rcond=None)
    rc = (r_raw - C) / (A * rot)                       # gain, phase, frequency, origin offset removed
    d = _nearest(rc, pts)
    return rc, d, (A, B, C)


def orientation(d: np.ndarray, ref: np.ndarray) -> int | None:
    """Quarter-turns (0..3) between decided symbols d and the transmitted pattern ref (one loop).

    A square constellation looks the same turned by 90 degrees, so the receiver alone can't tell
    I from Q; the sent symbols can. None if d doesn't match the pattern."""
    ref = np.asarray(ref, complex)
    L, n = ref.size, min(d.size, ref.size)
    if L < 16 or n < 16:
        return None
    dp = np.zeros(L, complex)
    dp[:n] = d[:n]
    corr = np.fft.ifft(np.fft.fft(ref) * np.conj(np.fft.fft(dp)))     # sum ref[i+lag] conj(d[i])
    peak = corr[np.argmax(np.abs(corr))]
    if np.abs(peak) < 0.8 * np.sum(np.abs(d[:n]) ** 2):
        return None
    return int(np.round(-np.angle(peak) / (np.pi / 2))) % 4


def analyze(iq: np.ndarray, iq_rate: float, modulation: str, symbol_rate: float,
            filter: str = "RRC", alpha: float = 0.35, center: float = 0.0,
            ref_symbols: np.ndarray | None = None) -> VSAResult:
    """ref_symbols: the transmitted symbol pattern, if known (e.g. our own VSG played it). It fixes
    the sign of the IQ gain imbalance and quadrature error, which a symmetric constellation
    otherwise leaves open."""
    pts = constellation(modulation)
    iq = np.asarray(iq, dtype=complex)
    bw = occupied_bandwidth(symbol_rate, filter, alpha)
    if bw > USABLE_FRACTION * iq_rate:
        max_rs = USABLE_FRACTION * iq_rate / (bw / symbol_rate)
        raise ValueError(f"signal too wide for the receiver: {symbol_rate / 1e6:g} MS/s with {filter} "
                         f"occupies {bw / 1e6:.0f} MHz, but the RX IQ bandwidth is {iq_rate / 1e6:.1f} MHz. "
                         f"Largest symbol rate that can be measured: about {max_rs / 1e6:.0f} MS/s.")
    f_spec, db_spec = spectrum(iq, iq_rate, center)
    n_sym_total = int(iq.size * symbol_rate / iq_rate)
    if n_sym_total < 4 * EDGE_SYMBOLS + 32:
        raise ValueError(f"capture holds only {n_sym_total} symbols; increase the record length "
                         "or lower the symbol rate")

    # 1. resample to OVERSAMPLE samples/symbol and apply the measurement filter
    K = OVERSAMPLE
    # trim so the resampled length is exact: any rounding here would stretch time
    # and make the symbol timing drift across the capture
    ratio = Fraction(K * symbol_rate / iq_rate).limit_denominator(1_000_000)
    if ratio.denominator <= iq.size // 2:
        iq = iq[: iq.size // ratio.denominator * ratio.denominator]
    n_os = round(iq.size * K * symbol_rate / iq_rate)
    y = resample(iq, n_os)
    f = np.fft.fftfreq(n_os, 1 / (K * symbol_rate))
    kind = filter.upper()
    if kind == "RRC":
        meas = filter_response(f, symbol_rate, "RRC", alpha)          # matched filter
    elif kind == "NONE":
        meas = filter_response(f, symbol_rate, "None")                # integrate-and-dump
    else:   # RC is ISI-free as sent; Gaussian has inherent ISI. Only limit the noise bandwidth.
        meas = (np.abs(f) <= symbol_rate * 1.5).astype(float)
    Y = np.fft.fft(y) * meas
    y = np.fft.ifft(Y)

    # 2. symbol timing (Oerder & Meyr square-law: insensitive to carrier offset)
    e = K * EDGE_SYMBOLS
    seg = np.abs(y[e:-e]) ** 2
    tau0 = (-np.angle(np.sum(seg * np.exp(-2j * np.pi * np.arange(seg.size) / K))) / (2 * np.pi) * K) % K

    def sample(tau):
        ys = np.fft.ifft(Y * np.exp(2j * np.pi * np.fft.fftfreq(n_os) * tau))   # advance by tau
        return ys[e:-e:K]

    # 3. carrier from the symbols, then a fine timing search around tau0
    r_raw = sample(tau0)
    f_hz, phi = _carrier(r_raw, pts, symbol_rate)
    best = None
    for dt in np.arange(-0.5, 0.501, 0.125):
        rc, d, _ = _measure(sample(tau0 + dt), pts, f_hz, phi, symbol_rate)
        cost = np.mean(np.abs(rc - d) ** 2)
        if best is None or cost < best[0]:
            best = (cost, tau0 + dt)
    tau = best[1]
    r_raw = sample(tau)
    f_hz, phi = _carrier(r_raw, pts, symbol_rate)
    rc, d, (A, B, C) = _measure(r_raw, pts, f_hz, phi, symbol_rate)
    k = orientation(d, ref_symbols) if ref_symbols is not None else None
    if k is not None and k % 2:
        B = -B                         # decided a quarter-turn off the sent symbols: I and Q swapped

    # 4. metrics
    err = rc - d
    evm = np.abs(err)                                  # reference: average constellation power = 1
    mag_err = np.abs(rc) - np.abs(d)
    ph_err = np.degrees(np.angle(rc * np.conj(d)))
    i_axis, q_axis = A + B, A - B
    m = {
        "EVM rms (%)": 100 * float(np.sqrt(np.mean(evm ** 2))),
        "EVM peak (%)": 100 * float(evm.max()),
        "EVM peak at symbol": int(np.argmax(evm)),
        "MER (dB)": float(10 * np.log10(np.sum(np.abs(d) ** 2) / np.sum(np.abs(err) ** 2))),
        "Mag error rms (%)": 100 * float(np.sqrt(np.mean(mag_err ** 2))),
        "Phase error rms (deg)": float(np.sqrt(np.mean(ph_err ** 2))),
        "Frequency error (Hz)": float(f_hz),
        "IQ offset (dB)": float(20 * np.log10(np.abs(C) / np.abs(A) + 1e-12)),
        "IQ gain imbalance (dB)": float(20 * np.log10(np.abs(i_axis) / np.abs(q_axis))),
        "Quadrature error (deg)": float(np.degrees(np.angle(q_axis / i_axis))),
        "Symbols analysed": int(rc.size),
        "Symbol timing (samples)": float(tau),
        "IQ sign from": "TX symbols" if k is not None else "unresolved (constellation symmetry)",
    }
    return VSAResult(rc, d, err, m, f_spec, db_spec)
