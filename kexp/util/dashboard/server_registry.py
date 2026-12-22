"""Server registry: declares every server panel the dashboard knows about.

Each entry is a :class:`ServerSpec` describing how to launch the headless
server subprocess, what panel body to embed, what COM port to label (if any),
which discovery beacon id the server advertises, and how to build a client
for it (snapshot polling of the header badges + graceful shutdown at close).

Imports of panel/body factories and clients are *lazy* (deferred until the
entry is actually used) so the dashboard can still launch even if a module
fails to import.

Where a panel is placed by default lives in ``dashboard_layout.py``; the
``default_dock_area`` / ``default_placement`` here are only the fallback for
ids that file does not mention.

To add a new server: append a new ServerSpec to SERVER_SPECS (and, if it
should autostart on kong, add its id to ``dashboard_hosts.py``).
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path
from typing import Optional

from waxx.util.dashboard.panel_spec import ServerSpec
from kexp.config.ip import (
    ALS_COM,
    PRECILASER_COM,
    MAGNETOMETER_COM,
    INTERLOCK_COM,
    PDXC_COM,
    RAMAN_FP_LOCK_COM,
    RAMAN_INTENSITY_COM,
)


_PY = sys.executable
_HOST = socket.gethostname()  # as the beacon servers put it in their ids
_REPO = str(Path(__file__).resolve().parents[3])  # k-exp/kexp/util/dashboard -> repo root


def _lazy_panel(module_path: str, attr: str):
    """Return a body_factory that imports module_path lazily."""
    def factory():
        import importlib  # noqa: PLC0415
        mod = importlib.import_module(module_path)
        cls = getattr(mod, attr)
        return cls()
    return factory


def _lazy_client(module_path: str, attr: str, **kwargs):
    """Return a client_factory that imports and constructs the client lazily.

    Runs on a dashboard worker thread, so a 3 s discovery wait is fine.
    """
    def factory():
        import importlib  # noqa: PLC0415
        mod = importlib.import_module(module_path)
        cls = getattr(mod, attr)
        return cls(**kwargs)
    return factory


# ---------------------------------------------------------------------------
# Server specs
# ---------------------------------------------------------------------------

SERVER_SPECS: list[ServerSpec] = [
    ServerSpec(
        id="als",
        label="ALS Laser",
        icon="🔫",  # matches the standalone als_control_gui window icon
        help="Controls the ALS laser, which makes the light for the optical tweezers (small "
             "traps of focused light). Use it to turn the laser on or off and to watch its "
             "power. The buttons change the real laser.",
        server_help="The program that talks to the laser. \"Server\" starts or stops that "
                    "program, and the COM button connects or disconnects the cable. The laser "
                    "stays as it is either way. Stopping during \"Startup\" or \"Shutdown\" "
                    "leaves the job half done.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.als.als_panel", "AlsPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.lasers.als.als_server"],
        cwd=_REPO,
        server_id="als_laser",
        client_factory=_lazy_client("waxx.util.guis.als.als_gui_client", "ALSGuiClient",
                                    timeout_s=1.5, discovery_timeout=3.0),
        com_label=ALS_COM,
        warm_imports=["waxx.util.guis.als.als_control_gui"],
        default_dock_area="left",
    ),
    ServerSpec(
        id="precilaser",
        label="Precilaser",
        icon="💀",  # matches the standalone precilaser_control_gui window icon
        help="Controls the Precilaser, which makes the light sheet, a thin flat sheet of light "
             "that holds the atoms. Use it to turn the laser on or off gently and to check its "
             "health. The buttons change the real laser.",
        server_help="The program that talks to the laser. \"Server\" starts or stops that "
                    "program, and the COM button connects or disconnects the cable. The laser "
                    "stays as it is either way. Stopping during a ramp leaves the current "
                    "partway.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.precilaser.precilaser_panel", "PrecilaserPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.lasers.precilaser.precilaser_server"],
        cwd=_REPO,
        server_id="precilaser",
        client_factory=_lazy_client("waxx.util.guis.precilaser.precilaser_gui_client", "PrecilaserGuiClient",
                                    timeout_s=1.5, discovery_timeout=3.0),
        com_label=PRECILASER_COM,
        warm_imports=["waxx.util.guis.precilaser.precilaser_control_gui"],
        default_dock_area="left",
    ),
    ServerSpec(
        id="monitor",
        label="Monitor",
        icon="👁",
        help="Shows whether the machine is free, and the queue of experiments waiting, running "
             "and finished. Use it to follow and manage runs. The whole lab shares this queue, "
             "so your changes affect everyone.",
        # Headless server; its panel (kexp MonitorPanel = waxx
        # MonitorServerPanel) talks to it over the network: the run queue,
        # the monitor state and the monitor experiment's status button.  The
        # header's LED and Start / Stop / Restart drive this supervisor (Stop
        # / Restart ask first), as the Device Control panel's header does too
        # (server_dashboard_app.SERVER_CONTROLS_ON_CLIENT_PANEL).  Keep the
        # id "monitor": QSettings dock keys depend on it.
        body_factory=_lazy_panel("kexp.util.guis.device_state_gui.monitor_panel", "MonitorPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.device_state_gui.monitor_server_headless"],
        cwd=_REPO,
        graceful_stop_timeout_s=3.0,
        default_dock_area="bottom",
        default_placement="tab",
        tab_group="bottom",
        hidden_panel=False,
    ),
    ServerSpec(
        id="magnetometer",
        label="HMR Magnetometer",
        icon="🧲",
        help="Shows the magnetic field at a sensor in the lab, in gauss: along three directions "
             "(Bx, By, Bz) and in total (|B|). Use it to see whether the field has changed.",
        body_factory=_lazy_panel("kexp.util.guis.magnetic_field_monitor.magnetometer_panel", "MagnetometerPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.magnetic_field_monitor.magnetometer_hmr_server"],
        cwd=_REPO,
        server_id="magnetometer",
        client_factory=_lazy_client("waxx.util.guis.HMR_magnetometer.hmr_magnetometer_client", "HMRClient",
                                    discovery_timeout=3.0, timeout=1.5),
        com_label=MAGNETOMETER_COM,
        warm_imports=["pyqtgraph", "waxx.util.guis.HMR_magnetometer.hmr_magnetometer_gui"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
    ServerSpec(
        id="bristol",
        label="Bristol Wavemeter",
        icon="〰",
        help="The wavemeter measures the frequency of a laser very precisely; here it reads the "
             "Raman laser. Use it to see how far the laser is from a reference frequency. Runs "
             "also record its reading.",
        server_help="The program that reads the wavemeter for the whole lab and keeps a "
                    "record. \"Server\" starts or stops it. While it is stopped, runs record 0 "
                    "for the laser's offset, not the real value.",
        body_factory=_lazy_panel("kexp.util.guis.wavemeter_monitor.bristol.bristol_panel", "BristolServerPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.wavemeter_monitor.bristol.bristol_server"],
        cwd=_REPO,
        server_id="bristol_wavemeter",
        warm_imports=["pyqtgraph", "waxx.util.guis.bristol.bristol_wavemeter_client_gui"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
    ServerSpec(
        id="basler",
        label="Basler server · Camera Viewer",
        icon="📷",
        help="Live pictures from the lab's cameras. Use it to check beams and atoms, or to set a "
             "camera up. The settings change the real camera, so everyone watching it sees the "
             "change. This panel's server also shares the Basler cameras plugged into this "
             "computer.",
        body_factory=_lazy_panel("kexp.util.guis.basler.basler_panel", "BaslerServerPanel"),
        # The embedded BaslerCamerasMainWindow is a ZMQ *client* that
        # discovers and connects to the headless server we spawn here.
        server_cmd=[_PY, "-m", "beacon.basler.server_headless"],
        cwd=_REPO,
        server_id=f"basler_server:{_HOST}",
        stop_event=True,
        graceful_stop_timeout_s=5.0,
        warm_imports=["pyqtgraph", "numpy", "beacon.basler.cameras_gui"],
        default_dock_area="right",
    ),
    ServerSpec(
        id="pco",
        label="PCO camera server",
        icon="📷",
        help="The program that shares the PCO camera, a sensitive scientific camera, with the "
             "Camera Viewer. It has no panel; start or stop it from the \"Servers\" menu. While "
             "it is stopped, nobody can see that camera in the viewer.",
        help_colors="Green: running. Yellow: starting or stopping. Red: crashed. Gray: stopped. "
                    "In the \"Servers\" menu: white stopped, orange started on another computer "
                    "or by hand.",
        # The beacon PCO server (pco.edge on Camera Link; camera_server:<host>:pco).
        # Headless and panel-less: its cameras show in the Camera Viewer like
        # any other camera server's.  Autostarts on sheck (192.168.1.114),
        # the PC with the frame grabber; elsewhere start it from the Servers menu.
        body_factory=None,
        server_cmd=[_PY, "-m", "beacon.pco.server_headless"],
        cwd=_REPO,
        graceful_stop_timeout_s=3.0,
        hidden_panel=True,
    ),
    ServerSpec(
        id="andor",
        label="Andor camera server",
        icon="📷",
        help="The program that shares the Andor, a camera sensitive enough for very faint light, "
             "with the Camera Viewer and liveOD. It has no panel; use the \"Servers\" menu. "
             "Stopping it turns the camera off and closes its shutter.",
        help_colors="Green: running. Yellow: starting or stopping. Red: crashed. Gray: stopped. "
                    "In the \"Servers\" menu: white stopped, orange started on another computer "
                    "or by hand.",
        # The beacon Andor server with kexp's camera table
        # (camera_server:<host>:andor, camera andor_emccd:<cameras.andor serial>).
        # Headless and panel-less: the Andor shows in the Camera Viewer.  It holds
        # the camera only while a viewer has it open, and liveOD borrows it from
        # here when it needs it.  Not in any PC's autostart (liveOD claims the
        # Andor at its start on kong); start it from the Servers menu.
        body_factory=None,
        server_cmd=[_PY, "-m", "kexp.control.cameras.andor_server"],
        cwd=_REPO,
        # stopping closes the camera first: acquisition, shutter, SDK shutdown
        graceful_stop_timeout_s=20.0,
        hidden_panel=True,
    ),
    ServerSpec(
        id="raman_fp_lock",
        label="Raman FP lock",
        icon="🔐",
        help="Keeps the Raman laser's frequency from drifting. A scanning optical cavity shows "
             "light as two peaks, and the lock keeps the spacing between them the same. Changing "
             "things here can move the real laser's frequency.",
        server_help="The program that talks to the lock's electronics. \"Server\" starts or "
                    "stops it, and the COM button connects or disconnects the cable. The lock "
                    "itself runs in the electronics, so it carries on either way.",
        # Owns the lock Quarto's COM port: a terminal cannot open it while
        # this runs (the panel has a console).  In kong's autostart (user 2026-10-31);
        # to use a terminal, COM-disconnect it from the panel first.
        body_factory=_lazy_panel("kexp.util.guis.lasers.raman_fp_lock.raman_fp_lock_panel",
                                 "RamanFPLockPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.lasers.raman_fp_lock.raman_fp_lock_server"],
        cwd=_REPO,
        server_id="raman_fp_lock",
        client_factory=_lazy_client("waxx.util.guis.fp_lock.fp_lock_client", "FPLockClient",
                                    server_id="raman_fp_lock", discovery_timeout=3.0,
                                    timeout=1.5),
        com_label=RAMAN_FP_LOCK_COM,
        graceful_stop_timeout_s=3.0,   # puts the firmware's table printout back on stop
        warm_imports=["pyqtgraph", "waxx.util.guis.fp_lock.fp_lock_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
    ServerSpec(
        id="raman_intensity",
        label="Raman intensity",
        icon="🔆",
        help="Keeps the power of the two Raman laser beams steady. For each beam it measures the "
             "light, compares it with a target, and corrects the power. Changes here affect the "
             "real beams.",
        server_help="The program that talks to the electronics that steady the beams. "
                    "\"Server\" starts or stops it, and the COM button connects or disconnects "
                    "the cable. The electronics keep working either way.",
        # Owns the intensity-PID Quarto's COM port (a terminal cannot open it
        # while this runs).  Re-applies the gains last set through it when
        # the board comes up with others (reset / reflash), with a warning.
        body_factory=_lazy_panel("kexp.util.guis.lasers.raman_intensity.raman_intensity_panel",
                                 "RamanIntensityPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.lasers.raman_intensity.raman_intensity_server"],
        cwd=_REPO,
        server_id="raman_intensity",
        client_factory=_lazy_client("waxx.util.guis.intensity_pid.intensity_pid_client",
                                    "IntensityPIDClient", server_id="raman_intensity",
                                    discovery_timeout=3.0, timeout=1.5),
        com_label=RAMAN_INTENSITY_COM,
        graceful_stop_timeout_s=3.0,
        warm_imports=["pyqtgraph", "waxx.util.guis.intensity_pid.intensity_pid_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
    ServerSpec(
        id="keysight",
        label="Keysight Supplies",
        icon="🍌",
        help="Shows the current from the two big power supplies for the magnet coils: \"500 A\" "
             "feeds the outer coil and \"170 A\" the inner one. Use it to watch the currents and "
             "to get a supply going again after a fault.",
        body_factory=_lazy_panel("kexp.util.guis.keysight_monitor.keysight_panel", "KeysightServerPanel"),
        server_cmd=[_PY, "-m", "kexp.util.guis.keysight_monitor.keysight_server_headless"],
        cwd=_REPO,
        server_id="keysight",
        warm_imports=["pyqtgraph", "waxx.util.guis.keysight.keysight_client_gui"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
    ServerSpec(
        id="interlock",
        label="Interlock",
        icon="🔒",
        help="Watches the temperature and water flow of the magnet coils, and cuts the magnets' "
             "power if something is wrong. It is a backup: a separate box of electronics, the "
             "PLC, is the main protection.",
        help_colors="The title bar and tab flash red while the interlock is tripped.",
        body_factory=_lazy_panel("kexp.util.guis.interlock.interlock_panel", "InterlockPanel"),
        # built at startup, also behind another tab: its tab flashes red while tripped
        realize_eagerly=True,
        server_cmd=[_PY, "-m", "kexp.util.guis.interlock.interlock_server"],
        cwd=_REPO,
        server_id="interlock",
        client_factory=_lazy_client("kexp.util.guis.interlock.interlock_client", "InterlockClient",
                                    discovery_timeout=3.0, timeout=1.5),
        com_label=INTERLOCK_COM,
        graceful_stop_timeout_s=4.0,   # service joins its poll/watchdog threads
        # The watchdog's os._exit expects a restart, and the interlock server is
        # the ethernet relay's only user (source, ARTIQ power, magnets): bring
        # it back after a crash (bounded: 5 tries in 60 s, then FAILED).  A
        # restart never enables the magnets (IT10).
        restart_on_crash=True,
        warm_imports=["pyqtgraph"],
        default_dock_area="top",
    ),
    ServerSpec(
        id="zabbix_coil",
        label="Coil temp → Zabbix",
        icon="🌡",
        help="Copies the magnet coils' temperature to Zabbix, the lab's website for long-term "
             "records, about once a minute. It has no panel. If it stops, only the website "
             "misses out; the interlock still protects the coils.",
        # Headless and panel-less: pushes the interlock log's coil temperature
        # to Zabbix once a minute.  Listed in Running Servers and the Servers
        # menu.  One instance for the lab: it beacons "zabbix_coil", so a
        # second dashboard shows it EXTERNAL instead of starting another.
        body_factory=None,
        server_cmd=[_PY, "-m", "kexp.util.guis.zabbix.coil_zabbix_server"],
        cwd=_REPO,
        server_id="zabbix_coil",
        graceful_stop_timeout_s=3.0,
        restart_on_crash=True,
        hidden_panel=True,
    ),
    ServerSpec(
        id="zabbix_magnetometer",
        label="Magnetometer → Zabbix",
        icon="🧲",
        help="Copies the magnetic field readings to Zabbix, the lab's website for long-term "
             "records, about once a second. It has no panel. If it stops, only the website "
             "misses out.",
        # Headless and panel-less, like zabbix_coil: pushes the magnetometer
        # field log (Bx, By, Bz, Btot) to Zabbix every second.
        body_factory=None,
        server_cmd=[_PY, "-m", "kexp.util.guis.zabbix.magnetometer_zabbix_server"],
        cwd=_REPO,
        server_id="zabbix_magnetometer",
        graceful_stop_timeout_s=3.0,
        restart_on_crash=True,
        hidden_panel=True,
    ),
    ServerSpec(
        id="pdxc",
        label="PDXC Picomotor",
        icon="⚙",
        help="A motor moves a beamsplitter (a half-mirror) to choose which detector gets the "
             "light. \"in\" sends it to the APD, a fast light detector; \"out\" lets it reach "
             "the Andor camera. The panel remembers the last move but cannot check it.",
        body_factory=_lazy_panel("waxx.util.guis.pdxc.pdxc_client_gui", "PDXCClientWidget"),
        server_cmd=[_PY, "-m", "kexp.control.serial.server.pdxc_server"],
        cwd=_REPO,
        server_id="pdxc",
        client_factory=_lazy_client("waxx.control.misc.pdxc", "PDXC_Client",
                                    discovery_timeout=3.0, timeout=1.5),
        com_label=PDXC_COM,
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ServerSpec(
        id="tpi",
        label="TPI Signal Generators",
        icon="📻",
        help="Controls the TPI signal generators, small boxes that make radio-frequency (RF) "
             "signals. Some of them drive devices that act on the Rydberg laser beams. Changes "
             "here change the real signal.",
        # The embedded TpiDevicesMainWindow is a ZMQ client that discovers and
        # connects to the headless server we spawn here (like Basler).
        body_factory=_lazy_panel("waxx.util.guis.tpi.tpi_panel", "TpiServerPanel"),
        server_cmd=[_PY, "-m", "beacon.tpi.server"],
        cwd=_REPO,
        server_id=f"tpi_server:{_HOST}",
        stop_event=True,
        graceful_stop_timeout_s=6.0,
        warm_imports=["waxx.util.guis.tpi.tpi_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ServerSpec(
        id="powermeter",
        label="Power Meters",
        icon="💡",
        help="Shows the laser power measured by the lab's power meters. Use it while aligning a "
             "beam, for example. Each meter is shared, so changing its settings changes what "
             "everyone reads.",
        # The embedded PowerMeterViewerMainWindow is a ZMQ client of every
        # powermeter_server:* on the network; the server spawned here owns the
        # Thorlabs PM100 consoles plugged into this PC (VISA exclusive lock --
        # a notebook opening one directly gets RSRC_LOCKED; the panel's
        # Release button frees it).  Autostarted on every PC (dashboard_hosts
        # "*"); a PC with no meter or no NI-VISA runs it idle.
        body_factory=_lazy_panel("waxx.util.guis.powermeter.powermeter_panel",
                                 "PowerMeterServerPanel"),
        server_cmd=[_PY, "-m", "beacon.powermeter.server"],
        cwd=_REPO,
        server_id=f"powermeter_server:{_HOST}",
        stop_event=True,
        graceful_stop_timeout_s=6.0,
        warm_imports=["pyqtgraph", "waxx.util.guis.powermeter.powermeter_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="diag",
    ),
]


def _tpi_wait_for_args(specs: list[ServerSpec]) -> list[str]:
    """``--wait-for COM=server_id`` for every serial-device server above: the
    TPI server (which probes FTDI FT230X ports, the PDXC's included) waits for
    them to open their ports before its first scan, then remembers those ports
    as not a TPI instead of probing them."""
    args: list[str] = []
    for s in specs:
        if s.com_label and s.server_id:
            args += ["--wait-for", f"{s.com_label}={s.server_id}"]
    return args


_tpi_spec = next(s for s in SERVER_SPECS if s.id == "tpi")
_tpi_spec.server_cmd.extend(_tpi_wait_for_args(SERVER_SPECS))
del _tpi_spec


def get_spec(server_id: str) -> Optional[ServerSpec]:
    for s in SERVER_SPECS:
        if s.id == server_id:
            return s
    return None


__all__ = ["SERVER_SPECS", "get_spec"]
