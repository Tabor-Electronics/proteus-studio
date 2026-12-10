"""The vectorised waveforms must match WDS output code-for-code."""
import numpy as np
import pytest

from proteus_studio import Proteus
from proteus_studio import standard_waves as sw
from tests.reference import wds_reference as ref

AMP, MID, _ = sw.dac_scale(16)


@pytest.mark.parametrize("ours,theirs", [
    (lambda: sw.sine(4096, 3, 30), lambda: ref.sine(4096, 3, 30, AMP, MID)),
    (lambda: sw.triangle(4096, 2, 45), lambda: ref.tri(4096, 2, 45, AMP, MID)),
    (lambda: sw.ramp(4000, 2, 10, 50, 30), lambda: ref.ramp(4000, 2, 10, 50, 30, AMP, MID)),
    (lambda: sw.sinc(4096, 1, 10), lambda: ref.sinc(4096, 1, 10, AMP, MID)),
    (lambda: sw.sinc(5000, 3, 6), lambda: ref.sinc(5000, 3, 6, AMP, MID)),
], ids=["sine", "triangle", "ramp", "sinc", "sinc-3cyc"])
def test_bit_exact_with_wds(ours, theirs):
    assert np.array_equal(ours().astype(int), np.array(theirs()))


def test_8bit_dtype():
    assert sw.square(256, dac_bits=8).dtype == np.uint8


def test_prbs_length_and_rate():
    codes, sclk = sw.prbs(7, baud=1e8)
    assert sclk == 1e9 and len(codes) == np.lcm(127, 64) * 10


def test_play_standard_uses_channel_segment():
    with Proteus.connect("sim") as p:
        p.channel(2).play_standard("square", 1024, cycles=4, duty=25)
        assert ":TRAC:DEF 2,1024" in p.t.history and ":TRAC:SEL 2" in p.t.history
        assert len(p.t.segments[2]) == 2048
