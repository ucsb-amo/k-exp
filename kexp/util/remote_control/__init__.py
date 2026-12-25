"""Remote Control (lab commands by text or email): deprecated as a security vulnerability.

Importing anything from this package fails, so it cannot be started by hand or from code, and no
mailbox is opened. Outgoing notices do not use it (waxx.util.notifications).
"""
import logging

_MESSAGE = "Remote Control is deprecated as a security vulnerability and cannot be started."

logging.getLogger(__name__).critical(_MESSAGE)
raise RuntimeError(_MESSAGE)
