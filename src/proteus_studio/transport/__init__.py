from .base import ScpiError, ScpiResult, Transport
from .simulated import SimulatedTransport


def make_transport(kind: str = "sim", **kw) -> Transport:
    """Factory used by the GUI and scripts: kind in {'sim', 'dll', 'lan'}."""
    if kind == "sim":
        return SimulatedTransport(**kw)
    if kind == "dll":
        from .tep_admin import TepAdminTransport
        return TepAdminTransport(**kw)
    if kind == "lan":
        from .lan import LanTransport
        return LanTransport(**kw)
    raise ValueError(f"unknown transport {kind!r}")


__all__ = ["ScpiError", "ScpiResult", "SimulatedTransport", "Transport", "make_transport"]
