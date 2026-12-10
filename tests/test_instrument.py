import numpy as np

from proteus_studio import Proteus
from proteus_studio.instrument import to_dac_codes


def test_idn_on_simulator():
    with Proteus.connect("sim") as p:
        assert "Tabor" in p.idn


def test_channel_roundtrip():
    with Proteus.connect("sim") as p:
        c = p.channel(2)
        c.amplitude = 0.5
        c.sample_rate = 2.5e9
        assert c.amplitude == 0.5
        assert c.sample_rate == 2.5e9
        assert p.channel(1).amplitude == 0.0  # per-channel state


def test_download_segment():
    with Proteus.connect("sim") as p:
        wave = np.sin(np.linspace(0, 2 * np.pi, 1024, endpoint=False))
        p.channel(1).download_segment(1, wave)
        assert len(p.t.segments[1]) == 2048  # uint16
        assert ":TRAC:DEF 1,1024" in p.t.history


def test_dac_scaling():
    codes = to_dac_codes([-1.0, 0.0, 1.0])
    assert codes.tolist() == [0, 32768, 65535]
