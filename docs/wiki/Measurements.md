# Measurements reference

## RX: VSA: Digital demod

The VSA resamples the capture, applies the matched filter (RRC; integrate-and-dump for None),
finds symbol timing and the carrier, then fits the decided symbols. EVM is measured after
gain, phase, frequency and origin offset are removed. The reference is a constellation of
average power 1.

| Measurement | Meaning |
|---|---|
| **EVM rms (%)** | rms error vector, relative to the average constellation power |
| **EVM peak (%)**, **EVM peak at symbol** | the largest error vector, and which symbol it is |
| **MER (dB)** | signal power ÷ error power, close to the in-band SNR for noise-limited signals |
| **Mag error rms (%)** | rms of the magnitude part of the error |
| **Phase error rms (deg)** | rms of the phase part of the error |
| **Frequency error (Hz)** | carrier offset between the signal and the DDC centre |
| **IQ offset (dB)** | carrier leakage (origin offset) relative to the signal |
| **IQ gain imbalance (dB)** | I gain ÷ Q gain, in the signal's own frame |
| **Quadrature error (deg)** | how far the Q axis is from 90° to I |
| **IQ sign from** | **TX symbols** when the sent pattern settled which way round I and Q are; else **unresolved** |
| **Symbols analysed**, **Symbol timing (samples)** | how much was measured, and the timing found |

## RX: VSA: Pulse

| Measurement | Meaning |
|---|---|
| **Pulses found** | complete pulses in the capture |
| **Pulse shape** | Flat-top or Bell (Gaussian) |
| **Pulse width (s)** | at 50 % amplitude |
| **PRI (s)**, **PRF (Hz)**, **Duty cycle (%)** | repetition interval, its rate, width ÷ PRI |
| **Rise time 10-90% (s)**, **Fall time 90-10% (s)** | edge times |
| **Overshoot (%)**, **Droop (%)** | top-of-pulse shape |
| **Pulse-top power (dBFS)**, **On/off ratio (dB)** | level, and on vs off |
| **Carrier offset (Hz)** | carrier inside the pulse vs the DDC centre |
| **Chirp bandwidth (Hz)**, **Chirp rate (Hz/s)**, **Freq. deviation rms (Hz)** | frequency sweep within the pulse |

**Copy settings from TX** (and the AI) set the record long enough to hold about 2.5 pulse repetition intervals.

## RX: VSA: Analog demod

| Signal | Measurements |
|---|---|
| **Tone** | Frequency, carrier offset and power, SFDR |
| **Two-tone** | each tone's offset and level, tone spacing, **IMD3 (dBc)** |
| **AM** | **AM depth (%)**, AM rate, carrier offset and power |
| **FM** | **FM deviation peak (Hz)**, FM rate, modulation index |
| **PM** | **PM deviation peak (deg)**, PM rate |

## RX: Scope

| Readout | Meaning |
|---|---|
| **Cursors X1, X2, ΔX** | sample positions and their distance |
| **Δt, 1/Δt** | that distance in time, and as a frequency |
| **Y1, Y2, ΔY** | ADC codes (0–4095, mid-scale 2048) |
| **FFT** | dBFS relative to ADC full scale, Blackman window |

## TX: VSG: Simulated quality

The same digital-demod measurements, computed on the waveform before download. It also
shows: symbols in the waveform, IQ pairs, samples per symbol, occupied bandwidth and **PAPR**
(peak-to-average power ratio). A clean waveform reads about 0.1 % EVM, so anything higher
comes from impairments or the signal settings.
