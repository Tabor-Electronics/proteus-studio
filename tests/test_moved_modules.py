"""Old proteus_studio.<module> paths still work and are the proteus_driver modules."""
import proteus_driver.rf
import proteus_driver.transport.simulated


def test_old_paths_are_the_driver_modules():
    import proteus_studio.rf as old_rf
    from proteus_studio.transport import simulated as old_sim

    assert old_rf is proteus_driver.rf
    assert old_sim is proteus_driver.transport.simulated


def test_old_from_imports_still_work():
    from proteus_studio.rf import VSG

    from proteus_studio import Proteus

    with Proteus.connect("sim") as p:
        assert VSG(p).inst is p


def test_alias_leaves_the_driver_module_intact():
    import proteus_studio.afg  # noqa: F401

    assert proteus_driver.rf.__spec__.name == "proteus_driver.rf"
    import proteus_driver.afg as a
    assert a.__spec__.parent == "proteus_driver"
