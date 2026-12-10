# Proteus Studio wiki

## The instrument

The Tabor **Proteus** is an arbitrary waveform generator. Its **AWT** (arbitrary waveform
transceiver) models add a digitizer, so one instrument both transmits and receives:

- **TX: the DACs.** Each channel plays waveforms from its own memory, up to 9 GS/s, in one of
  two modes:
  - **Direct:** the samples are played as written.
  - **DUC:** complex IQ, at up to 2.5 GS/s, is interpolated and moved to a centre frequency by an NCO.
- **RX: the ADC.** A 12-bit digitizer, also with two modes:
  - **Real samples:** up to 5.4 GS/s.
  - **DDC:** a down-converter returns IQ around a centre frequency, at 140.6 MS/s.

[The Proteus instrument](The-Proteus-instrument.md) explains the DACs, the ADC and their
operating modes in full. Read it first.

## The software

Proteus Studio controls the Proteus from Python. It **generates** signals on the TX channels
and **analyses** them on the RX channels, with an AI assistant that can do both from plain
English.

## Two ways to make a signal

The instrument has two independent signal paths, and Proteus Studio keeps them as two
paired views:

```mermaid
flowchart LR
    subgraph Direct["Direct view"]
        AFG["TX: AFG<br/>every sample built in Python<br/>played directly, up to 9 GS/s"] --> CH1(("TX channel"))
        CH1 --> SCOPE["RX: Scope<br/>real samples, up to 5.4 GS/s<br/>time trace + FFT"]
    end
    subgraph IQ["IQ view"]
        VSG["TX: VSG<br/>complex baseband IQ<br/>≤ 2.5 GS/s, interpolated"] --> DUC["DUC + NCO<br/>up-converts to the<br/>centre frequency"] --> CH2(("TX channel"))
        CH2 --> DDC["DDC<br/>down-converts,<br/>140.6 MS/s IQ"] --> VSA["RX: VSA<br/>spectrum, I/Q,<br/>constellation, quality"]
    end
```

| You want… | Use | Page |
|---|---|---|
| A sine, square, triangle, ramp… at a frequency | **Direct · AFG + Scope** | [Direct: AFG and Scope](Direct-AFG-and-Scope.md) |
| A modulated signal (QPSK…128QAM, AM/FM/PM, pulses, chirps) at a carrier | **IQ · VSG + VSA** | [IQ: VSG and VSA](IQ-VSG-and-VSA.md) |
| Noise, IQ imbalance, carrier leakage… added to a signal | either view | [Impairments](Impairments.md) |
| To describe what you want in words | the **Ask AI** bar | [AI assistant](AI-assistant.md) |

## Pages

1. [The Proteus instrument](The-Proteus-instrument.md): the DACs, the ADC and their operating modes
2. [Getting started](Getting-started.md): install, run, connect, first signal
3. [The window](The-window.md): views, Instrument now strip, layouts, Hide TX, Tools
4. [Direct: AFG and Scope](Direct-AFG-and-Scope.md): build a waveform by frequency, see it on the scope
5. [IQ: VSG and VSA](IQ-VSG-and-VSA.md): modulated signals through the DUC, measured through the DDC
6. [Impairments](Impairments.md): add noise and IQ errors, read them back on the VSA
7. [AI assistant](AI-assistant.md): what the AI can do, and how the tabs follow it
8. [Measurements reference](Measurements.md): every number the VSA and scope report, and what it means
9. [Hardware notes and troubleshooting](Troubleshooting.md): instrument errors, timeouts and model differences

The [README](../../README.md) covers installation in more detail, and
the [proteus-driver documentation](https://tabor-electronics.github.io/proteus-driver/) covers
the instrument API and lists what has been checked on hardware.
