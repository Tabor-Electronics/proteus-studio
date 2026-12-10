# Direct: AFG and Scope

The direct path builds **every DAC sample in Python** and plays it as it is: no IQ, no NCO,
no up-converter. Use it for periodic waveforms set by frequency.

```mermaid
flowchart LR
    A["Choose shape,<br/>frequency, sample rate"] --> B["Plan: segment length +<br/>whole cycles closest<br/>to the frequency"]
    B --> C["Build samples<br/>(+ impairments)"]
    C --> D["Preview:<br/>waveform + looping FFT"]
    D --> E["Download & play:<br/>direct mode,<br/>interpolation off"]
    E --> F["RX: Scope<br/>Copy settings from TX, Run"]
```

## TX: AFG

### Settings

| Setting | Meaning |
|---|---|
| **TX channel** | Output channel |
| **Sample rate** | DAC clock, 0.1–9 GS/s |
| **DAC resolution** | 16-bit or 8-bit, decided by the instrument model (see below) |
| **Shape** | sine, triangle, square, ramp, sinc, gaussian, exponential, noise |
| **Phase / Duty cycle / Zero crossings / Exponent** | the shape's own parameter, shown when it has one |
| **Set by** | **Frequency** (recommended) or **Length and cycles** |
| **Impairments** | noise and a spur, off by default. See [Impairments](Impairments.md). |

### Setting by frequency

A looping segment of *L* samples holding *c* whole cycles plays at exactly *f = c · fs / L*.
Type the frequency you want and the AFG searches every allowed length (multiples of
64 samples, from 1,024 up to about 1 million) for the whole number of cycles that gets
closest. The readout shows:

```
Desired:  123.456789 MHz
Actual:   123.4567901 MHz
Error:    1.1 Hz  (+0.0091 ppm)
256 cycles in 5,184 samples
```

Round frequencies come out exact (100 MHz at 2.5 GS/s is 64 cycles in 1,600 samples).
Whole cycles mean the loop joins cleanly, with no spur from a broken last cycle.

**Length and cycles** lets you set both yourself; the readout then shows the resulting
frequency and warns if the cycle count isn't whole.

### DAC rules

- Direct mode runs up to **9 GS/s**.
- The sample size depends on the **model**: P908x models take 8-bit samples; the other
  Proteus models, the P9484M included, take **16-bit samples at every rate**.
- **Download & play** puts the channel in direct mode **and switches interpolation off**
  (`:SOUR:INT NONE`). Direct mode alone leaves an earlier X8 from the VSG in place, which
  would play the samples at 1/8 of the rate.
- Every command is checked as it is sent; an error names the command the instrument refused.

### Preview

- **Waveform**: the segment in DAC codes, zoomed to the first 8 cycles when there are more.
- **Spectrum (segment looping)**: the FFT of the segment as it repeats on the instrument, so a
  broken loop or an impairment shows before you download.

## RX: Scope

Real samples straight from the ADC, up to **5.4 GS/s**, with the DDC switched off.

| Setting | Meaning |
|---|---|
| **RX channel** | 1 or 2 |
| **Sample rate** | up to 5.4 GS/s. If the digitizer runs at another rate, the status line says so and the axes use the real one. |
| **Length (samples)** | multiple of 96 |
| **Range** | HIGH, MED, LOW input range |
| **Trigger** | **Free run**, **Rising edge** or **Falling edge** at **Level** (ADC code). A software trigger: the display is lined up on the first crossing, so a periodic signal stands still. |
| **Update rate** | Max, 20, 10, 5, 2 or 1 per second (default 5 /s) |
| **Show FFT** | off by default; adds the spectrum below the time trace |
| **Cursors** | two vertical (samples) and two horizontal (ADC codes). Drag them, or double-click to move the nearest pair there. The readout gives Δt, 1/Δt and ΔY. |

**Copy settings from TX** takes the channel from what TX: AFG last played, a record of
about 5 periods (at least 9,600 samples) and a rising-edge trigger at mid-scale. It warns
when the frequency is above the scope's Nyquist.

**Defaults** puts every setting, the cursors and the zoom back.

## Typical workflow

1. **Direct · AFG + Scope**, set shape, frequency and sample rate. Check the readout and preview.
2. **Download & play**.
3. On the scope: **Copy settings from TX**, then **Run** (or **Single**).
4. Tick **Show FFT** to see the spectrum. At 5.4 GS/s a tone at *f* shows at *f*; the DAC image
   at *fs_DAC − f* folds back too (a 1 GHz tone at 9 GS/s has an image at 8 GHz, seen near
   2.6 GHz).
5. To change it, edit and **Download & play** again, or ask the AI ("make it 1.5 GHz",
   "make it a square").
