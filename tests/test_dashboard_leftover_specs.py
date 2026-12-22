"""The registry names every autostarted process the way it announces itself, so
a running one is recognised instead of started a second time."""
import socket

import pytest


@pytest.mark.parametrize("spec_id, module, prefix", [
    ("basler", "beacon.basler", "BASLER_SERVER_PREFIX"),
    ("tpi", "beacon.tpi.server", "TPI_SERVER_PREFIX"),
    ("powermeter", "beacon.powermeter.server", "POWERMETER_SERVER_PREFIX"),
])
def test_ids_match_what_beacon_advertises(spec_id, module, prefix):
    import importlib
    from kexp.util.dashboard.server_registry import get_spec
    spec = get_spec(spec_id)
    assert spec.server_id == getattr(importlib.import_module(module), prefix) + socket.gethostname()
    assert spec.stop_event


def test_every_autostarted_one_can_be_recognised():
    from kexp.util.dashboard.dashboard_hosts import HOST_AUTOSTART_SERVERS
    from kexp.util.dashboard.server_registry import get_spec
    ids = {sid for sids in HOST_AUTOSTART_SERVERS.values() for sid in sids}
    unnamed = sorted(sid for sid in ids if get_spec(sid) is not None
                     and get_spec(sid).server_cmd and not get_spec(sid).server_id)
    assert unnamed == ["monitor", "pco"]      # known: neither has an id in the registry


def test_the_signal_generators_do_not_wait_for_themselves():
    from kexp.util.dashboard.server_registry import get_spec
    waits = [a for a in get_spec("tpi").server_cmd if "=" in a]
    assert waits and not any("tpi" in a or "basler" in a for a in waits)
