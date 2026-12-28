"""A coil ramp that fails part-way must not make the cleanup bring the current back.

igbt_magnet caches the current it commands. A failed ramp used to leave the
cache at the ramp's START, so after a failed ramp down Control.reset_coils
commanded the high current again. While a ramp runs the cache now holds the
lower of its two ends.

The real coil and reset_coils code runs on the host with a fake DAC, switch and
timeline. The coil current is modelled as a first-order lag behind the
commanded current. Nothing touches a device."""
import math
from types import SimpleNamespace

import pytest
from artiq.experiment import RTIOUnderflow
from artiq.language import core as language_core

from kexp.base.control import Control
from kexp.calibrations import magnets as cal
from kexp.config.expt_params import ExptParams
from kexp.control.big_coil import hbridge_magnet, igbt_magnet
from waxx.control.artiq.DAC_CH import DAC_CH
from waxx.control.artiq.TTL import TTL_OUT

TAU_SUPPLY = 20.e-3     # s, supply current behind its command
I_HF = 182.             # A


class Timeline:
    """artiq's time manager, 1 mu = 1 ns."""
    def __init__(self):
        self.t = 0

    def take_time(self, dt):
        self.t += int(round(dt * 1.e9))

    def take_time_mu(self, dt):
        self.t += int(dt)

    def get_time_mu(self):
        return self.t

    def set_time_mu(self, t):
        self.t = int(t)


class FakeCore:
    def run(self, fn, args, kwargs):
        return fn.artiq_embedded.function(*args, **kwargs)

    def break_realtime(self):
        pass

    def seconds_to_mu(self, t):
        return int(round(t * 1.e9))

    def mu_to_seconds(self, t):
        return t * 1.e-9


class FakeZotino:
    """Records (time, channel, volts); raises `exc` instead of write number `fail_at`."""
    # marks of Zotino.overlap(): nothing to do here
    def ramp_begin(self):
        pass

    def ramp_end(self):
        pass

    def not_in_overlap(self):
        pass

    def __init__(self, core, timeline):
        self.core, self.timeline = core, timeline
        self.writes, self.fail_at, self.exc = [], None, RTIOUnderflow
        self.not_played = False         # nothing is recorded here, see test_coil_ramp_failure_recorded

    def fail_after(self, n, exc=RTIOUnderflow):
        self.fail_at, self.exc = len(self.writes) + n, exc

    def write_dac(self, ch, v):
        if self.fail_at is not None and len(self.writes) == self.fail_at:
            self.fail_at = None
            raise self.exc("forced")
        self.writes.append((self.timeline.t, ch, v))

    def load(self):
        pass


class FakeTTL:
    def __init__(self, timeline, events, name):
        self.timeline, self.events, self.name = timeline, events, name

    def on(self):
        self.events.append((self.timeline.t, self.name, 1))

    def off(self):
        self.events.append((self.timeline.t, self.name, 0))


class Machine(Control):
    """Control with two coils on fake channels and nothing else."""
    def __init__(self):
        self.timeline = Timeline()
        language_core.set_time_manager(self.timeline)
        self.core = FakeCore()
        self.zotino = FakeZotino(self.core, self.timeline)
        self.dac = SimpleNamespace(dac_device=self.zotino)
        self.ttl_events = []
        self.mot_preload = False
        self.read_magnetometer_per_shot = True
        self.outer_coil = self._coil(igbt_magnet, "outer", 0, dict(
            slope_current_per_vdac_supply=cal.slope_i_transducer_per_v_setpoint_supply_outer,
            offset_current_per_vdac_supply=cal.offset_i_transducer_per_v_setpoint_supply_outer,
            slope_current_per_vdac_pid=cal.slope_i_transducer_per_v_setpoint_pid_outer,
            offset_current_per_vdac_pid=cal.offset_i_transducer_per_v_setpoint_pid_outer))
        self.inner_coil = self._coil(hbridge_magnet, "inner", 3, dict(
            slope_current_per_vdac_supply=cal.slope_i_per_v_setpoint_supply_inner))

    def _dac(self, ch):
        d = DAC_CH(ch, self.zotino)
        d.core = self.core
        d.max_voltage_error = lambda: None
        return d

    def _ttl(self, name):
        t = TTL_OUT(0)
        t.core, t.ttl_device = self.core, FakeTTL(self.timeline, self.ttl_events, name)
        return t

    def _coil(self, cls, name, ch, slopes):
        coil = cls(v_control_dac=self._dac(ch), i_control_dac=self._dac(ch + 1),
                   pid_dac=self._dac(ch + 2), pid_ttl=self._ttl(name + "_pid"),
                   igbt_ttl=self._ttl(name + "_igbt"), max_voltage=80.,
                   expt_params=ExptParams(), **slopes)
        coil.core = self.core
        return coil

    def supply(self, coil, t_from=0):
        """[(t, commanded supply current)] from t_from on."""
        return [(t, coil.supply_vdac_to_current(v)) for t, ch, v in self.zotino.writes
                if ch == coil.i_control_dac.ch and t >= t_from]

    def current(self, coil, t_end):
        """The coil current at t_end, lagging the command by TAU_SUPPLY."""
        i, t0, target = 0., 0, 0.
        for t, cmd in self.supply(coil) + [(t_end, None)]:
            if t > t_end:
                t, cmd = t_end, None
            i = target + (i - target) * math.exp(-(t - t0) * 1.e-9 / TAU_SUPPLY)
            t0 = t
            if cmd is None:
                return i
            target = cmd
        return i

    def currents_when_opened(self, coil, name, t_from):
        return [self.current(coil, t) for t, n, state in self.ttl_events
                if n == name + "_igbt" and state == 0 and t >= t_from]

    def at_field(self, i=I_HF):
        """Outer coil at i on the supply, after a shot that used the PID at I_HF."""
        c = self.outer_coil
        c.on()
        c.set_voltage()
        c.ramp_supply(t=0.1, i_start=0., i_end=i, n_steps=100)
        c.set_pid(I_HF)
        language_core.delay(0.5)


@pytest.fixture
def m():
    old = language_core._time_manager
    yield Machine()
    language_core.set_time_manager(old)


def _cleanup_keeps_the_current_down(m, i_highest, i_open=1.):
    t_fail = m.timeline.t
    n = len(m.supply(m.outer_coil))
    m.reset_coils()
    after = [i for _, i in m.supply(m.outer_coil)[n:]]
    assert max(after) <= i_highest + 1.e-6
    assert after[-1] == pytest.approx(0., abs=0.01)     # (a DAC step is 0.012 A)
    opened = m.currents_when_opened(m.outer_coil, "outer", t_fail)
    assert opened and max(abs(i) for i in opened) < i_open
    assert m.outer_coil.igbt_ttl.state == 0 and not m.outer_coil.pid_on


@pytest.mark.parametrize("exc", [RTIOUnderflow, ValueError])
@pytest.mark.parametrize("n_done", [1, 50, 99])
def test_a_failed_ramp_down_is_not_brought_back_up(m, n_done, exc):
    m.at_field()
    m.zotino.fail_after(n_done, exc)
    with pytest.raises(exc):
        m.outer_coil.ramp_supply(t=0.05, i_end=0., n_steps=100)
    assert m.outer_coil.i_supply == 0.
    _cleanup_keeps_the_current_down(m, i_highest=0.)


def test_a_failed_ramp_between_two_currents_goes_to_the_lower_one(m):
    m.at_field(194.)
    m.outer_coil.set_pid(194.)
    m.zotino.fail_after(80)
    with pytest.raises(RTIOUnderflow):
        m.outer_coil.ramp_supply(t=0.05, i_end=20., n_steps=100)
    _cleanup_keeps_the_current_down(m, i_highest=20.)


@pytest.mark.parametrize("n_done", [0, 1, 50, 99])
def test_a_failed_ramp_up_is_not_taken_for_a_coil_that_is_off(m, n_done):
    """The cache says 0 A (the ramp's start) while current may flow: the
    closed switch keeps cached_off False, and the switch opens only after the
    supply has been at 0 A long enough."""
    c = m.outer_coil
    c.set_pid(I_HF)                     # from an earlier shot
    c.on()
    c.set_voltage()
    m.zotino.fail_after(n_done)
    with pytest.raises(RTIOUnderflow):
        c.ramp_supply(t=0.1, i_start=0., i_end=I_HF, n_steps=100)
    assert c.i_supply == 0. and not c.cached_off()
    _cleanup_keeps_the_current_down(m, i_highest=0.)


def test_a_second_failure_inside_the_cleanup_ramp(m):
    """The cleanup's own ramp to 0 A fails: the safe state then runs reset_coils again."""
    m.at_field()
    m.zotino.fail_after(60)
    with pytest.raises(RTIOUnderflow):
        m.outer_coil.rampdown()
    _cleanup_keeps_the_current_down(m, i_highest=0.)


def test_a_failed_servo_ramp_down_is_not_brought_back_up(m):
    m.at_field()
    m.outer_coil.start_pid()
    m.zotino.fail_after(90)
    with pytest.raises(RTIOUnderflow):
        m.outer_coil.ramp_pid(t=0.05, i_end=20., n_steps=100)
    _cleanup_keeps_the_current_down(m, i_highest=20.)


def test_a_ramp_that_finishes_is_unchanged(m):
    c = m.outer_coil
    m.at_field()
    assert c.i_supply == I_HF
    n, t0 = len(m.supply(c)), m.timeline.t
    c.ramp_supply(t=0.05, i_end=100., n_steps=100)      # starts from the cache
    ramp = [i for _, i in m.supply(c)[n:]]
    assert len(ramp) == 100
    assert ramp[0] == pytest.approx(I_HF) and ramp[-1] == pytest.approx(100.)
    assert m.timeline.t - t0 == pytest.approx(80.e6, abs=1000)      # ramp + 30 ms
    assert c.i_supply == 100. and c.current_now() == 100.
    c.set_pid(100.)
    c.ramp_pid(t=0.05, i_end=120., n_steps=100)
    assert c.i_pid == 120.
