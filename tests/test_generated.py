import inspect

from proteus_studio import CMD, Proteus


def _all_methods(p):
    for sub_name, sub in vars(p.cmd).items():
        for name, fn in inspect.getmembers(sub, inspect.ismethod):
            if not name.startswith("_"):
                yield sub_name, name, fn


def test_every_wds_key_has_a_method():
    with Proteus.connect("sim") as p:
        keys = set()
        for _, _, fn in _all_methods(p):
            doc = fn.__doc__
            keys.add(doc.split("WDS key ")[1].rstrip(")"))
        assert keys == set(CMD.keys())


def test_generated_methods_send_expected_scpi():
    with Proteus.connect("sim") as p:
        p.cmd.trigger.set_level(0.3)
        p.cmd.trigger.source_enable_trg1()
        assert p.t.history[-2:] == [":TRIG:LEV 0.3", ":TRIG:SOUR:ENAB TRG1"]
        assert p.cmd.trigger.get_level() == "0.3"
