import pytest

from proteus_studio.waveplan import GRANULARITY, best_length_cycles


@pytest.mark.parametrize("f", [100e6, 25e6, 3.3e6, 1.2345e9])
def test_exact_when_possible(f):
    p = best_length_cycles(f, 2.5e9)
    assert p.error == 0 and p.length % GRANULARITY == 0 and p.length >= 1024
    assert p.cycles * 2.5e9 / p.length == pytest.approx(f)


def test_awkward_frequency_is_close():
    p = best_length_cycles(123.456789e6, 2.5e9)
    assert abs(p.error) < 5 and p.cycles == round(p.cycles)


def test_low_frequency_gets_one_long_cycle():
    p = best_length_cycles(1e3, 2.5e9)
    assert p.cycles == 1 and abs(p.length - 2.5e6) < GRANULARITY


def test_above_nyquist_rejected():
    with pytest.raises(ValueError):
        best_length_cycles(2e9, 2.5e9)
