"""A shot that ends on an exception leaves no tweezer or MOT light on (host only,
no core device): the cleanup kernels' own code runs against a recorder."""
import pytest

from kexp.base.base import Base

LIGHT_OFF = ("tweezer.off", "switch_d2_3d", "switch_d1_3d", "dds.push.off")


class Recorder:
    """Any attribute is another recorder; a call is logged under its dotted name."""
    def __init__(self, log, name=""):
        self._log, self._name = log, name

    def __getattr__(self, k):
        return Recorder(self._log, f"{self._name}.{k}".lstrip("."))

    def __call__(self, *a, **k):
        self._log.append((self._name, a))


def _run(kernel, shot_completed):
    log = []
    expt = Recorder(log)
    expt.shot_completed, expt.fast_coil_reset, expt.mot_preload = shot_completed, True, False
    for name in ("_light_off_after_failed_shot", "cleanup_warmup_kernel"):
        f = getattr(Base, name, None)
        if f is not None:
            setattr(expt, name, lambda f=f: f.artiq_embedded.function(expt))
    getattr(Base, kernel).artiq_embedded.function(expt)
    return log


@pytest.mark.parametrize("kernel", ["cleanup_scan_kernel", "cleanup_abort_kernel"])
def test_a_failed_shot_leaves_no_light_on(kernel):
    log = _run(kernel, shot_completed=False)
    names = [n for n, _ in log]
    for off in LIGHT_OFF:
        assert off in names, off
        assert names.index("reset_coils") < names.index(off)        # the coils come first
    assert all(a == (0,) for n, a in log if n.startswith("switch_d"))


def test_a_normal_shot_is_cleaned_up_as_before():
    names = [n for n, _ in _run("cleanup_scan_kernel", shot_completed=True)]
    assert "tweezer.keep_ao2_on" in names
    assert not set(LIGHT_OFF) & set(names)
