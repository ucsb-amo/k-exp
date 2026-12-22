"""The Ethernet Relay panel's magnet button asks before it switches anything,
offers nothing before the first reading, and its panel (and the Interlock
panel) raise the alert that makes the dashboard's tab flash red.

The relay and the interlock client are fakes; nothing goes on the network.
Offscreen Qt."""
import os
import time

import pytest
from PyQt6.QtWidgets import QApplication

from kexp.util.guis.ethernet_relay import ethernet_relay_gui as relay_mod
from kexp.util.guis.interlock import interlock_panel as ilk_mod

YES = relay_mod.QMessageBox.StandardButton.Yes
NO = relay_mod.QMessageBox.StandardButton.No


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


class FakeRelay:
    def __init__(self):
        self.magnets = None          # None: the status read fails
        self.ops = []

    def read_relay_status(self, **_kwargs):
        if self.magnets is None:
            raise OSError("no interlock server")
        return [False, self.magnets, True, False]

    def kill_magnets(self):
        self.ops.append("kill")
        self.magnets = False

    def enable_magnets(self):
        self.ops.append("enable")
        self.magnets = True


def _spin(cond, timeout=5.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < timeout:
        QApplication.processEvents()
        time.sleep(0.005)
    QApplication.processEvents()
    return cond()


@pytest.fixture
def relay_panel(qapp, monkeypatch):
    from kexp.util.guis.ethernet_relay.ethernet_relay_panel import EthernetRelayPanel
    relay = FakeRelay()
    monkeypatch.setattr(relay_mod, "EthernetRelay", lambda: relay)
    panel = EthernetRelayPanel()
    gui = panel._gui
    gui.status_timer.stop()          # the test makes the reads itself
    assert _spin(lambda: not gui.status_read_in_flight())
    yield panel, gui, relay
    panel.cleanup()
    panel.deleteLater()
    QApplication.processEvents()


def _read(gui, relay, magnets):
    relay.magnets = magnets
    gui.update_status()
    assert _spin(lambda: not gui.status_read_in_flight())


def _answer(monkeypatch, answer):
    asked = []
    monkeypatch.setattr(relay_mod.QMessageBox, "question",
                        lambda _parent, title, *_a: asked.append(title) or answer)
    return asked


def test_nothing_to_click_and_no_alert_before_the_first_reading(relay_panel, monkeypatch):
    panel, gui, relay = relay_panel
    asked = _answer(monkeypatch, YES)
    assert not gui.magnet_status_btn.isEnabled()
    gui.set_buttons_enabled(True)            # another operation ended
    assert not gui.magnet_status_btn.isEnabled()
    gui.toggle_magnet()
    assert not asked and not relay.ops and panel.alert() == ""


@pytest.mark.parametrize("magnets, label, title, op", [
    (True, "Kill Magnets…", "Kill magnets?", "kill"),
    (False, "Enable Magnets…", "Enable magnets?", "enable"),
])
def test_the_magnet_button_asks_first(relay_panel, monkeypatch, magnets, label, title, op):
    _panel, gui, relay = relay_panel
    _read(gui, relay, magnets)
    assert gui.magnet_status_btn.text() == label
    asked = _answer(monkeypatch, NO)
    gui.magnet_status_btn.click()
    assert asked == [title] and relay.ops == [] and not gui.operation_in_progress
    asked = _answer(monkeypatch, YES)
    gui.magnet_status_btn.click()
    assert _spin(lambda: not gui.operation_in_progress)
    assert asked == [title] and relay.ops == [op]


def test_a_reading_during_the_question_does_not_change_what_is_done(relay_panel, monkeypatch):
    _panel, gui, relay = relay_panel
    _read(gui, relay, True)

    def question(*_a):
        gui.update_magnet_status_button(False)     # tripped while the question is up
        return YES
    monkeypatch.setattr(relay_mod.QMessageBox, "question", question)
    gui.magnet_status_btn.click()
    assert _spin(lambda: not gui.operation_in_progress)
    assert relay.ops == ["kill"]


def test_relay_alert_follows_the_reading_and_outlives_a_lost_link(relay_panel):
    panel, gui, relay = relay_panel
    _read(gui, relay, False)
    assert "inhibited" in panel.alert()
    _read(gui, relay, None)
    assert gui.magnet_indicator.text() == "ERROR" and panel.alert()
    _read(gui, relay, True)
    assert gui.magnet_indicator.text() == "ENABLED" and panel.alert() == ""


@pytest.mark.parametrize("cls", [ilk_mod.InterlockPanel, ilk_mod.InterlockClientPanel])
def test_interlock_alert(qapp, monkeypatch, cls):
    monkeypatch.setattr(ilk_mod._ClientBuildWorker, "start", lambda self: None)
    panel = cls()
    try:
        for state in ("ok", "warmup", "relay_down", "unknown"):
            panel._apply_snapshot({"state": state})
            assert panel.alert() == "", state
        panel._apply_snapshot({"state": "tripped", "message": "flow 2 low"})
        assert "tripped" in panel.alert()
        panel._on_conn_changed("error", "TimeoutError")
        assert "tripped" in panel.alert()
        panel._apply_snapshot({"state": "ok", "plc_inhibiting": True})
        assert "tripped" in panel.alert()
        panel._apply_snapshot({"state": "ok"})
        assert panel.alert() == ""
    finally:
        panel.cleanup()
        panel.deleteLater()


def test_both_panels_are_built_at_startup():
    """A panel behind another tab is otherwise not built until it is opened,
    and could not flash."""
    from kexp.util.dashboard import client_registry, server_registry
    eager = {s.id for s in client_registry.CLIENT_SPECS if s.realize_eagerly}
    assert {"ethernet_relay", "interlock"} <= eager
    assert next(s for s in server_registry.SERVER_SPECS if s.id == "interlock").realize_eagerly
