import socket
import threading

import pytest

from proteus_studio.transport import discovery as d


def test_is_proteus():
    assert d.is_proteus("Tabor Electronics,P9484M,000002232771,1.240.0")
    assert not d.is_proteus("KEYSIGHT,N9030B,MY123,A.1")


def test_found_label():
    f = d.Found("169.254.37.253", 5025, "Tabor Electronics,P9484M,000002232771,1.240.0")
    assert f.model == "P9484M" and f.serial == "000002232771"
    assert "169.254.37.253" in f.label()


def test_link_local_sweeps_whole_range():
    import ipaddress
    hosts = d.scan_hosts(ipaddress.IPv4Interface("169.254.10.20/16"))
    assert len(hosts) == 65533 and "169.254.37.253" in hosts
    assert len(d.scan_hosts(ipaddress.IPv4Interface("10.0.0.5/8"))) == 253


@pytest.fixture
def fake_proteus():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            with c:
                c.recv(64)
                c.sendall(b"Tabor Electronics,P9484M,123,1.240\n")
    threading.Thread(target=serve, daemon=True).start()
    yield port
    srv.close()


def test_scan_finds_fake_unit(monkeypatch, fake_proteus):
    monkeypatch.setattr(d, "arp_neighbours", list)
    monkeypatch.setattr(d, "visa_hosts", list)
    monkeypatch.setattr(d, "local_interfaces", list)
    seen = []
    res = d.scan(port=fake_proteus, extra=["127.0.0.1"], on_found=seen.append)
    assert [f.host for f in res] == ["127.0.0.1"] and seen and seen[0].model == "P9484M"
