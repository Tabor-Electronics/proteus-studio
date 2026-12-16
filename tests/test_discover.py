"""Find on LAN: the extra-subnet box."""
import pytest

pytest.importorskip("PySide6")

from proteus_studio.gui.discover_dialog import subnet_hosts


def test_empty_adds_nothing():
    assert subnet_hosts("") == []
    assert subnet_hosts("  ") == []


@pytest.mark.parametrize("text", ["192.168.55.0/24", "192.168.55.66/24", "192.168.55",
                                  "192.168.55.", "192.168.55.*", " 192.168.55 "])
def test_forms_of_a_slash_24(text):
    hosts = subnet_hosts(text)
    assert len(hosts) == 254
    assert hosts[0] == "192.168.55.1" and hosts[-1] == "192.168.55.254"
    assert "192.168.55.66" in hosts


def test_other_prefix():
    assert len(subnet_hosts("10.1.0.0/23")) == 510


@pytest.mark.parametrize("text", ["hello", "192.168", "300.1.1.0/24", "10.0.0.0/8"])
def test_rejects_bad_or_huge(text):
    with pytest.raises(ValueError):
        subnet_hosts(text)
