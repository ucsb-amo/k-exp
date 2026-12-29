"""The safe state after a failed shot gets the coils off even when one of its
own writes fails: nothing runs after it (host only, no core device).

It closes the raman shutter first, and that shutter is on another crate than
the coils: with the crate's link down the write fails every time, and the coil
reset behind it never ran."""
import pytest
from artiq.coredevice.exceptions import RTIODestinationUnreachable, RTIOUnderflow

from kexp.base.base import Base


class Expt:
    """Any attribute is another recorder; a call is logged under its dotted
    name, or raises what ``fail(name, number of earlier calls of it)`` returns."""
    def __init__(self, log, fail, name=""):
        self._log, self._fail, self._name = log, fail, name

    def __getattr__(self, k):
        return Expt(self._log, self._fail, f"{self._name}.{k}".lstrip("."))

    def __call__(self, *a, **k):
        exc = self._fail(self._name, self._log.count(self._name))
        self._log.append(self._name)
        if exc is not None:
            raise exc


def _run(monkeypatch, fail=lambda name, n: None, message_fails=False):
    import kexp.base.base as module
    log = []

    def message(*a):
        log.append("message")
        if message_fails:
            raise RuntimeError("message")
    monkeypatch.setattr(module, "aprint", message)
    monkeypatch.setattr(module, "delay", lambda t: log.append("delay"))
    expt = Expt(log, fail)
    expt.mot_preload = False
    for name in ("_light_off_after_failed_shot", "cleanup_warmup_kernel"):
        setattr(expt, name, lambda f=getattr(Base, name): f.artiq_embedded.function(expt))
    error = None
    try:
        Base.cleanup_abort_kernel.artiq_embedded.function(expt)
    except Exception as e:
        error = e
    return log, error


def test_without_a_second_failure_nothing_changes(monkeypatch):
    log, error = _run(monkeypatch)
    assert error is None
    assert [n for n in log if n != "core.break_realtime"] == [
        "ttl.raman_shutter.off", "reset_coils", "lightsheet.off", "tweezer.off",
        "tweezer.off", "switch_d2_3d", "switch_d1_3d", "dds.push.off",
        "raman.clean_up_fast_frequency_update", "tweezer.ao2_drive_stop"]


def test_the_shutter_crate_is_gone(monkeypatch):
    log, _ = _run(monkeypatch, lambda name, n: RTIODestinationUnreachable("test") if name == "ttl.raman_shutter.off" else None)
    assert log.index("reset_coils") < len(log) - 1 - log[::-1].index("ttl.raman_shutter.off")   # tried again after the coils
    assert log.count("reset_coils") == 1 and "lightsheet.off" in log and "tweezer.off" in log


@pytest.mark.parametrize("exc", [ValueError, RTIOUnderflow])
@pytest.mark.parametrize("name", ["ttl.raman_shutter.off", "reset_coils", "lightsheet.off"])
def test_one_failed_write(monkeypatch, name, exc):
    log, error = _run(monkeypatch, lambda called, n: exc("test") if (called, n) == (name, 0) else None)
    assert error is None                                    # the shot's own exception goes on to the host
    second = log[log.index("message"):]
    assert second[1:8] == ["core.break_realtime", "delay", "reset_coils", "lightsheet.off", "tweezer.off",
                           "core.break_realtime", "ttl.raman_shutter.off"]
    assert "dds.push.off" in second                         # and the rest of the safe state still runs


def test_a_failing_message_does_not_stop_the_second_try(monkeypatch):
    log, error = _run(monkeypatch, lambda name, n: ValueError("test") if (name, n) == ("reset_coils", 0) else None, True)
    assert error is None and log.count("reset_coils") == 2


def test_a_failure_that_stays_is_raised(monkeypatch):
    log, error = _run(monkeypatch, lambda name, n: ValueError("stays") if name == "reset_coils" else None)
    assert isinstance(error, ValueError) and log.count("reset_coils") == 2      # two tries, no more
