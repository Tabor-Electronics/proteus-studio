"""Find Proteus units on the LAN.

Three sources, merged:
  1. the ARP table (machines this PC has recently talked to),
  2. every address on each local subnet (a /24 around this PC; the whole
     169.254.x.x link-local range when the PC is directly cabled to an instrument),
  3. VISA resources the installed VISA library already knows about.

Each candidate gets a short TCP connect to the SCPI port (5025) and a `*IDN?`.
Only replies that look like a Tabor Proteus are returned. Standard library only;
psutil and pyvisa are used if present.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

SCPI_PORT = 5025
LINK_LOCAL = ipaddress.ip_network("169.254.0.0/16")


@dataclass
class Found:
    host: str
    port: int
    idn: str

    @property
    def model(self) -> str:
        parts = [p.strip() for p in self.idn.split(",")]
        return parts[1] if len(parts) > 1 else self.idn

    @property
    def serial(self) -> str:
        parts = [p.strip() for p in self.idn.split(",")]
        return parts[2] if len(parts) > 2 else ""

    def label(self) -> str:
        sn = f"  SN {self.serial}" if self.serial else ""
        return f"{self.model}{sn}  —  {self.host}"


def is_proteus(idn: str) -> bool:
    s = idn.upper()
    return "TABOR" in s or "PROTEUS" in s or bool(re.search(r",\s*P[29]\d{3}", s))


# ---------------------------------------------------------------- candidates
def local_interfaces() -> list[ipaddress.IPv4Interface]:
    """IPv4 address + netmask of each active adapter (loopback excluded)."""
    out: list[ipaddress.IPv4Interface] = []
    try:
        import psutil  # in Anaconda by default

        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET and a.netmask and not a.address.startswith("127."):
                    out.append(ipaddress.IPv4Interface(f"{a.address}/{a.netmask}"))
    except Exception:  # noqa: BLE001 - fall back to a /24 guess
        try:
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                if not ip.startswith("127."):
                    out.append(ipaddress.IPv4Interface(f"{ip}/24"))
        except OSError:
            pass
    return out


def scan_hosts(iface: ipaddress.IPv4Interface, deep_link_local: bool = True) -> list[str]:
    """Addresses worth probing on one adapter's subnet."""
    if iface.ip in LINK_LOCAL:
        net = LINK_LOCAL if deep_link_local else ipaddress.ip_network(f"{iface.ip}/24", strict=False)
    elif iface.network.prefixlen >= 22:
        net = iface.network
    else:                                   # big corporate subnet: just our /24
        net = ipaddress.ip_network(f"{iface.ip}/24", strict=False)
    return [str(h) for h in net.hosts() if h != iface.ip]


def arp_neighbours() -> list[str]:
    """IPv4 addresses in the OS ARP/neighbour table."""
    cmd = ["arp", "-a"]
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW
        txt = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False,
                             creationflags=flags).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    ips = re.findall(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b", txt)
    keep = []
    for ip in ips:
        a = ipaddress.ip_address(ip)
        if not (a.is_multicast or a.is_loopback or ip.endswith(".255") or ip.startswith("0.")):
            keep.append(ip)
    return list(dict.fromkeys(keep))


def visa_hosts() -> list[tuple[str, int]]:
    """TCPIP resources the VISA library already lists (NI-VISA can include LXI finds)."""
    try:
        import pyvisa

        rm = pyvisa.ResourceManager()
        res = rm.list_resources("TCPIP?*")
    except Exception:  # noqa: BLE001 - no VISA installed, or nothing listed
        return []
    out = []
    for r in res:
        m = re.match(r"TCPIP\d*::([^:]+)::(?:(\d+)::SOCKET|.*INSTR)", r, re.IGNORECASE)
        if m:
            out.append((m.group(1), int(m.group(2) or SCPI_PORT)))
    return out


# --------------------------------------------------------------------- probe
def probe(host: str, port: int = SCPI_PORT, timeout: float = 0.35) -> str | None:
    """Return the *IDN? reply if something answers SCPI at host:port, else None."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(1.5)
            s.sendall(b"*IDN?\n")
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < 512:
                chunk = s.recv(256)
                if not chunk:
                    break
                buf += chunk
            return buf.decode(errors="replace").strip() or None
    except OSError:
        return None


def scan(progress: Callable[[int, int], None] | None = None,
         stop: threading.Event | None = None,
         port: int = SCPI_PORT,
         deep_link_local: bool = True,
         extra: Iterable[str] = (),
         on_found: Callable[[Found], None] | None = None,
         workers: int = 800) -> list[Found]:
    """Probe every candidate in parallel; return the Proteus units found (sorted by IP).

    Fast sources (ARP table, VISA list, `extra`) are probed first so a directly cabled
    unit usually shows up within a second, before the subnet sweep finishes.
    """
    first: list[tuple[str, int]] = [(h, port) for h in extra]
    first += [(h, port) for h in arp_neighbours()]
    first += visa_hosts()
    sweep: list[tuple[str, int]] = []
    for iface in local_interfaces():
        sweep += [(h, port) for h in scan_hosts(iface, deep_link_local)]
    todo = list(dict.fromkeys(first + sweep))

    found: dict[str, Found] = {}
    done = 0
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futs = {}
        for hp in todo:
            if stop is not None and stop.is_set():
                break
            futs[pool.submit(probe, hp[0], hp[1])] = hp
        for f in as_completed(futs):
            done += 1
            if stop is not None and stop.is_set():
                break
            idn = f.result()
            host, p = futs[f]
            if idn and is_proteus(idn):
                found[host] = Found(host, p, idn)
                if on_found:
                    on_found(found[host])
            if progress and (done % 256 == 0 or done == len(futs)):
                progress(done, len(futs))
    finally:
        # Drop queued probes at once; the few already connecting finish within ~2 s on their own.
        pool.shutdown(wait=False, cancel_futures=True)
    return sorted(found.values(), key=lambda x: tuple(int(o) for o in x.host.split(".")))
