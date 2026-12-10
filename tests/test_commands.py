import pytest

from proteus_studio.commands import CMD


def test_registry_loaded():
    assert len(CMD) > 900


@pytest.mark.parametrize("key,scpi", [
    ("OUTP_ON", ":OUTP ON"),
    ("ADVANCED_SCLK_QUERY", ":FREQ:RAST?"),
    ("TRIGGER_SOURCE_ENABLE_TRG1", ":TRIG:SOUR:ENAB TRG1"),
])
def test_known_mappings(key, scpi):
    assert CMD[key] == scpi


def test_build_with_value():
    assert CMD.build("DEFINE_SEGMENT", 1, 1024) == ":TRAC:DEF 1,1024"
    assert CMD.build("TRIGGER_LEVEL", 0.3) == ":TRIG:LEV 0.3"


def test_build_rejects_missing_or_extra_value():
    with pytest.raises(ValueError):
        CMD.build("TRIGGER_LEVEL")
    with pytest.raises(ValueError):
        CMD.build("OUTP_ON", 1)
