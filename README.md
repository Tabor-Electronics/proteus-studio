# Proteus Studio

An open Python replacement for the Wave Design Studio (WDS) GUI, for the Tabor Proteus AWG family.
It drives the instrument through the **unchanged** Tabor `TEPAdmin.dll` (the same path WDS uses) or over LAN.

```
AI assistant                ai/                 plain English -> instrument setup (Claude or Gemini)
GUI panels (PySide6)        gui/panels/*.py     <- add a file = add a feature
High-level API              instrument.py       Proteus, Channel, play_standard(), ...
RX capture (AWT models)     digitizer.py        Digitizer.acquire(), software trigger, FFT
Full command API            generated.py        p.cmd.<subsystem>.<method>() for all 989 WDS commands
Waveform math               standard_waves.py   NumPy waveforms matching WDS sample-for-sample
WDS command table           commands/           989 keys extracted from WDS
Transport                   transport/          dll | lan | sim
```

## Install

Choose **one** of the two options below. Both install the same package; the only
difference is how the Python environment is created. Run the commands from the
project folder (the one containing `pyproject.toml`).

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
pip install -e ".[dll,lan,gui,dev]"
```

Next time, you only need:

```bat
conda activate proteus-studio
cd %USERPROFILE%\PycharmProjects\proteus-studio
```

### Option B: Standalone Python (venv)

Requires Python 3.10 or newer from python.org. In **Command Prompt**:

```bat
cd %USERPROFILE%\PycharmProjects\proteus-studio
python -m venv .venv
.venv\Scripts\activate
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
`proteus-studio` opens the GUI (choose **sim**, then **Connect**).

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
| `sim` | leave empty | Trying the software with no hardware |
| `dll` | PXI slot number, or empty for the first one found | A Proteus through Tabor's driver (`TEPAdmin.dll`) |
| `lan` | the instrument's IP address, e.g. `192.168.1.50` | A Proteus on the network |

Tabs follow the transceiver naming: **TX** tabs generate (AWG outputs), **RX**
tabs analyse (digitizer inputs, AWT models).

| Tab | What it does |
|---|---|
| **TX: Quick Start** | Generate a standard waveform on a TX channel |
| **TX: Channel** | Sample clock, amplitude, offset and output on/off for a TX channel |
| **RX: Scope** | Live display of an RX channel: time trace, FFT, cursors |
| **AI assistant** | Describe a setup in plain English (Claude or Gemini) |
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

If Connect shows an error: for `dll`, check that the Proteus driver is
installed and close WDS if it is connected to the same instrument; for
`lan`, check the IP address and that you can ping the instrument.

## Scripting

```python
from proteus_studio import Proteus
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

In the **AI assistant** tab, choose **Auto**, **Claude** or **Gemini**. Auto uses
Claude when its key is set, otherwise Gemini. Both get the same tools and log
the exact SCPI they sent. Change models with `PROTEUS_AI_MODEL` (Claude, default
`claude-sonnet-4-5`) or `PROTEUS_GEMINI_MODEL` (Gemini, default `gemini-2.5-flash`).

```python
from proteus_studio.ai import Assistant
a = Assistant(p, provider="gemini")           # "claude", "gemini" or "auto"; dry_run=True plans on the simulator
print(a.ask("4 cycles of a 25% square on CH2 at 0.4 Vpp, output on"))
print(a.log)                                  # exact SCPI sent - paste into a script
```

Contributing with an AI coding assistant: see `CLAUDE.md`.

GUI: `proteus-studio` (or `python -m proteus_studio.gui.app`).
Tests (no hardware needed): `pytest`.

See `docs/WDS_NOTES.md` for WDS compatibility notes and what still needs to be verified,
and `docs/scpi_map.csv` for every GUI action mapped to its SCPI command.
