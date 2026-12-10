# Proteus Studio

An open Python replacement for the Wave Design Studio (WDS) GUI, for the Tabor Proteus AWG family.
It drives the instrument through the **unchanged** Tabor `TEPAdmin.dll` (the same path WDS uses) or over LAN.

**Documentation:** see the [Proteus Studio wiki](docs/wiki/Home.md), starting with [the instrument](docs/wiki/The-Proteus-instrument.md): its DACs, ADC and operating modes, then each feature and the signal creation and analysis workflow.

**The instrument code lives in [proteus-driver](https://github.com/Tabor-Electronics/proteus-driver)**
([documentation](https://tabor-electronics.github.io/proteus-driver/)): connection, SCPI, direct and IQ
playback, capture, signal building and analysis. Proteus Studio is the GUI and AI assistant on top of
it; [gr-proteus](https://github.com/Tabor-Electronics/gr-proteus) (GNU Radio blocks) uses the same driver.

```
Proteus Studio (this repo)
  AI assistant              ai/                 plain English -> instrument setup (Claude or Gemini)
  GUI panels (PySide6)      gui/panels/*.py     <- add a file = add a feature
  What TX last played       tx_state.py         shared by the tabs and the AI tools

proteus-driver (separate repo, import proteus_driver)
  High-level API            instrument.py       Proteus, Channel, play_standard(), ...
  Direct-mode playback      afg.py, waveplan.py standard waveforms at a requested frequency
  RX capture (AWT models)   digitizer.py        Digitizer.acquire(), software trigger, FFT
  Digital modulation (TX)   modulation.py       QPSK..128QAM presets, RRC/RC/Gaussian filters
  Pulse modulation/analysis pulse.py            pulses with LFM chirp; width, PRI, rise/fall
  Analog IQ signals         analog.py           tone, two-tone, AM, FM, PM; depth, deviation, IMD3
  All TX signals, one call  signals.py          build_signal("AM", iq_rate, mod_freq=5e6, ...)
  Impairments               impairments.py      noise, spur, IQ imbalance, offsets, phase noise
  Vector signal analysis    vsa.py              EVM, MER, freq error, IQ offset/imbalance
  DUC / DDC instrument paths rf.py              VSG.play(), IQReceiver.acquire_iq()
  Full command API          generated.py        p.cmd.<subsystem>.<method>() for all 989 WDS commands
  Waveform math             standard_waves.py   NumPy waveforms matching WDS sample-for-sample
  WDS command table         commands/           989 keys extracted from WDS
  Transport                 transport/          dll | lan | sim
```

Scripts written against older versions (`from proteus_studio.rf import VSG`) still work for
now: those paths point at the proteus_driver modules. New code should import proteus_driver.

## Install

Proteus Studio runs on **proteus-driver**, which has to be installed first.

### Quick install (to use it)

No cloning needed. In an **Anaconda Prompt**:

```bat
conda create -n proteus-studio python=3.12 -y
conda activate proteus-studio
pip install "proteus-driver[dll,lan] @ git+https://github.com/Tabor-Electronics/proteus-driver"
pip install "proteus-studio[dll,lan,gui,ai] @ git+https://github.com/Tabor-Electronics/proteus-studio"
proteus-studio
```

To update later, run the two `pip install` lines again with `--upgrade`.

The packages aren't on PyPI yet, so a plain `pip install proteus-driver` doesn't work yet.
Publishing there (and then on conda-forge) is planned; these commands will get shorter then.

### Development install (to change the code)

Clone both repositories side by side in the same folder (for example `PycharmProjects`):

```bat
cd %USERPROFILE%\PycharmProjects
git clone https://github.com/Tabor-Electronics/proteus-driver.git
git clone https://github.com/Tabor-Electronics/proteus-studio.git
```

Then choose **one** of the two options below. Both install the same packages; the only
difference is how the Python environment is created.

Optional extras (pick what you need inside the quotes):

| Extra | Adds | Needed for |
|---|---|---|
| `dll` | pythonnet | Talking to the Proteus through Tabor's `TEPAdmin.dll` (Windows) |
| `lan` | pyvisa, pyvisa-py | Talking to a Proteus over the network |
| `gui` | PySide6 | The `proteus-studio` desktop window |
| `ai` | anthropic, google-genai | The built-in AI assistant (needs a Claude or Gemini API key) |
| `dev` | pytest, ruff | Running the tests and the linter |

### Option A: Anaconda (recommended)

In **Anaconda Prompt**:

```bat
cd %USERPROFILE%\PycharmProjects\proteus-studio
conda create -n proteus-studio python=3.12 -y
conda activate proteus-studio
pip install -e "..\proteus-driver[dll,lan,dev]"
pip install -e ".[dll,lan,gui,dev]"
```

Next time, you only need:

```bat
conda activate proteus-studio
cd %USERPROFILE%\PycharmProjects\proteus-studio
```

After `git pull` in a cloned repo, nothing needs reinstalling: editable installs (`-e`) run
the code in place. The one exception is a change of version number in `pyproject.toml`: then run
`pip install -e .` in that repo again so pip sees the new version.

### Option B: Standalone Python (venv)

Requires Python 3.10 or newer from python.org. In **Command Prompt**:

```bat
cd %USERPROFILE%\PycharmProjects\proteus-studio
python -m venv .venv
.venv\Scripts\activate
pip install -e "..\proteus-driver[dll,lan,dev]"
pip install -e ".[dll,lan,gui,dev]"
```

Next time, you only need `.venv\Scripts\activate` from the project folder.
On Linux or macOS the activate command is `source .venv/bin/activate`.

### Check the install

These need no hardware:

```bat
pytest
python examples\sine_out.py sim
proteus-studio
```

`pytest` runs the tests, `sine_out.py sim` plays a sine on the simulator, and
`proteus-studio` opens the GUI (choose **Simulation**, then **Connect**).

### Connect to a real Proteus

- **dll** (PXI / desktop via Tabor's driver): install the Proteus driver
  (`te_proteus_driver_*.exe`), which provides `TEPAdmin.dll`, then
  `python examples\sine_out.py dll`
- **lan**: `python examples\sine_out.py lan 192.168.1.50` (use your instrument's IP)

## Using the GUI

Start it from the activated environment:

```bat
conda activate proteus-studio
cd %USERPROFILE%\PycharmProjects\proteus-studio
proteus-studio
```

(With Option B, run `.venv\Scripts\activate` instead of `conda activate`.)

At the top of the window, pick a **Transport**, fill in the box next to it if
needed, then click **Connect**. The instrument's ID appears when connected.

| Transport | Box next to it | Use it for |
|---|---|---|
| `Simulation` | leave empty | Trying the software with no hardware |
| `DLL` | PXI slot number, or empty for the first one found | A Proteus through Tabor's driver (`TEPAdmin.dll`) |
| `LAN` | the instrument's IP address, e.g. `192.168.1.50` | A Proteus on the network |

Don't know the IP? Click **Find on LAN…**. It checks the PC's ARP table, VISA's
instrument list and every address on the local subnet (the whole 169.254.x.x range
when the PC is cabled straight to the instrument), asks each for `*IDN?` on port 5025,
and lists the Proteus units that answer. Double-click one to connect.

The window has two paired views, picked at the top:

- **Direct · AFG + Scope:** waveforms built sample by sample and played directly, checked
  with real samples on the scope.
- **IQ · VSG + VSA:** IQ signals through the up-converter, analysed through the DDC.

**Tools** holds TX: Channel, the AI assistant and the SCPI console. The **Instrument now**
strip under the header shows what each TX channel and the RX side are doing, as set up by
Proteus Studio. **Layout** shows a pair side by side, TX above RX, or one at a time (the
default on screens narrower than 1600 px). **◂ Hide TX** folds the TX side to one line
with a **Play** button, so the RX measurement displays get the whole width; **Show TX ▸**
brings it back.

**Impairments.** TX: AFG and TX: VSG each have one line, *Impairments: none · Edit…*. The AFG can
add noise (SNR over the DAC band) and a spur; the VSG can add noise (SNR in the signal's band),
IQ gain imbalance, quadrature error, carrier leakage, frequency offset and phase noise. Each IQ
impairment shows up in RX: VSA as the matching measurement. The AI can set them too ("add 25 dB
SNR noise and 2 degrees of quadrature error"). When our own VSG played the signal, the VSA uses
the sent symbols to tell I from Q, so the sign of the gain imbalance and quadrature error is right. The **Ask AI** bar sends the current view's
settings with your question; if the AI plays a signal from the other pair, the window
switches to that view and says which channel changed mode.

**TX** panels generate (AWG outputs), **RX** panels analyse (digitizer inputs, AWT models).

| Panel | What it does |
|---|---|
| **TX: AFG** | Function generator: sine, square, triangle, ramp and other standard waveforms, set by frequency or by length and cycles, with a time and FFT preview. Builds every sample and plays it directly (no IQ or NCO), up to 9 GS/s. The sample size follows the model: 8-bit for P908x, 16-bit for the others |
| **TX: Channel** | Sample clock, amplitude, offset and output on/off for a TX channel |
| **TX: VSG** | Digital modulation (QPSK to 128QAM), pulses and analog modulation through the DUC, at a centre frequency. IQ samples run at up to 2.5 GS/s; higher DAC clocks (up to 9 GS/s) come from interpolation |
| **RX: Scope** | Live display of an RX channel: time trace, FFT, cursors |
| **RX: VSA** | Vector signal analyser on the DDC: spectrum, time, constellation, quality metrics |
| **AI assistant** | Describe a setup in plain English (Claude or Gemini). Plain waveforms go through the AFG, modulated signals through the VSG, and that tab updates to show what was played. When the AI finishes, RX: Scope (AFG waveforms) or RX: VSA (IQ signals) copies the TX settings and runs. The **Ask AI** bar at the bottom works from every view |
| **SCPI console** | Type any SCPI command or WDS key and see the reply |

Click **Disconnect** before closing the window or unplugging the instrument.

### RX: Scope

Pick the RX channel, sample rate, record length and input range, then click
**Run** (continuous) or **Single**. Captures run in the background as fast as
the connection allows; the status line shows screens/s and captures/s.

- **Time trace:** x = sample number, y = raw ADC code (0 to 4095).
- **Trigger:** *Free run*, or *Rising/Falling edge* at the trigger level (an ADC
  code). The edge is found in software, so a repeating signal stands still.
- **FFT:** Blackman window, in dBFS (0 dBFS = full-scale sine).
- **Cursors:** two amber vertical cursors (samples) and two pink horizontal
  cursors (ADC codes). Move them with the mouse: drag a cursor (it turns white when
  you can grab it), or double-click in the time plot to bring the nearest vertical
  and horizontal cursor to that point. The panel shows ΔX in samples, Δt, 1/Δt and ΔY.
  Dragging empty plot space pans; the mouse wheel zooms.

- **Defaults:** puts every scope setting, the cursors and the zoom back to the
  defaults (RX channel 1, 5.4 GS/s, 19200 samples, HIGH range, rising-edge trigger at
  code 2048). A running scope restarts with them.

To open just the scope: `proteus-studio --only scope`.

### TX: VSG

Generates IQ through the digital up-converter (DUC) and plays it at a centre
frequency. It has the same four windows as the RX: VSA (spectrum, time,
constellation or frequency in pulse, and a table), showing the generated
waveform analysed exactly as the VSA would. They update as you change settings,
so you can see the expected result before you play it.

- **Output:** TX channel, centre frequency (NCO), DAC clock and interpolation
  (X2/X4/X8). IQ sample rate = DAC clock / interpolation (9 GS/s / 8 = 1.125 GS/s).
- **Digital modulation:** presets QPSK, 8QAM (star), 16QAM, 32QAM (cross),
  64QAM, 128QAM (cross); symbol rate, number of symbols, and the filter applied
  before upload: RRC or RC (roll-off α), Gaussian (BT) or None. The waveform
  loops with no glitch: the symbol count is rounded up so a whole number of IQ
  samples fits, and the filter is applied to the repeating sequence.
- **Pulse:** shape (Rectangular, or Gaussian), pulse width at the 50 % points,
  PRI, rise/fall time (rectangular), optional linear FM chirp, and an offset from
  the centre frequency.
- **Analog:** Tone, Two-tone (spacing), AM (depth, modulating tone), FM (peak
  deviation, tone) and PM (peak deviation, tone), each with an offset from the
  centre frequency. For example AM is I = 1 + m·cos(2π·fm·t), Q = 0, and the NCO
  puts the carrier at the centre frequency. Frequencies are kept exact where the
  segment memory allows, so the signal loops cleanly.
- **Download & play** sends the interleaved I,Q pairs (16-bit) and sets the DUC.

### RX: VSA

Captures through the digital down-converter (DDC) and analyses the complex
baseband in four windows: **spectrum**, **time** (I and Q, or the pulse
envelope), **constellation** (or frequency inside the pulse) and a
**measurement table**. **Copy settings from TX** copies the centre frequency,
modulation, symbol rate and filter from the VSG tab.

- **Digital demod** works blind (no knowledge of the data sent): matched filter,
  symbol timing, carrier frequency and phase recovery. Measurements: EVM rms and
  peak, MER, magnitude and phase error, frequency error, IQ origin offset, IQ gain
  imbalance, quadrature error. EVM is referenced to the average constellation power.
- **Analog demod:** pick AM, FM, PM, Tone or Two-tone. Measures carrier offset
  and power plus AM depth and rate, FM deviation, rate and modulation index, PM
  deviation and rate, SFDR (tone), or tone spacing, levels and IMD3 (two-tone).
  The time windows zoom to a few modulation cycles.
- **Pulse:** shape (flat-top or bell), pulses found, pulse width, PRI/PRF, duty cycle, rise and fall time,
  overshoot, droop, pulse-top power, on/off ratio, carrier offset, chirp rate and
  bandwidth.
- **IQ sample rate** = ADC clock / DDC decimation. The decimation is read from
  the instrument (`:DIG:DDC:DEC?`); if it can't be read, 16 is assumed and the
  panel says "(assumed)".
- The capture must hold at least about 60 symbols; use a longer record for low
  symbol rates.
- **RX bandwidth:** the DDC delivers about 140 MHz of IQ (2.25 GS/s ÷ 16), so the
  VSA can measure signals up to about 125 MHz wide: up to ~90 MS/s with roll-off
  0.35. The VSG can generate much wider signals; for those the VSA says the signal
  is too wide instead of showing meaningless numbers.

If Connect shows an error: for `dll`, check that the Proteus driver is
installed and close WDS if it is connected to the same instrument; for
`lan`, check the IP address and that you can ping the instrument.

## Scripting

Scripts use proteus-driver directly; see its
[documentation](https://tabor-electronics.github.io/proteus-driver/) for the full API.

```python
from proteus_driver import Proteus
import numpy as np

with Proteus.connect("dll") as p:            # "lan", host="192.168.1.20"  |  "sim"
    print(p.idn)
    ch = p.channel(1)
    ch.sample_rate = 1e9
    ch.download_segment(1, np.sin(np.linspace(0, 2*np.pi, 1024, endpoint=False)))
    ch.play_segment(1)
    ch.output = True
    p.run("TRIGGER_LEVEL", 0.3)              # any WDS key works
    p.cmd.trigger.set_level(0.3)             # ...or the generated, autocompleting API
    p.channel(2).play_standard("square", 4096, cycles=4, duty=25)
```

### AI assistant (Claude or Gemini)

Install the `ai` extra, then set **one** API key and restart Anaconda Prompt:

```bat
pip install -e ".[ai]"
setx GEMINI_API_KEY "your-key"          :: Gemini (free key from Google AI Studio)
setx ANTHROPIC_API_KEY "your-key"       :: or Claude (console.anthropic.com)
```

The assistant can generate RF signals itself: it tunes the DUC's NCO to the
centre frequency and plays the right IQ (AM, FM, PM, tones, QPSK to 128QAM,
pulses), then can check the result on an RX channel with the VSA analysis. Try
"AM at 2 GHz, 60% depth, 5 MHz tone, and measure it".

In the **AI assistant** tab, choose **Auto**, **Claude** or **Gemini**. Auto uses
Claude when its key is set, otherwise Gemini. Both get the same tools and log
the exact SCPI they sent. Change models with `PROTEUS_AI_MODEL` (Claude, default
`claude-sonnet-4-5`) or `PROTEUS_GEMINI_MODEL` (Gemini, default `gemini-3.5-flash-lite`).

```python
from proteus_studio.ai import Assistant
a = Assistant(p, provider="gemini")           # "claude", "gemini" or "auto"; dry_run=True plans on the simulator
print(a.ask("4 cycles of a 25% square on CH2 at 0.4 Vpp, output on"))
print(a.log)                                  # exact SCPI sent - paste into a script
```

Contributing with an AI coding assistant: see `CLAUDE.md`.

GUI: `proteus-studio` (or `python -m proteus_studio.gui.app`).
Tests (no hardware needed): `pytest`.

Hardware notes (what has been confirmed on a real Proteus and what still needs checking) and
the SCPI map of every WDS command are in
[proteus-driver](https://github.com/Tabor-Electronics/proteus-driver).
