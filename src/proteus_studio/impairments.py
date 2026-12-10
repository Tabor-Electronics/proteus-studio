"""Signal impairments, added to a waveform before it is downloaded (requested through the AI).

Direct (AFG) waveforms, real samples:
  snr_db       additive white noise; SNR = signal power / noise power over the full DAC band
  spur_freq_hz, spur_dbc   an extra tone at that frequency, its level relative to the signal

IQ (VSG) waveforms, complex baseband - each maps onto an RX: VSA measurement:
  snr_db                 additive white noise; for digital modulation the SNR inside the
                         symbol-rate bandwidth (what the VSA reads as MER), else the whole IQ band
  gain_imbalance_db      I gain over Q gain                                             -> IQ gain imbalance
  quadrature_error_deg   angle between the Q and I axes, off 90 degrees               -> Quadrature error
  iq_offset_dbc          carrier leakage (a constant added to I and Q) vs signal rms     -> IQ offset
  freq_offset_hz         the whole signal shifted in frequency                            -> Frequency error
  phase_noise_deg_rms    slow random phase wander                                          -> Phase error / EVM

Every impairment keeps the loop seamless: noise and phase noise are periodic by
construction, and frequency offsets and spurs are snapped to whole cycles per loop
(the snapped values are reported). The result is scaled down if needed so nothing
clips; that scaling is reported too.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace

import numpy as np

DIRECT_KEYS = ("snr_db", "spur_freq_hz", "spur_dbc")
IQ_KEYS = ("snr_db", "gain_imbalance_db", "quadrature_error_deg", "iq_offset_dbc",
           "freq_offset_hz", "phase_noise_deg_rms")


@dataclass
class Impairments:
    snr_db: float | None = None
    spur_freq_hz: float | None = None
    spur_dbc: float | None = None
    gain_imbalance_db: float = 0.0
    quadrature_error_deg: float = 0.0
    iq_offset_dbc: float | None = None
    freq_offset_hz: float = 0.0
    phase_noise_deg_rms: float = 0.0
    seed: int = 1
    applied: dict = field(default_factory=dict)     # what was actually put in (snapped values, scaling)

    @classmethod
    def from_dict(cls, d: dict | None, allowed=None) -> Impairments:
        d = dict(d or {})
        names = {f.name for f in fields(cls)} - {"applied"}
        unknown = [k for k in d if k not in names or (allowed and k not in allowed and k != "seed")]
        if unknown:
            raise ValueError(f"unknown impairment(s) {unknown}; use {list(allowed or names)}")
        return cls(**{k: (None if v is None else float(v) if k != "seed" else int(v)) for k, v in d.items()})

    def as_dict(self) -> dict:
        """Only the impairments that are switched on."""
        out = {}
        for k in (*DIRECT_KEYS, *IQ_KEYS):
            v = getattr(self, k)
            if v is not None and v != 0.0:
                out[k] = v
        if "spur_freq_hz" in out and "spur_dbc" not in out:
            out.pop("spur_freq_hz")
        return out

    def describe(self) -> str:
        labels = {"snr_db": "noise {:g} dB SNR", "spur_dbc": "spur {:g} dBc", "gain_imbalance_db": "gain imbalance {:g} dB",
                  "quadrature_error_deg": "quadrature {:g}°", "iq_offset_dbc": "carrier leak {:g} dBc",
                  "freq_offset_hz": "freq offset {:g} Hz", "phase_noise_deg_rms": "phase noise {:g}° rms"}
        d = {**self.as_dict(), **{k: v for k, v in self.applied.items() if k in labels}}
        return ", ".join(labels[k].format(v) for k, v in d.items() if k in labels)


def _rng(imp: Impairments, n: int):
    return np.random.default_rng(1000003 * imp.seed + n)


def _periodic_phase_noise(n: int, rms_deg: float, rng) -> np.ndarray:
    """Slow phase wander that repeats exactly every n samples (1/f^2 shaped, low frequencies)."""
    k = max(4, min(n // 2 - 1, n // 200))                  # bins used: the slow part of the spectrum
    spec = np.zeros(n // 2 + 1, complex)
    bins = np.arange(1, k + 1)
    spec[1:k + 1] = (rng.standard_normal(k) + 1j * rng.standard_normal(k)) / bins
    th = np.fft.irfft(spec, n)
    th *= np.radians(rms_deg) / (np.std(th) + 1e-30)
    return th


def apply_direct(x: np.ndarray, fs: float, imp: Impairments) -> tuple[np.ndarray, dict]:
    """x: real samples in -1..1 (one loop). Returns impaired samples (peak <= 1) and what was applied."""
    n = x.size
    y = x.astype(np.float64).copy()
    p = float(np.mean((x - x.mean()) ** 2)) or 0.5
    applied: dict = {}
    rng = _rng(imp, n)
    if imp.spur_dbc is not None and imp.spur_freq_hz:
        k = round(imp.spur_freq_hz * n / fs)
        if not 0 < k < n // 2:
            raise ValueError(f"spur frequency must be between {fs / n:g} Hz and {fs / 2:g} Hz")
        amp = np.sqrt(2 * p) * 10 ** (imp.spur_dbc / 20)
        y += amp * np.sin(2 * np.pi * k * np.arange(n) / n)
        applied.update(spur_freq_hz=k * fs / n, spur_dbc=imp.spur_dbc)
    if imp.snr_db is not None:
        y += rng.standard_normal(n) * np.sqrt(p / 10 ** (imp.snr_db / 10))
        applied["snr_db"] = imp.snr_db
    peak = float(np.max(np.abs(y)))
    if peak > 1:
        y /= peak
        applied["scaled_db"] = -20 * np.log10(peak)          # signal lowered so the noise peaks fit
    return y, applied


def apply_iq(z: np.ndarray, iq_rate: float, imp: Impairments,
             noise_bw: float | None = None, noise_occ: float = 0.35) -> tuple[np.ndarray, dict]:
    """z: complex baseband (one loop), |I|,|Q| <= peak. Returns impaired z with the same peak.

    noise_bw: the bandwidth snr_db refers to (a digital signal's symbol rate, so the SNR is
    what the VSA reads as MER); None = the whole IQ band."""
    n = z.size
    peak0 = float(max(np.max(np.abs(z.real)), np.max(np.abs(z.imag)))) or 1.0
    p = float(np.mean(np.abs(z) ** 2)) or 1.0
    rms = np.sqrt(p)
    i, q = z.real.copy(), z.imag.copy()
    applied: dict = {}
    rng = _rng(imp, n)
    if imp.gain_imbalance_db:
        g = 10 ** (imp.gain_imbalance_db / 40)
        i, q = i * g, q / g
        applied["gain_imbalance_db"] = imp.gain_imbalance_db
    phi = np.radians(imp.quadrature_error_deg)
    out = i * np.exp(-0.5j * phi) + 1j * q * np.exp(0.5j * phi)   # Q axis phi away from I, centred
    if imp.quadrature_error_deg:
        applied["quadrature_error_deg"] = imp.quadrature_error_deg
    if imp.phase_noise_deg_rms:
        out = out * np.exp(1j * _periodic_phase_noise(n, imp.phase_noise_deg_rms, rng))
        applied["phase_noise_deg_rms"] = imp.phase_noise_deg_rms
    if imp.freq_offset_hz:
        k = round(imp.freq_offset_hz * n / iq_rate)
        out = out * np.exp(2j * np.pi * k * np.arange(n) / n)
        applied["freq_offset_hz"] = k * iq_rate / n
    if imp.iq_offset_dbc is not None:
        c = rms * 10 ** (imp.iq_offset_dbc / 20)
        out = out + c * (1 + 1j) / np.sqrt(2)
        applied["iq_offset_dbc"] = imp.iq_offset_dbc
    if imp.snr_db is not None:
        noise = rng.standard_normal(n) + 1j * rng.standard_normal(n)
        if noise_bw:
            # band-limited, like a generator's AWGN: flat over the signal's band (noise_bw * occ),
            # scaled so the power inside noise_bw is P / SNR -> the VSA's MER reads the SNR
            occ = noise_bw * (1 + noise_occ)
            spec = np.fft.fft(noise)
            spec[np.abs(np.fft.fftfreq(n, 1 / iq_rate)) > occ / 2] = 0
            noise = np.fft.ifft(spec)
            target = p / 10 ** (imp.snr_db / 10) * occ / noise_bw
        else:
            target = p / 10 ** (imp.snr_db / 10)
        out = out + noise * np.sqrt(target / np.mean(np.abs(noise) ** 2))
        applied["snr_db"] = imp.snr_db
    peak = float(max(np.max(np.abs(out.real)), np.max(np.abs(out.imag))))
    if peak > peak0:
        out *= peak0 / peak
        applied["scaled_db"] = -20 * np.log10(peak / peak0)
    return out, applied


def impair_waveform(w, imp: Impairments):
    """A copy of an IQWaveform with IQ impairments applied (extra['impairments'] says which)."""
    if not imp.as_dict():
        return w
    digital = bool(w.symbol_rate) and w.modulation.upper() not in ("PULSE",) and w.symbols.size > 0
    z, applied = apply_iq(w.iq, w.iq_rate, imp, noise_bw=w.symbol_rate if digital else None,
                          noise_occ=w.alpha if w.filter in ("RRC", "RC") else 0.35)
    imp.applied = applied
    extra = {**w.extra, "impairments": imp.describe(), "impairments_applied": applied}
    return replace(w, iq=z, extra=extra)
