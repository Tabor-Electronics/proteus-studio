"""LAN transport (raw SCPI socket via PyVISA).

Uses VISA resource strings of the form 'TCPIP0::<ip>::<port>::SOCKET', as WDS
does, so desktop/benchtop units are reachable without the DLL.
"""
from __future__ import annotations

from .base import ScpiError, ScpiResult, Transport


class LanTransport(Transport):
    def __init__(self, host: str, port: int = 5025, timeout_ms: int = 10_000):
        self.host, self.port, self.timeout_ms = host, port, timeout_ms
        self._res = None
        self.description = f"TCPIP0::{host}::{port}::SOCKET"

    def open(self) -> None:
        import pyvisa

        rm = pyvisa.ResourceManager()
        self._res = rm.open_resource(self.description)
        self._res.timeout = self.timeout_ms
        self._res.read_termination = "\n"
        self._res.write_termination = "\n"

    def close(self) -> None:
        if self._res is not None:
            self._res.close()
            self._res = None

    @property
    def is_open(self) -> bool:
        return self._res is not None

    def send_scpi(self, cmd: str) -> ScpiResult:
        # Same approach as WDS: append ;*OPC? to sets so every
        # command gets a reply and errors surface immediately.
        if cmd.strip().endswith("?"):
            return ScpiResult(self._res.query(cmd).strip())
        resp = self._res.query(f"{cmd};*OPC?").strip()
        if resp != "1":
            raise ScpiError(f"{cmd!r} -> {resp!r}")
        return ScpiResult(resp)

    def write_binary(self, header: str, data: bytes) -> ScpiResult:
        # header like ':TRAC:DATA 0,#' -> pyvisa adds the #<n><len> block itself
        self._res.write_binary_values(header.rstrip("#"), data, datatype="B")
        return self.send_scpi("*OPC?")

    def read_binary(self, cmd: str, num_bytes: int) -> bytes:
        return bytes(self._res.query_binary_values(cmd, datatype="B", container=bytes))
