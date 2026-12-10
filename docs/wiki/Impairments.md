# Impairments

Impairments are added to a waveform **before it is downloaded**. They let you test a receiver,
or check that the VSA measures what it should. They are off by default.

## Where to set them

- **In a TX tab:** the one-line row **Impairments: none · Edit…**. **Edit…** opens a small
  window; every value starts at **Off**, **All off** clears them. Active impairments show
  in orange, on the row and in the folded TX line.
- **With the AI:** *"add 25 dB SNR noise and 2 degrees of quadrature error"*. The AI replays
  the signal that is on with only the impairments changed. Impairments stay on through later
  changes until you say *"remove the impairments"*.

## Direct (AFG)

| Impairment | What is added |
|---|---|
| **Noise: SNR** | white noise; SNR = signal power ÷ noise power over the whole DAC band |
| **Spur frequency + level** | an extra tone at that frequency, its level in dBc. Snapped to whole cycles per loop. |

## IQ (VSG)

Each one maps onto a VSA measurement, so you can check the analyser reads back what you put in.

| Impairment | What is added | Read on RX: VSA as |
|---|---|---|
| **Noise: SNR** | noise limited to the signal's band; for QPSK…128QAM the SNR inside the symbol-rate bandwidth | **MER** (≈ SNR), EVM |
| **IQ gain imbalance** | I gain ÷ Q gain, in dB | **IQ gain imbalance** |
| **Quadrature error** | the Q axis turned that many degrees from 90° to I | **Quadrature error** |
| **Carrier leakage** | a constant added to I and Q, in dBc relative to the signal's rms | **IQ offset** |
| **Frequency offset** | the whole signal shifted. Snapped to whole cycles per loop. | **Frequency error** |
| **Phase noise** | slow random phase wander, in degrees rms | **Phase error rms** |

Checked through the simulated DUC → DDC loop at 0.9, 1.2 and 2.2 GHz: 0.5 dB imbalance,
2.0° quadrature, −30 dBc leakage and 25 dB SNR read back as 0.5 dB, 2.0°, −29.6 dB and
25.1 dB MER.

## Behaviour to know

- **Loops stay seamless.** Noise and phase noise repeat exactly every loop, and frequency
  offsets and spurs are rounded to whole cycles per loop. The value actually used is reported.
  A 5 kHz offset on a 1,024-symbol 16QAM loop becomes 9.77 kHz.
- **No clipping.** With heavy noise the signal is lowered a little so noise peaks fit the DAC,
  for example by 0.7 dB at 20 dB SNR. The amount is reported.
- **The sign of imbalance and quadrature.** A square constellation looks the same turned by
  90°, which swaps I and Q. When our own VSG played the signal, the VSA uses the sent symbols to
  settle it; its **IQ sign from** line says **TX symbols** when it could. With a signal from
  elsewhere it says **unresolved**, and only the size is certain.
