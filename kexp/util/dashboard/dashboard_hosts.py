"""Which servers each lab PC runs: autostart, and the PC a server belongs to.

Keys are the lab-subnet IP of each lab PC (192.168.1.x).  Values are lists
of server ids (matching :data:`SERVER_SPECS` in ``server_registry.py``)
that the server dashboard should auto-start when launched on that host.

Hosts not listed here get an empty autostart set (what may
be started by hand on a PC is :data:`SERVER_HOME`).

To add a host: find its lab IP with ``ipconfig`` on Windows, look for the
``192.168.1.x`` entry, and add an entry below.
"""

from __future__ import annotations


# Map: lab-subnet IP -> list of server ids that should autostart on that PC.
#
# Server ids are the canonical short names declared in server_registry.py
# (e.g. "als", "precilaser", "monitor", "magnetometer", "bristol", "basler",
# "interlock").
HOST_AUTOSTART_SERVERS: dict[str, list[str]] = {
    # Lab control PC - runs every hardware-owning server.
    "*": [
        "basler",
        "tpi",
        # Every PC: owns the Thorlabs PM100s plugged into it (none -> idle;
        # no NI-VISA -> idle, says so).  Holds each under a VISA exclusive
        # lock; the Power Meters panel's Release lends one to a notebook.
        "powermeter",
    ],
    "192.168.1.76": [
        "als",
        "precilaser",
        "monitor",
        "magnetometer",
        "bristol",
        "basler",
        "keysight",
        "interlock",
        "pdxc",
        "raman_fp_lock",
        "raman_intensity",
        # One instance for the lab, on kong so that it does not stop when
        # another PC's dashboard is closed.
        "zabbix_coil",
        "zabbix_magnetometer",
    ],
    # sheck (Jared's office PC) - has the PCO frame grabber.
    "192.168.1.114": [
        "pco",
    ],
}


KONG = "192.168.1.76"
SHECK = "192.168.1.114"

# The names people know the PCs by (also their hostnames).
PC_NAMES: dict[str, str] = {KONG: "kong", SHECK: "sheck"}

# The PC each server belongs to: the one its hardware is plugged into.  On any
# other PC the dashboard shows the panel but cannot start, stop or restart the
# server: one started without its hardware still announces itself, and the
# right PC's dashboard would then not start the real one.
# Not listed: every PC runs its own (basler, tpi, powermeter).
SERVER_HOME: dict[str, str] = {
    "als": KONG,
    "precilaser": KONG,
    "monitor": KONG,
    "magnetometer": KONG,
    "bristol": KONG,
    "keysight": KONG,
    "interlock": KONG,
    "pdxc": KONG,
    "raman_fp_lock": KONG,
    "raman_intensity": KONG,
    "andor": KONG,
    "zabbix_coil": KONG,
    "zabbix_magnetometer": KONG,
    "pco": SHECK,
}
