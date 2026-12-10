"""Transport interface.

Every way of talking to a Proteus (TEPAdmin.dll, LAN/VISA socket, simulator)
implements this small interface. Nothing above this layer knows which one is
in use, so GUI panels and scripts work the same online, offline and in tests.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class ScpiError(RuntimeError):
    """Raised when the instrument reports an error for a command."""


@dataclass
class ScpiResult:
    response: str
    err_code: int = 0

    @property
    def ok(self) -> bool:
        return self.err_code == 0


class Transport(ABC):
    """Minimal contract — mirrors IProteusInstrument as used by WDS."""

    #: human-readable description of the connection (slot, IP, ...)
    description: str = ""

    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def send_scpi(self, cmd: str) -> ScpiResult:
        """Send one SCPI line. Queries return their response in ScpiResult.response."""

    @abstractmethod
    def write_binary(self, header: str, data: bytes) -> ScpiResult:
        """Send a SCPI command followed by an IEEE-488.2 binary block,
        e.g. header=':TRAC:DATA 0,#' (WDS key SEGMENT_DATA)."""

    @abstractmethod
    def read_binary(self, cmd: str, num_bytes: int) -> bytes:
        """Issue `cmd` and read back a binary block (digitizer data)."""

    @property
    @abstractmethod
    def is_open(self) -> bool: ...

    # context-manager sugar
    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()
