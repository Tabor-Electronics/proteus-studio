"""Transport over Tabor's TEPAdmin.dll (unchanged), via pythonnet.

This is the same path Wave Design Studio uses, through these members of
TaborElec.Proteus.CLI.Admin:

    CProteusAdmin(.ctor, Open, Close, GetSlotIds, GetSlotInfo,
                  OpenInstrument, CloseInstrument, Dispose)
    IProteusInstrument(SendScpi, SendScpiEx, WriteBinaryData,
                       ReadBinaryData, InstrId, IsOpen, LogVerboseLevel)
    ScpiCmdResult(ErrCode, RespStr)
    TepSlotInfo(GetFwVerStr, IsDummySlot)

The DLL is installed by te_proteus_driver_*.exe into C:\\Windows\\System32.

Signatures used:
    ScpiCmdResult SendScpi(string)
    ScpiCmdResult WriteBinaryData(string prefix, byte[] inDat)
    ScpiCmdResult ReadBinaryData(string prefix, byte[] outDat)
    IProteusInstrument OpenInstrument(uint slotId, bool resetSysHotFlag)
    string CProteusAdmin.GetErrDescription(int errCode)
"""
from __future__ import annotations

import logging
import os

from .base import ScpiError, ScpiResult, Transport

log = logging.getLogger(__name__)

DEFAULT_DLL = r"C:\Windows\System32\TEPAdmin.dll"


def _load_admin_types(dll_path: str = DEFAULT_DLL):
    import clr  # pythonnet

    if not os.path.exists(dll_path):
        raise FileNotFoundError(
            f"{dll_path} not found - install the Proteus driver (te_proteus_driver_*.exe)"
        )
    clr.AddReference(dll_path)
    from TaborElec.Proteus.CLI.Admin import CProteusAdmin  # type: ignore

    return CProteusAdmin


class TepAdminTransport(Transport):
    def __init__(self, slot_id: int | None = None, dll_path: str = DEFAULT_DLL,
                 log_level: int = 0, reset_hot: bool = False):
        self.slot_id = slot_id
        self._rx_bufs: dict[int, object] = {}
        self.reset_hot = reset_hot
        self.dll_path = dll_path
        self.log_level = log_level
        self._admin = None
        self._inst = None

    # -- discovery ---------------------------------------------------------
    def list_slots(self) -> list[dict]:
        """Return [{slot, fw, dummy}] for every Proteus module the DLL sees."""
        self._ensure_admin()
        slots = []
        for sid in self._admin.GetSlotIds():
            info = self._admin.GetSlotInfo(sid)
            if info is None:
                continue
            slots.append({
                "slot": int(sid),
                "model": str(info.ModelName),
                "serial": str(info.SerialNumber),
                "fw": str(info.GetFwVerStr()),
                "dummy": bool(info.IsDummySlot),
            })
        return slots

    # -- Transport API -----------------------------------------------------
    def open(self) -> None:
        self._ensure_admin()
        if self.slot_id is None:
            real = [s for s in self.list_slots() if not s["dummy"]]
            if not real:
                raise ConnectionError("No Proteus modules found via TEPAdmin.dll")
            self.slot_id = real[0]["slot"]
        # OpenInstrument(slotId, resetSysHotFlag) - WDS passes False
        self._inst = self._admin.OpenInstrument(self.slot_id, self.reset_hot)
        if self._inst is None:
            raise ConnectionError(f"OpenInstrument({self.slot_id}) failed")
        if self.log_level:
            from TaborElec.Proteus.CLI import LogLevel  # type: ignore
            self._inst.LogVerboseLevel = LogLevel(self.log_level)
        self.description = f"TEPAdmin slot {self.slot_id}"
        log.info("Opened %s", self.description)

    def close(self) -> None:
        if self._inst is not None:
            self._admin.CloseInstrument(self._inst.InstrId)
            self._inst = None
        if self._admin is not None:
            self._admin.Close()
            self._admin = None

    @property
    def is_open(self) -> bool:
        return self._inst is not None and bool(self._inst.IsOpen)

    def send_scpi(self, cmd: str) -> ScpiResult:
        res = self._inst.SendScpi(cmd)
        out = ScpiResult(str(res.RespStr).strip(), int(res.ErrCode))
        log.debug("%s -> %r (err %d)", cmd, out.response, out.err_code)
        if not out.ok:
            raise ScpiError(f"{cmd!r} failed: {self._err(out.err_code)}")
        return out

    def write_binary(self, header: str, data: bytes) -> ScpiResult:
        from System import Array, Byte  # type: ignore

        buf = Array[Byte](bytearray(data))
        res = self._inst.WriteBinaryData(header, buf)
        out = ScpiResult(str(res.RespStr).strip(), int(res.ErrCode))
        if not out.ok:
            raise ScpiError(f"binary write {header!r} failed: {self._err(out.err_code)}")
        return out

    def read_binary(self, cmd: str, num_bytes: int) -> bytes:
        from System import Array, Byte  # type: ignore

        # Reuse one .NET buffer per size: repeated scope captures don't reallocate.
        buf = self._rx_bufs.get(num_bytes)
        if buf is None:
            buf = self._rx_bufs[num_bytes] = Array.CreateInstance(Byte, num_bytes)
        res = self._inst.ReadBinaryData(cmd, buf)
        if int(res.ErrCode) != 0:
            raise ScpiError(f"binary read {cmd!r} failed: {self._err(int(res.ErrCode))}")
        return _net_bytes(buf, num_bytes)

    # -- helpers -------------------------------------------------------------
    def _err(self, code: int) -> str:
        try:
            return f"{self._admin.GetErrDescription(code)} (ErrCode {code})"
        except Exception:  # noqa: BLE001 - description is best-effort
            return f"ErrCode {code}"

    def _ensure_admin(self):
        if self._admin is not None:
            return
        CProteusAdmin = _load_admin_types(self.dll_path)

        def _on_log(sender, e):  # forward driver log messages to Python logging
            log.debug("TEPAdmin: %s", e.Message)

        self._admin = CProteusAdmin(_on_log)
        rc = self._admin.Open()  # WDS treats any non-zero return as failure
        if rc != 0:
            raise ConnectionError(f"CProteusAdmin.Open() returned {rc}")


def _net_bytes(buf, n: int) -> bytes:
    """Copy a .NET byte[] to Python bytes in one memory copy.

    bytes(buf) walks the array element by element through pythonnet, which is
    far too slow for continuous scope captures. Pinning the array and copying
    its memory directly is fast; fall back to bytes(buf) if that is unavailable.
    """
    try:
        import ctypes

        from System.Runtime.InteropServices import GCHandle, GCHandleType  # type: ignore

        h = GCHandle.Alloc(buf, GCHandleType.Pinned)
        try:
            return ctypes.string_at(h.AddrOfPinnedObject().ToInt64(), n)
        finally:
            h.Free()
    except Exception:  # noqa: BLE001 - correctness over speed
        return bytes(buf)
