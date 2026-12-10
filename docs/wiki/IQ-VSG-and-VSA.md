# IQ: VSG and VSA

The IQ path works in complex baseband. The VSG builds I and Q samples, the instrument's
**DUC** interpolates them and its **NCO** moves them to the centre frequency. On the RX side
the **DDC** brings the signal back down and the VSA demodulates it.

```mermaid
flowchart LR
    S["Signal type:<br/>QPSK…128QAM,<br/>AM/FM/PM, tones, pulse"] --> B["Build IQ<br/>(+ impairments)"]
    B --> P["Simulated preview:<br/>4 displays + quality"]
    P --> D["Download & play<br/>interleaved I,Q at ≤ 2.5 GS/s"]
    D --> U["DUC: interpolate X2/X4/X8,<br/>NCO to centre frequency"]
    U --> R["RX: VSA<br/>DDC at the same centre,<br/>140.6 MS/s IQ"]
    R --> M["Spectrum · I/Q ·<br/>Constellation · Quality"]
```

## TX: VSG

### Output (DUC)

| Setting | Meaning |
|---|---|
| **TX channel** | Output channel |
| **Centre frequency** | NCO frequency, where the signal appears |
| **DAC clock** | up to 9 GS/s |
| **Interpolation** | X2, X4 or X8 |
| **IQ sample rate** | DAC clock ÷ interpolation; shown in red if above 2.5 GS/s |
| **+6 dB NCO gain** | the NCO's 6 dB option |

### Rate rules

- IQ samples are uploaded and played at **≤ 2.5 GS/s**. Higher DAC clocks come only from
  interpolation: 9 GS/s needs X4 (2.25 GS/s IQ) or X8 (1.125 GS/s IQ). 9 GS/s with X2 would
  be 4.5 GS/s IQ and is refused.
- The waveform is sent as **one interleaved stream**, I0, Q0, I1, Q1…, 16-bit codes, with the
  segment twice the number of IQ pairs and IQ mode **ONE**.
- The playback order is: DAC clock 2.5 GS/s for the upload, segment definition and data,
  DUC mode, interpolation, IQ mode, final DAC clock, NCO frequency, output on. Each command
  is checked; an error names the one refused.

### Signals

| Type | Settings |
|---|---|
| **Digital modulation** | QPSK, 8QAM, 16QAM, 32QAM, 64QAM, 128QAM; symbol rate, symbols, filter (RRC, RC, Gaussian, None) and roll-off α / BT |
| **Pulse** | Rectangular or Gaussian shape, width (at 50 %), PRI, rise/fall, chirp bandwidth |
| **Tone, Two-tone, AM, FM, PM** | offset from centre, modulating tone, AM depth, FM/PM deviation, tone spacing |
| **Impairments** | noise, IQ imbalance, quadrature, carrier leakage, frequency offset, phase noise. See [Impairments](Impairments.md). |

Symbol counts and tone frequencies are snapped so the loop repeats seamlessly; the values
actually used are reported.

### Simulated preview

The same four displays as the VSA, computed from the waveform before it is downloaded,
with a **Simulated quality** table (symbols, IQ pairs, samples per symbol, bandwidth, PAPR,
EVM, MER…). A clean waveform reads about 0.1 % EVM; impairments show here first.

## RX: VSA

### Input (DDC)

| Setting | Meaning |
|---|---|
| **RX channel** | 1 or 2 |
| **Centre frequency** | DDC frequency; set it to the VSG's centre |
| **ADC clock** | default 2.25 GS/s |
| **Record length** | raised automatically in digital mode to hold about 400 symbols |
| **IQ sample rate** | ADC clock ÷ 16 = 140.6 MS/s. Signals up to about 125 MHz wide can be measured. |

### Measurement modes

| Mode | Displays | Table |
|---|---|---|
| **Digital demod** | spectrum, I/Q, constellation | EVM, MER, magnitude and phase error, frequency error, IQ offset, gain imbalance, quadrature error |
| **Pulse** | spectrum, envelope, frequency in the pulse | width, PRI, PRF, duty, rise/fall, overshoot, droop, chirp, carrier offset |
| **Analog demod** | spectrum, demodulated signal | AM depth/rate, FM/PM deviation/rate, carrier, two-tone IMD3 |

Every value is explained in [Measurements](Measurements.md).

**Copy settings from TX** takes centre frequency, modulation, symbol rate, filter and
record length from what the VSG last played.

A signal wider than the receiver can take, or a capture with too few symbols, is reported in
full across the table, with the largest symbol rate that would fit.

## Typical workflow

1. **IQ · VSG + VSA**. In the VSG choose the signal, centre frequency and DAC clock / interpolation.
2. Check the simulated preview, then **Download & play**.
3. On the VSA: **Copy settings from TX**, **Run**.
4. Read EVM and MER, look at the constellation. To make room, **◂ Hide TX** folds the VSG to one line.
5. Add impairments (VSG **Edit…** or the AI) and watch the matching VSA numbers move.

On a P9484M, a 16QAM at 2.2 GHz, 20 MS/s, played and measured this way, read about
1.2 % EVM and 38.7 dB MER.
