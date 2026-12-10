# CLAUDE.md — guidance for AI coding assistants on proteus-studio

This repo is an open Python replacement for Tabor's Wave Design Studio (WDS) GUI for the
Proteus AWG. Instrument I/O goes through the unchanged `TEPAdmin.dll`, or over LAN.

## Layout
The instrument code lives in the separate **proteus-driver** repo (import `proteus_driver`):
transports, the WDS command table, `instrument.py`, direct and IQ playback (`afg.py`, `rf.py`),
capture (`digitizer.py`), signal building and analysis (`modulation.py`, `pulse.py`, `analog.py`,
`signals.py`, `impairments.py`, `vsa.py`), and the hardware notes. Driver features, fixes and their
tests go there. This repo is the application:

- `src/proteus_studio/gui/panels/`: one file per GUI tab, discovered automatically. Titles start with `TX:` (generation) or `RX:` (analysis).
- `src/proteus_studio/gui/`: the window (`app.py`, paired Direct/IQ views), theme, AI bar, dialogs, thread helpers.
- `src/proteus_studio/ai/`: the in-app assistant (Claude or Gemini, tool-calling over the driver API).
- `src/proteus_studio/tx_state.py`: what the TX tabs or the AI last played, and the listeners the tabs use to follow the AI. Application state, so it is here, not in the driver.
- `src/proteus_studio/__init__.py`: keeps old `proteus_studio.<module>` import paths working by pointing them at the `proteus_driver` modules (one release only).

## Adding a feature
1. If it needs new instrument behaviour, add it to proteus-driver first (with simulator tests there), following that repo's CLAUDE.md.
2. Add or extend a panel in `gui/panels/` (`TITLE`, `ORDER`, `Panel(QWidget)`) that calls only the driver API. Long instrument calls run off the GUI thread (see `gui/threads.py`).
3. If the AI assistant should use the feature, add a tool in `ai/assistant.py`.
4. Run `ruff check . && pytest`. Both must pass.

## Rules
- Never commit WDS source code, binaries, or references to WDS internals (class, method or file names). Describe behaviour in terms of SCPI.
- Never modify or redistribute `TEPAdmin.dll`.
- Everything must run with `Proteus.connect("sim")`. Tests never need hardware or network.
- Record hardware-verified facts and WDS quirks in proteus-driver's `docs/wds-notes.md`.
