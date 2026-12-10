# The Proteus instrument

Tabor's **Proteus** is a family of arbitrary waveform generators. The **AWT** (arbitrary
waveform transceiver) models also have a digitizer, so one box both **transmits** (TX) and
**receives** (RX). Proteus Studio names everything that way: TX for the DAC outputs, RX for
the ADC inputs.

Models differ in channel count, DAC rate and sample size. What is written here is what
Proteus Studio uses and what has been confirmed on a **P9484M**; check your model's
datasheet for its exact limits.

```mermaid
flowchart LR
    subgraph TX["TX: each DAC channel"]
        MEM["Waveform memory<br/>(segments)"] --> MODE{"Mode"}
        MODE -->|Direct| DAC["DAC<br/>up to 9 GS/s"]
        MODE -->|DUC| INT["Interpolation<br/>X2 / X4 / X8"] --> NCO["NCO mixer<br/>→ centre frequency"] --> DAC
        DAC --> OUT(("TX out"))
    end
    subgraph RX["RX: digitizer"]
        IN(("RX in")) --> ADC["ADC, 12-bit<br/>up to 5.4 GS/s"]
        ADC --> RMODE{"DDC"}
        RMODE -->|Off: real samples| RAW["Real samples<br/>→ RX: Scope"]
        RMODE -->|Complex| DDC["NCO mixer + decimate ÷16<br/>→ RX: VSA"]
    end
```

## The DACs (TX)

Each TX channel plays waveforms from its own memory. A waveform is a **segment**: a block
of samples that loops for as long as the output is on.

### Direct mode

The DAC plays the segment's samples exactly as they were written. Proteus Studio's
**TX: AFG** uses this mode.

- **Sample rate:** up to 9 GS/s on the P948x models (2.5 GS/s on the P258x).
- **Sample size depends on the model:** the P908x models take 8-bit samples. The others,
  the P9484M included, take 16-bit samples, written as unsigned codes with mid-scale at 0 V.
- **Frequency:** a segment of *L* samples holding *c* whole cycles plays at *c · fs / L*. So the
  frequency is set by the segment length and the sample clock, and changing the clock moves
  it.
- **Interpolation must be off.** Switching to direct mode does not turn off interpolation left
  on by the DUC mode. A segment would then play at a fraction of the clock.

### DUC (IQ) mode

The segment holds **complex baseband**, I and Q interleaved as one stream (IQ mode
**ONE**). The **digital up-converter** interpolates it by 2, 4 or 8, and an **NCO**
(numerically controlled oscillator) shifts it to the centre frequency. Proteus Studio's
**TX: VSG** uses this mode.

- **IQ sample rate:** at most **2.5 GS/s**, written in 16-bit mode.
- **DAC clock:** IQ rate × interpolation, up to 9 GS/s. For example 1.125 GS/s × 8 = 9 GS/s.
- **Bandwidth:** the IQ rate sets how wide the signal can be. At 1.125 GS/s the baseband must
  stay within about ±500 MHz of the centre.
- **Frequency:** the NCO sets the centre frequency, so the waveform itself only has to
  describe the modulation.
- **+6 dB NCO gain:** an option that raises the NCO output by 6 dB.

### Images and Nyquist

A DAC running at *fs* produces images around multiples of *fs*. A 1 GHz tone at 9 GS/s
also appears at 8 GHz and 10 GHz. Anything sampled by the RX side folds back into its own
Nyquist band, which is why that 8 GHz image shows up near 2.6 GHz on a 5.4 GS/s scope.

## The ADC (RX)

The digitizer samples the RX inputs with a **12-bit ADC**: codes 0 to 4095, with 2048 at
mid-scale. Input range is **HIGH**, **MED** or **LOW**.

### Real (direct) sampling

The ADC samples are returned as they are. Proteus Studio's **RX: Scope** uses this
mode.

- **Single-channel mode:** up to **5.4 GS/s**, so signals up to 2.7 GS/s (Nyquist) are seen directly.
- **Readback:** the digitizer reports the rate it actually runs at. If it differs from the one
  requested, the scope says so and uses the real one.

### DDC (complex) mode

A **digital down-converter** mixes the input with its own NCO at the centre frequency
and decimates it, returning I and Q. Proteus Studio's **RX: VSA** uses this mode.

- **ADC clock:** 2.25 GS/s (dual-channel mode).
- **Decimation:** ÷16, giving an IQ rate of **140.6 MS/s**. Signals up to about 125 MHz wide can be
  analysed.
- **Data:** I and Q come back interleaved as offset-binary words, mid-scale 16384.
- **Clock source:** the DDC is clocked from the AWG, so TX and RX stay locked together.

## How Proteus Studio pairs them

| View | TX mode | RX mode | For |
|---|---|---|---|
| **Direct · AFG + Scope** | Direct | Real samples | Standard waveforms set by frequency |
| **IQ · VSG + VSA** | DUC | DDC | Modulated signals at a carrier |

The two RX modes share the one digitizer, so only one of the scope and the VSA runs at a
time. A TX channel is in one mode at a time: playing from the other view switches it, and
the **Instrument now** strip shows which mode each channel is in.

## Talking to the instrument

| Transport | How |
|---|---|
| **LAN** | SCPI over a TCP socket, port 5025. Every setting command is followed by `*OPC?` so errors surface at once. |
| **DLL** | Tabor's driver DLL, for instruments in a PXIe chassis |
| **Simulation** | No hardware. TX channel N is looped back to RX channel N, including the DUC → DDC path |

Errors are read from the instrument's queue with `:SYST:ERR?`. Proteus Studio clears the
queue before a download and checks after each command, so a refusal names the command
that caused it. See [Troubleshooting](Troubleshooting.md).
