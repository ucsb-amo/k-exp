"""Remote Control is deprecated as a security vulnerability: every way of starting it fails at once
with that message, and neither dashboard includes it. Each attempt runs in its own process, with
the mailbox login replaced by one that reports being reached."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import kexp

KEXP = Path(kexp.__file__).parent
MESSAGE = "Remote Control is deprecated as a security vulnerability"
GUARD = ("import imaplib, runpy\n"
         "def reached(*a, **k): print('MAILBOX REACHED', flush=True); raise SystemExit(3)\n"
         "imaplib.IMAP4_SSL = reached\n")


def _python(code):
    env = dict(os.environ, PYTHONPATH=str(KEXP.parent), QT_QPA_PLATFORM="offscreen")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, timeout=60)


@pytest.mark.parametrize("start", [
    # what remote_control.bat runs
    f"runpy.run_path({str(KEXP / 'util/remote_control/remote_control.py')!r}, run_name='__main__')",
    "runpy.run_module('kexp.util.remote_control.remote_control', run_name='__main__')",
    "runpy.run_module('kexp.util.remote_control.remote_control_gui', run_name='__main__')",
    "from kexp.util.remote_control.remote_control import RemoteControl; RemoteControl()",
    "from kexp.util.remote_control.email_handler import EmailHandler",
    "from PyQt6.QtWidgets import QApplication; app = QApplication([])\n"
    "from kexp.util.guis.remote_control_panel import RemoteControlPanel; RemoteControlPanel()",
])
def test_starting_it_fails_with_the_message(start):
    result = _python(GUARD + start)
    assert result.returncode == 1, result.stderr
    assert f"RuntimeError: {MESSAGE}" in result.stderr
    assert result.stderr.count(MESSAGE) == 2                    # the log line and the error
    assert "MAILBOX REACHED" not in result.stdout


def test_neither_dashboard_includes_it():
    result = _python(
        "import sys\n"
        "from kexp.util.dashboard import client_dashboard_app, dashboard_layout, server_dashboard_app as s\n"
        "from kexp.util.dashboard.client_registry import CLIENT_SPECS, get_spec\n"
        "ids = [c.id for c in CLIENT_SPECS] + s.EXTRA_CLIENT_IDS_ON_SERVER_DASHBOARD\n"
        "assert 'ethernet_relay' in ids and 'remote_control' not in ids, ids\n"
        "assert all(get_spec(i) for i in s.EXTRA_CLIENT_IDS_ON_SERVER_DASHBOARD)\n"
        "assert 'remote_control' not in str(vars(dashboard_layout))\n"
        "assert 'kexp.util.remote_control' not in sys.modules\n")
    assert result.returncode == 0, result.stderr


def test_a_dashboard_opens_with_a_layout_saved_when_it_was_still_there(tmp_path):
    """The real client dashboard window, with labels as panel bodies, a temporary settings file and
    no beacon: a saved layout that names the removed panel does no harm."""
    result = _python(f"ini = {str(tmp_path / 'dash.ini')!r}\n" + '''
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication, QLabel
from waxx.util.dashboard import dashboard_window as dw
from waxx.util.dashboard.panel_container import ClientPanel
from waxx.util.dashboard.panel_spec import ClientSpec
from kexp.util.dashboard import client_dashboard_app as c, dashboard_layout as layout
from kexp.util.dashboard.client_registry import CLIENT_SPECS

dw.QSettings = lambda *a, **k: QSettings(ini, QSettings.Format.IniFormat)
dw.DashboardMainWindow._probe_data_dir = lambda self: None
app = QApplication([])
old = ClientSpec(id="remote_control", label="Remote Control", body_factory=None,
                 default_dock_area="right", default_placement="tab", tab_group="control")

def open_and_close(specs):
    panels = [c._placement_for(s, ClientPanel(s.id, s.label, body_factory=lambda: QLabel("x")),
                               layout.CLIENT_PLACEMENT) for s in specs]
    window = dw.DashboardMainWindow("client", "test", panels, host_ip="test")
    window.set_auto_layout_hints(layout.AUTO_LAYOUT_HINTS, layout.AUTO_LAYOUT_STACKS)
    window.show()
    app.processEvents()
    assert window.isVisible()
    window.close()
    app.processEvents()

open_and_close(CLIENT_SPECS + [old])
open_and_close(CLIENT_SPECS)
print("OPENED TWICE")
''')
    assert "OPENED TWICE" in result.stdout, result.stderr
