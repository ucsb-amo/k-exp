"""Which PC each server belongs to, and what the dashboard shows on the others.
Offscreen Qt; nothing is started."""
import os

import pytest
from PyQt6.QtWidgets import QApplication

from waxx.util.dashboard.host_config import load_autostart_set, load_server_home
from kexp.util.dashboard import client_dashboard_app, dashboard_hosts as hosts
from kexp.util.dashboard import server_dashboard_app as app
from kexp.util.dashboard.server_registry import SERVER_SPECS, get_spec


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_every_server_has_a_home_or_runs_on_every_pc():
    ids = {s.id for s in SERVER_SPECS}
    assert set(hosts.SERVER_HOME) <= ids
    assert ids - set(hosts.SERVER_HOME) == {"basler", "tpi", "powermeter"}
    assert set(hosts.SERVER_HOME.values()) <= set(hosts.PC_NAMES)


def test_no_pc_autostarts_another_pcs_server():
    for ip in (*hosts.HOST_AUTOSTART_SERVERS, "192.168.1.127"):
        if ip != "*":
            assert not [s for s in load_autostart_set(ip) if load_server_home(s, ip)]
    assert load_autostart_set("192.168.1.127") == {"basler", "tpi", "powermeter"}
    assert {"zabbix_coil", "zabbix_magnetometer"} <= load_autostart_set(hosts.KONG)


def test_the_interlock_is_view_only_away_from_kong(qapp, monkeypatch):
    import importlib
    from types import SimpleNamespace
    panels = SimpleNamespace(InterlockPanel=lambda: "full", InterlockClientPanel=lambda: "view")
    monkeypatch.setattr(importlib, "import_module", lambda name: panels)
    spec = get_spec("interlock")
    assert spec.body_factory() == "full" and spec.away_body_factory() == "view"
    here, away = app.make_server_panel(spec, ""), app.make_server_panel(spec, "kong")
    assert here._body_factory is spec.body_factory
    assert away._body_factory is spec.away_body_factory
    assert here.header().com_button() is not None and away.header().com_button() is None


def test_other_panels_keep_their_body_everywhere(qapp):
    spec = get_spec("als")
    assert app.make_server_panel(spec, "kong")._body_factory is spec.body_factory


def test_the_monitor_server_is_recognised_from_another_pc(monkeypatch):
    from waxx.util.comms_server import hardware_id
    monkeypatch.setattr(hardware_id, "monitor_server_id", lambda: "monitor:86")
    assert app.away_beacon_id(get_spec("monitor")) == "monitor:86"
    assert app.away_beacon_id(get_spec("als")) == "als_laser"


def test_the_diagnostic_viewer_is_offered_but_hidden():
    from kexp.util.dashboard.client_registry import get_spec as client_spec
    assert "diagnostic_viewer" in app.EXTRA_CLIENT_IDS_ON_SERVER_DASHBOARD
    assert client_spec("diagnostic_viewer").default_visible is False


def test_the_old_command_opens_the_one_dashboard(monkeypatch):
    opened = []
    monkeypatch.setattr(app, "main", lambda argv: opened.append(argv) or 0)
    assert client_dashboard_app.main(["--no-autostart"]) == 0
    assert opened == [["--no-autostart"]]
