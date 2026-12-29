"""AO2's self-correcting drive (kexp/control/ao2_drive.py), host only: the kernel code runs as plain Python on a
made-up timeline; the last test compiles a scan with it (no core-device connection, skipped without %db% / %code%)."""
from types import SimpleNamespace

import numpy as np
import pytest

import test_abort_state_compiles as harness
from kexp.base.base import Base
from kexp.control import ao2_drive as A


class Clock:
    t = 0.


class DDS:
    def __init__(self, amplitude=A.AO2_REF):
        self.amplitude = self._amplitude_default = amplitude
        self.written = []

    def set_dds(self, amplitude):
        self.amplitude = amplitude
        self.written.append((Clock.t, amplitude))


def host(name):
    f = getattr(A.AO2Drive, name)
    return f.artiq_embedded.function if hasattr(f, "artiq_embedded") and f.artiq_embedded.function else f


class Tweezer(A.AO2Drive):
    def __init__(self, amplitude=A.AO2_REF, on=1):
        Clock.t = 1.
        self.core = SimpleNamespace(mu_to_seconds=lambda mu: mu * 1.e-9, break_realtime=lambda: None)
        self.ao2_dds = DDS(amplitude)
        self.pid1_dac = SimpleNamespace(v=.16)
        self.pid2_dac = SimpleNamespace(v=0.)
        self.pid2_enable_ttl = SimpleNamespace(state=0)
        self.params = SimpleNamespace(ao2_self_correct=on)
        self._init_ao2_drive()

    def shot(self, t_low=.12, v=3.5, off=True, fail=False, tweezer=True, dark=.5):
        """as Base does it: the defaults are written, tweezer on, PID2, tweezer off, clean-up"""
        self.ao2_dds.amplitude = self.ao2_dds._amplitude_default
        Clock.t += dark
        if tweezer:
            self._ao2_on()
            lit = self.ao2_dds.amplitude
            Clock.t += .5
            self._ao2_ramp_begin(8., True)
            Clock.t += t_low
            self._ao2_ramp_end(v, True)
            self.pid2_dac.v = v
            if off:
                self.ao2_lit = False
                self._ao2_off()
            assert lit == pytest.approx(A.AO2_REF, abs=1.e-3) or self.ao2_dds._amplitude_default != self.ao2_dark
        Clock.t += .2
        if fail:
            self.ao2_drive_reset()
        else:
            self.ao2_drive_shot_done()
        return self.ao2_dds.amplitude


for _n in [n for n in vars(A.AO2Drive) if not n.startswith("__") and n != "_init_ao2_drive"]:
    setattr(Tweezer, _n, host(_n))


@pytest.fixture(autouse=True)
def timeline(monkeypatch):
    monkeypatch.setattr(A, "now_mu", lambda: np.int64(round(Clock.t * 1.e9)))


def test_the_drive_rises_after_the_first_shot_and_settles_where_it_gives_back_what_is_missing():
    t = Tweezer()
    t.ao2_drive_start()
    assert t.ao2_dds.written == []                          # the first shot runs at .45
    a = [t.shot() for _ in range(200)]
    assert all(A.AO2_REF < x <= A.AO2_CAP for x in a)
    assert t.ao2_book[3] == pytest.approx(t.ao2_book[2], rel=.05)
    t.ao2_drive_stop()
    assert t.ao2_dds.amplitude == t.ao2_dds._amplitude_default == A.AO2_REF
    n = len(t.ao2_dds.written)
    t.shot()                                                # after the scan nothing counts and nothing is written
    assert len(t.ao2_dds.written) == n


def test_never_above_the_cap():
    t = Tweezer()
    t.ao2_drive_start()
    assert max(t.shot(t_low=5.) for _ in range(50)) == A.AO2_CAP == .625
    for more in (1.e9, float("inf"), float("nan"), -1.):
        assert A.AO2_REF <= t._ao2_drive_for(more) <= A.AO2_CAP


def test_a_normal_shot_stays_where_the_rf_is_the_square_of_the_drive():
    t = Tweezer()
    t.ao2_drive_start()
    a = [t.shot() for _ in range(200)]
    assert max(a) < A.AO2_SQUARE
    assert t.ao2_book[3] == pytest.approx(((a[-2] / A.AO2_REF)**2 - 1.) * .5)       # .5 s before the tweezer goes on


def test_above_the_square_the_rf_counts_less_and_the_drive_makes_up_for_it():
    t = Tweezer()
    for a in np.linspace(A.AO2_REF, A.AO2_CAP, 50):
        more = t._ao2_rf_more(a)
        assert t._ao2_drive_for(more) == pytest.approx(a)                            # each is the other's inverse
        assert more <= (a / A.AO2_REF)**2 - 1. + 1.e-12
    e = 1.e-9
    assert t._ao2_drive_for(t._ao2_rf_more(A.AO2_SQUARE) + e) == pytest.approx(A.AO2_SQUARE, abs=1.e-6)     # no step
    top, edge = t._ao2_rf_more(A.AO2_CAP), t._ao2_rf_more(A.AO2_SQUARE)
    assert (top - edge) * A.AO2_REF**2 == pytest.approx(A.RF_ABOVE * (A.AO2_CAP**2 - A.AO2_SQUARE**2))
    t.ao2_drive_start()
    a = [t.shot(t_low=.35) for _ in range(300)]
    assert A.AO2_SQUARE < a[-1] < A.AO2_CAP
    assert t.ao2_book[3] == pytest.approx(t.ao2_book[2], rel=.06)


@pytest.mark.parametrize("kw", [dict(on=0), dict(amplitude=.40)])
def test_switched_off_or_another_amplitude_writes_nothing(kw):
    t = Tweezer(**kw)
    t.ao2_drive_start()
    a = t.ao2_dds.amplitude
    assert [t.shot() for _ in range(5)] == [a] * 5
    t.ao2_drive_stop()
    assert t.ao2_dds.written == [] and t.ao2_dds._amplitude_default == a


def test_without_the_tweezer_the_drive_stays():
    t = Tweezer()
    t.ao2_drive_start()
    for _ in range(5):
        t.shot(tweezer=False)
    assert t.ao2_dds.written == []


def test_a_tweezer_left_on_or_a_failed_shot_goes_back_to_ref():
    for kw in (dict(off=False), dict(fail=True)):
        t = Tweezer()
        t.ao2_drive_start()
        assert t.shot() > A.AO2_REF
        assert t.shot(**kw) == A.AO2_REF
        assert t.ao2_balance == 0.


def test_an_experiment_that_sets_ao2_itself_is_left_alone():
    t = Tweezer()
    t.ao2_drive_start()
    t.shot()
    t.ao2_dds.set_dds(.42)
    t.ao2_drive_shot_done()
    n = len(t.ao2_dds.written)
    assert not t.ao2_counting and t.ao2_dds._amplitude_default == A.AO2_REF
    t.shot()
    assert len(t.ao2_dds.written) == n


def test_a_ramp_back_to_pid1_ends_the_count():
    t = Tweezer()
    t.ao2_drive_start()
    t._ao2_on()
    t._ao2_ramp_begin(8., True)
    Clock.t += .1
    t._ao2_ramp_end(3.5, True)
    t._ao2_ramp_begin(.05, False)
    Clock.t += 1.
    t._ao2_off()
    t.ao2_lit = False
    t.ao2_drive_shot_done()
    assert t.ao2_book[1] == pytest.approx(.1)


@pytest.mark.parametrize("on", [0, 1])
def test_a_default_set_by_the_experiment_is_kept(on):
    t = Tweezer(on=on)
    t.ao2_drive_start()
    t.ao2_dds._amplitude_default = .42                      # the amplitude itself is still .45
    t.ao2_drive_shot_done()
    t.shot()
    t.ao2_drive_stop()
    assert not t.ao2_counting and t.ao2_dds._amplitude_default == .42 and t.ao2_dds.written == []


@pytest.mark.parametrize("dark", [.1, .5, 2., 5., 45.])
def test_the_drive_does_not_jump_for_any_time_without_the_tweezer(dark):
    t = Tweezer()
    t.ao2_drive_start()
    a = [t.shot(dark=dark) for _ in range(60)][30:]
    assert max(a) - min(a) < 1.e-3


def test_new_slack_after_the_calculation_and_before_the_write():
    t = Tweezer()
    t.ao2_drive_start()
    order = []
    t.core.break_realtime = lambda: order.append("slack")
    write = t.ao2_dds.set_dds
    t.ao2_dds.set_dds = lambda amplitude: (order.append("write"), write(amplitude))
    t.shot()
    assert order == ["slack", "write"]


def test_a_late_write_at_the_end_of_the_run_stops_nothing(monkeypatch):
    import kexp.base.base as module
    monkeypatch.setattr(module, "aprint", lambda *a: log.append("message"))
    monkeypatch.setattr(module, "delay", lambda t: log.append("delay"))
    log = []

    class Expt:
        def __init__(self, name=""):
            self.name = name

        def __getattr__(self, k):
            return Expt(f"{self.name}.{k}".lstrip("."))

        def __call__(self, *a, **k):
            log.append(self.name)
            if self.name == "tweezer.ao2_drive_stop":
                raise RuntimeError("late")
    expt = Expt()
    expt.ry_980 = expt.ry_405 = SimpleNamespace(_used=False)
    expt._setup_awg = expt.mot_preload = True
    Base.post_scan.artiq_embedded.function(expt)
    assert [n for n in log if n != "core.break_realtime"] == [
        "delay", "tweezer.ao2_drive_stop", "message", "tweezer.reset_awg", "mot_preload_off", "background_field"]


def test_a_failed_write_still_ends_the_count():
    t = Tweezer()
    t.ao2_drive_start()
    t.shot()

    def late(amplitude):
        raise RuntimeError("late")
    t.ao2_dds.set_dds = late
    with pytest.raises(RuntimeError):
        t.ao2_drive_stop()
    assert not t.ao2_counting and t.ao2_dds._amplitude_default == A.AO2_REF


EXPT = """
from artiq.experiment import *
from kexp import Base
import numpy as np

class AO2DriveCompile(EnvExperiment, Base):
    def prepare(self):
        Base.__init__(self, setup_camera=False, suppress_live_od=True, save_data=False)
        self.xvar('t_tof', np.linspace(1.e-3, 2.e-3, 2))
        self.finish_prepare(shuffle=False)

    @kernel
    def scan_kernel(self):
        self.tweezer.on()
        self.tweezer.ramp(t=1.e-3, v_start=0., v_end=1.)
        self.tweezer.off()

    @kernel
    def run(self):
        self.init_kernel()
        self.scan()
"""


@harness.pytestmark
def test_a_scan_with_the_tweezer_compiles(monkeypatch, tmp_path):
    monkeypatch.setattr(harness, "EXPT", EXPT)
    cls, exp, device_mgr = harness._build(monkeypatch, tmp_path)
    try:
        assert exp.p.ao2_self_correct == 1
        harness._compile(cls, exp)
    finally:
        device_mgr.close_devices()
