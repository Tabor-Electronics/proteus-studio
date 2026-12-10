# CLAUDE.md — guidance for AI coding assistants on proteus-studio

This repo is an open Python replacement for Tabor's Wave Design Studio (WDS) GUI for the
Proteus AWG. Instrument I/O goes through the unchanged `TEPAdmin.dll`, or over LAN.

## Layout
- `src/proteus_studio/transport/`: `dll` (TEPAdmin via pythonnet), `lan` (PyVISA socket), `sim` (simulator). Only this layer talks to hardware.
- `src/proteus_studio/commands/wds_commands.json`: the 989 WDS command keys mapped to SCPI.
- `src/proteus_studio/generated.py`: AUTO-GENERATED (`python tools/gen_api.py`). Never edit it by hand.
- `src/proteus_studio/instrument.py`: the hand-written high-level API (`Proteus`, `Channel`).
- `src/proteus_studio/analog.py`, `signals.py`: analog IQ signals (tone, two-tone, AM, FM, PM) with their analysis, and `build_signal()`, the one entry point for every TX: VSG signal (used by the GUI and the AI tools).
- `src/proteus_studio/modulation.py`, `pulse.py`, `vsa.py`: pure-numpy signal generation and analysis behind TX: VSG and RX: VSA (no instrument needed; tested in `tests/test_rf.py`).
- `src/proteus_studio/rf.py`: DUC (VSG) and DDC (IQReceiver) instrument paths, using the proven DUC/DDC SCPI sequence.
- `src/proteus_studio/digitizer.py`: RX capture (AWT digitizer) used by the RX: Scope tab. Uses hardware-verified SCPI directly, see `docs/WDS_NOTES.md`.
- `src/proteus_studio/standard_waves.py`: waveform math ported bit-exact from WDS.
- `src/proteus_studio/ai/`: the in-app Claude assistant (tool-calling over the API).
- `src/proteus_studio/gui/panels/`: one file per GUI tab, discovered automatically. Titles start with `TX:` (generation) or `RX:` (analysis).
- `tests/reference/`: simple per-sample reference implementations, used as test oracles.

## How to port a WDS feature
1. Find the WDS keys for the feature in `docs/scpi_map.csv` (or `CMD.search(...)`) and work out the order they are sent in, plus any value scaling. Tabor developers: see `docs/internal/` (not in the public repo).
2. Implement it in `instrument.py` (or a new module) with `self.inst.run("KEY", ...)`. Use WDS keys, never raw SCPI strings.
3. If WDS computes data (waveforms, tables), port it vectorized with NumPy. Then add a simple per-sample reference implementation to `tests/reference/` and a test that asserts the two outputs are bit-exact.
4. Add a simulator test asserting the exact SCPI sequence (`p.t.history`).
5. Optionally add a panel in `gui/panels/` (`TITLE`, `ORDER`, `Panel(QWidget)`) that calls only the API.
6. If the AI assistant should use the feature, add a tool in `ai/assistant.py`.
7. Run `ruff check . && pytest`. Both must pass.

## Rules
- Never commit WDS source code, binaries, or references to WDS internals (class, method or file names). Describe behaviour in terms of SCPI.
- Never modify or redistribute `TEPAdmin.dll`.
- Everything must run with `Proteus.connect("sim")`. Tests never need hardware or network.
- Record hardware-verified facts and WDS quirks in `docs/WDS_NOTES.md`.
