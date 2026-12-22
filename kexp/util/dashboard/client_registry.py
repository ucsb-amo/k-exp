"""Client registry: declares every panel that the client dashboard shows.

Client panels are non-server tools (ethernet relay, remote control, etc.)
plus *client-side* views of the headless servers running on the lab PC
(ALS, Precilaser, Bristol wavemeter, Basler cameras, magnetometer,
interlock).  All panels are listed so the user can show/hide them from
the Panels menu; ``default_visible=False`` means the panel exists but is
hidden on first launch (its body is not built until it is shown).

Default placement lives in ``dashboard_layout.py``.  Imports are lazy for
the same reason as :mod:`server_registry`.
"""

from __future__ import annotations

from typing import Optional

from waxx.util.dashboard.panel_spec import ClientSpec


def _lazy_panel(module_path: str, attr: str):
    def factory():
        import importlib  # noqa: PLC0415
        mod = importlib.import_module(module_path)
        cls = getattr(mod, attr)
        return cls()
    return factory


CLIENT_SPECS: list[ClientSpec] = [
    # --- core control / status (always visible) -----------------------
    ClientSpec(
        id="device_control",
        label="Device Control",
        icon="🎮",
        help="Controls the experiment's hardware by hand, between runs. Each tab holds one kind "
             "of control. Your changes reach the real hardware only while live control is on; "
             "the pill at the top says whether it is.",
        body_factory=_lazy_panel("kexp.util.guis.device_state_gui.monitor_panel", "MonitorClientPanel"),
        warm_imports=["waxx.util.guis.device_control_gui", "kexp.config.dds_id", "kexp.config.dac_id",
                      "waxx.util.guis.composite_panel", "kexp.config.composite_devices",
                      "kexp.util.guis.device_state_gui.telemetry_providers"],
        default_dock_area="bottom",
        default_visible=True,
    ),
    ClientSpec(
        id="ethernet_relay",
        label="Ethernet Relay",
        icon="🔌",
        help="A box of switches that turns three things on and off: the potassium atom sources, "
             "the magnets' power, and ARTIQ, the electronics that run the experiment. The clicks "
             "are real and affect everyone. It works through the interlock server.",
        help_colors="The title bar and tab flash red while the magnets are inhibited.",
        body_factory=_lazy_panel("kexp.util.guis.ethernet_relay.ethernet_relay_panel", "EthernetRelayPanel"),
        # built at startup, also behind another tab: its tab flashes red while
        # the magnets are inhibited
        realize_eagerly=True,
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ClientSpec(
        id="remote_control",
        label="Remote Control",
        icon="📡",
        help="Lets approved people switch the atom sources and two lasers by text message or "
             "email. While this panel is loaded it checks the lab's mail and does what the "
             "messages say. Its buttons do the same from here.",
        body_factory=_lazy_panel("kexp.util.guis.remote_control_panel", "RemoteControlPanel"),
        warm_imports=["kexp.util.remote_control.remote_control_gui"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ClientSpec(
        id="keysight",
        label="Keysight",
        icon="🍌",
        help="Shows the current from the two big power supplies for the magnet coils: \"500 A\" "
             "feeds the outer coil and \"170 A\" the inner one. Use it to watch the currents and "
             "to get a supply going again after a fault.",
        body_factory=_lazy_panel("kexp.util.guis.keysight_monitor.keysight_panel", "KeysightPanel"),
        warm_imports=["pyqtgraph", "waxx.util.guis.keysight.keysight_client_gui"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ClientSpec(
        id="tpi",
        label="TPI Signal Generators",
        icon="📻",
        help="Controls the TPI signal generators, small boxes that make radio-frequency (RF) "
             "signals. Some of them drive devices that act on the Rydberg laser beams. Changes "
             "here change the real signal.",
        body_factory=_lazy_panel("waxx.util.guis.tpi.tpi_panel", "TpiClientPanel"),
        warm_imports=["waxx.util.guis.tpi.tpi_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),
    ClientSpec(
        id="powermeter",
        label="Power Meters",
        icon="💡",
        help="Shows the laser power measured by the lab's power meters. Use it while aligning a "
             "beam, for example. Each meter is shared, so changing its settings changes what "
             "everyone reads.",
        body_factory=_lazy_panel("waxx.util.guis.powermeter.powermeter_panel",
                                 "PowerMeterClientPanel"),
        warm_imports=["pyqtgraph", "waxx.util.guis.powermeter.powermeter_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="control",
    ),

    # --- remote views of the lab servers ------------------------------
    ClientSpec(
        id="bristol",
        label="Bristol Wavemeter",
        icon="〰",
        help="The wavemeter measures the frequency of a laser very precisely; here it reads the "
             "Raman laser. Use it to see how far the laser is from a reference frequency. "
             "Nothing in this panel changes the laser.",
        body_factory=_lazy_panel("kexp.util.guis.wavemeter_monitor.bristol.bristol_panel", "BristolClientPanel"),
        warm_imports=["pyqtgraph", "waxx.util.guis.bristol.bristol_wavemeter_client_gui"],
        default_dock_area="right",
    ),
    ClientSpec(
        id="raman_fp_lock",
        label="Raman FP lock",
        icon="🔐",
        help="Keeps the Raman laser's frequency from drifting. A scanning optical cavity shows "
             "light as two peaks, and the lock keeps the spacing between them the same. Changing "
             "things here can move the real laser's frequency.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.raman_fp_lock.raman_fp_lock_panel",
                                 "RamanFPLockPanel"),
        warm_imports=["pyqtgraph", "waxx.util.guis.fp_lock.fp_lock_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="lock",
    ),
    ClientSpec(
        id="raman_intensity",
        label="Raman intensity",
        icon="🔆",
        help="Keeps the power of the two Raman laser beams steady. For each beam it measures the "
             "light, compares it with a target, and corrects the power. Changes here affect the "
             "real beams.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.raman_intensity.raman_intensity_panel",
                                 "RamanIntensityPanel"),
        warm_imports=["pyqtgraph", "waxx.util.guis.intensity_pid.intensity_pid_panel"],
        default_dock_area="right",
        default_placement="tab",
        tab_group="lock",
    ),
    ClientSpec(
        id="basler",
        label="Camera Viewer",
        icon="📷",
        help="Live pictures from the lab's cameras. Use it to check beams and atoms, or to set a "
             "camera up. The settings change the real camera, so everyone watching it sees the "
             "change.",
        body_factory=_lazy_panel("kexp.util.guis.basler.basler_panel", "BaslerClientPanel"),
        warm_imports=["pyqtgraph", "numpy", "beacon.basler.cameras_gui"],
        default_dock_area="right",
    ),
    ClientSpec(
        id="als",
        label="ALS Laser",
        icon="🔫",
        help="Controls the ALS laser, which makes the light for the optical tweezers (small "
             "traps of focused light). Use it to turn the laser on or off and to watch its "
             "power. The buttons change the real laser.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.als.als_panel", "AlsPanel"),
        default_dock_area="left",
        default_visible=False,
    ),
    ClientSpec(
        id="precilaser",
        label="Precilaser",
        icon="💀",
        help="Controls the Precilaser, which makes the light sheet, a thin flat sheet of light "
             "that holds the atoms. Use it to turn the laser on or off gently and to check its "
             "health. The buttons change the real laser.",
        body_factory=_lazy_panel("kexp.util.guis.lasers.precilaser.precilaser_panel", "PrecilaserPanel"),
        default_dock_area="left",
        default_visible=False,
    ),
    ClientSpec(
        id="magnetometer",
        label="HMR Magnetometer",
        icon="🧲",
        help="Shows the magnetic field at a sensor in the lab, in gauss: along three directions "
             "(Bx, By, Bz) and in total (|B|). Use it to see whether the field has changed.",
        body_factory=_lazy_panel("kexp.util.guis.magnetic_field_monitor.magnetometer_panel", "MagnetometerPanel"),
        default_dock_area="left",
        default_visible=False,
    ),
    ClientSpec(
        id="diagnostic_viewer",
        label="Diagnostic Viewer",
        icon="🔬",
        help="Shows the extra pictures taken during each shot of a run, such as the glow of the "
             "trapped atoms and the laser beams. Use it to check that things look as bright as "
             "on a good day.",
        body_factory=_lazy_panel("kexp.util.guis.diagnostic_viewer.diagnostic_viewer_panel",
                                 "DiagnosticViewerPanel"),
        warm_imports=["pyqtgraph", "numpy", "kexp.util.guis.diagnostic_viewer.window"],
        default_dock_area="right",
        default_visible=False,
    ),
    ClientSpec(
        id="interlock",
        label="Interlock (read-only view)",
        icon="🔒",
        help="Shows whether the magnet coils are being watched safely, with their temperature "
             "and water flow. Here you can only look; the buttons for the magnets are in the "
             "server dashboard's Interlock panel.",
        help_colors="Same as the Interlock state pill: green OK, yellow warmup, red tripped, "
                    "dark red safe mode, orange relay not answering, gray unknown. The title "
                    "bar and tab flash red while it is tripped.",
        body_factory=_lazy_panel("kexp.util.guis.interlock.interlock_panel", "InterlockClientPanel"),
        realize_eagerly=True,          # its tab flashes red while tripped
        default_dock_area="top",
        default_visible=False,
    ),
]


def get_spec(client_id: str) -> Optional[ClientSpec]:
    for s in CLIENT_SPECS:
        if s.id == client_id:
            return s
    return None


__all__ = ["CLIENT_SPECS", "get_spec"]
