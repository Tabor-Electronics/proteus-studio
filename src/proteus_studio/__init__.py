"""proteus_studio — open Python replacement for the Wave Design Studio GUI."""
from .commands import CMD
from .instrument import Channel, Proteus

__version__ = "0.1.0"
__all__ = ["CMD", "Channel", "Proteus"]
