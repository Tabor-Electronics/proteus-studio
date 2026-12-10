# Contributing (for application engineers)

## Adding a feature

Instrument code (SCPI, playback, capture, signal maths) lives in
[proteus-driver](https://github.com/Tabor-Electronics/proteus-driver); add it there first, with
its tests, then use it from here.

1. **Add a GUI panel or extend one:** a file in `gui/panels/` that defines `TITLE`, `ORDER` and
   `Panel(QWidget)`. `channel.py` is a good template. Panels only call the driver API, never a
   transport directly.
2. **Add a test** in `tests/` that runs against the simulator (`Proteus.connect("sim")`).
3. If the AI assistant should use the feature, add a tool in `ai/assistant.py`.
4. Run `ruff check . && pytest`, then open a pull request.

## Rules

- Never modify or redistribute `TEPAdmin.dll`. It is installed by the official driver.
- Keep hardware-only code behind the transport layer, so everything runs with `"sim"`.
- If you confirm on real hardware that a command or key from WDS is wrong, fix it in
  proteus-driver and note it in its hardware notes.
