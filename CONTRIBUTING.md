# Contributing (for application engineers)

## Adding a feature

1. **Find the commands.** Search `docs/scpi_map.csv`, or run `CMD.search("NCO")` in Python.
2. **Add API methods** in `instrument.py`, or in a new module for a large area such as `digitizer.py`.
   Use the WDS key (`self.inst.run("NCO_CARRIER_FREQUENCY1", f)`), not a raw SCPI string, so the mapping stays in one place.
3. **Add a test** in `tests/` that runs against the simulator. Extend `SimulatedTransport` if you need a smarter fake.
4. **Optionally add a GUI panel:** a new file in `gui/panels/` that defines `TITLE`, `ORDER` and `Panel(QWidget)`.
   `channel.py` is a good template. Panels must only call the API, never the transport.
5. Run `ruff check . && pytest`, then open a pull request.

## Rules

- Never modify or redistribute `TEPAdmin.dll`. It is installed by the official driver.
- Keep hardware-only code behind the transport layer, so everything runs with `"sim"`.
- If you confirm on real hardware that a command or key from WDS is wrong, fix it in
  `commands/wds_commands.json` and note it in `docs/WDS_NOTES.md`.
