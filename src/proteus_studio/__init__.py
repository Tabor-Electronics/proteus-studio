"""proteus_studio — open Python replacement for the Wave Design Studio GUI.

The instrument code (connection, SCPI, playback, capture, signal building and analysis)
lives in the proteus-driver package, shared with gr-proteus and other tools:

    from proteus_driver import Proteus
    from proteus_driver.rf import VSG

For one release the old paths still import, so existing scripts keep working:
``proteus_studio.rf`` *is* ``proteus_driver.rf`` (the same module object). New code
should import from proteus_driver.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

from proteus_driver import CMD, Channel, Proteus

__version__ = "0.2.0"
__all__ = ["CMD", "Channel", "Proteus"]

#: modules that moved to proteus_driver (sub-modules such as transport.lan follow)
MOVED = ("analog", "afg", "commands", "digitizer", "generated", "impairments", "instrument",
         "modulation", "pulse", "rf", "signals", "standard_waves", "transport", "vsa", "waveplan")


class _MovedToDriver(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Resolves proteus_studio.<moved>[.sub] to the proteus_driver module of the same name."""

    def find_spec(self, name, path=None, target=None):
        parts = name.split(".")
        if len(parts) >= 2 and parts[0] == __name__ and parts[1] in MOVED:
            return importlib.util.spec_from_loader(name, self)
        return None

    def create_module(self, spec):
        mod = importlib.import_module("proteus_driver" + spec.name[len(__name__):])
        mod.__dict__.setdefault("_real_spec", (mod.__spec__, mod.__loader__))
        return mod

    def exec_module(self, module):
        # Already imported as proteus_driver.<name>. The import system has just stamped our
        # alias spec onto it; put the real one back so its own relative imports keep working.
        module.__spec__, module.__loader__ = module.__dict__.pop("_real_spec")

if not any(isinstance(f, _MovedToDriver) for f in sys.meta_path):
    sys.meta_path.insert(0, _MovedToDriver())
