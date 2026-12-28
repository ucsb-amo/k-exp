"""A coil current above what the supply's DAC channel can be set to stops the run.

It used to be skipped (a ramp) or replaced by 0 V (a set), with only a printed
line, while the coil recorded the asked-for current as flowing. Now
Base.check_coil_currents refuses it before a run id is used and before every
shot, and a coil asked for it in the sequence goes to 0 A and raises, which
Scanner turns into the safe state and the end of the run.

Host only, on fake channels; one test prepares a real experiment offline."""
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

import test_abort_state_compiles as harness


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
        self.not_played = self._recording = False       # nothing is recorded here, see test_coil_over_limit_recorded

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

    def supply(self, coil):
        """[(t, commanded supply current)]"""
        return [(t, coil.supply_vdac_to_current(v)) for t, ch, v in self.zotino.writes
                if ch == coil.i_control_dac.ch]

    def peak(self, coil, name, tau):
        """The highest coil current so far, on a 0.1 ms grid. The supply lags its command by tau; with the servo on the
        coil takes its set point, or what the supply gives if that is less."""
        ev = [(t, "supply" if ch == coil.i_control_dac.ch else "servo", v) for t, ch, v in self.zotino.writes
              if ch in (coil.i_control_dac.ch, coil.pid_dac.ch)]
        ev += [(t, "on", s) for t, n, s in self.ttl_events if n == name + "_pid"]
        ev.sort(key=lambda e: e[0])
        cmd, servo, on, supply, highest, k = 0., 0., 0, 0., 0., 0
        step = 100000
        for t in range(0, self.timeline.t + 200000000, step):
            while k < len(ev) and ev[k][0] <= t:
                what, v = ev[k][1:]
                if what == "supply":
                    cmd = coil.supply_vdac_to_current(v)
                elif what == "servo":
                    servo = coil.pid_vdac_to_current(v)
                else:
                    on = v
                k += 1
            supply = cmd + (supply - cmd) * math.exp(-step * 1.e-9 / tau)
            highest = max(highest, min(supply, servo) if on else supply)
        return highest


@pytest.fixture
def m():
    old = language_core._time_manager
    yield Machine()
    language_core.set_time_manager(old)


def _check(m, scanned=(), **params):
    m.params = SimpleNamespace(**params)
    m.scan_xvars = [SimpleNamespace(key=k, values=v) for k, v in scanned]
    m.check_coil_currents()


def test_the_limits_are_those_of_the_dac_channels(m):
    m.outer_coil.i_control_dac.max_v = 7.
    assert m.outer_coil.max_supply_current() == pytest.approx(356.6, abs=0.1)
    assert m.inner_coil.max_supply_current() == pytest.approx(169.8, abs=0.1)


def test_currents_among_the_params_are_checked(m):
    m.outer_coil.i_control_dac.max_v = 7.
    _check(m, i_mot=23., i_magtrap_init=92., i_hf_raman=182., i_note="none", frequency_x=1.e9)
    _check(m, scanned=[("i_hf_lightsheet_evap1_current", [184., 220.])], i_hf_raman=182.)
    with pytest.raises(ValueError, match="i_hf_raman = 400 A .* outer coil"):
        _check(m, i_hf_raman=400.)
    with pytest.raises(ValueError, match="i_magtrap_init = 175 A .* inner coil"):
        _check(m, i_magtrap_init=175.)
    with pytest.raises(ValueError, match="i_evap1_current = 380 A"):
        _check(m, scanned=[("i_evap1_current", [180., 380.])], i_evap1_current=180.)


def test_counters_and_indices_are_not_currents(m):
    m.outer_coil.i_control_dac.max_v = 7.
    _check(m, scanned=[("i_beatlock_ff_sweep", [0, 1000])], i_shot=1000, i_sg=1000, i_beatlock_ff_sweep=0)


class Odd:
    """A value numpy cannot take."""
    def __array__(self, *args, **kwargs):
        raise RuntimeError("no array")


def test_an_odd_value_does_not_stop_the_run_nor_hide_another(m, capsys):
    m.outer_coil.i_control_dac.max_v = 7.
    odd = dict(i_hf_a=Odd(), i_hf_b=10**400, i_hf_c=None, i_hf_d=[], i_hf_e=[[1.], [2., 3.]], i_hf_f=float("nan"),
               i_hf_g=lambda: 0, i_hf_h={}, i_hf_i=1j)
    _check(m, **odd)
    with pytest.raises(ValueError, match="i_hf_raman = 400 A"):
        _check(m, **odd, i_hf_raman=400.)
    assert capsys.readouterr().out == ""


def test_a_check_that_fails_does_not_stop_the_run(m, capsys):
    m.outer_coil.i_control_dac = SimpleNamespace()          # another coil object, without a DAC limit
    for _ in range(3):
        _check(m, i_hf_raman=182.)
    printed = capsys.readouterr().out
    assert printed.count("\n") == 1 and "currents not checked before the shot (AttributeError)" in printed


def test_every_library_current_is_checked(m):
    m.outer_coil.i_control_dac.max_v = 7.
    keys = [k for k in vars(ExptParams()) if k.startswith("i_")]
    assert len(keys) > 10
    for key in keys:
        with pytest.raises(ValueError, match=key + " = 400 A"):
            _check(m, **{key: 400.})


def test_the_library_params_pass(m):
    m.outer_coil.i_control_dac.max_v = 7.
    _check(m, **{k: v for k, v in vars(ExptParams()).items() if k.startswith("i_")})


@harness.pytestmark
def test_a_run_is_refused_in_prepare_and_before_a_shot(monkeypatch, tmp_path):
    good = harness.EXPT
    monkeypatch.setattr(harness, "EXPT", good.replace(
        "        self.finish_prepare", "        self.p.i_hf_raman = 400.\n        self.finish_prepare"))
    with pytest.raises(ValueError, match="i_hf_raman = 400 A"):
        harness._build(monkeypatch, tmp_path)
    monkeypatch.setattr(harness, "EXPT", good)
    cls, exp, device_mgr = harness._build(monkeypatch, tmp_path)
    try:
        exp.update_params_from_xvars()
        exp.compute_new_derived = lambda: setattr(exp.params, "i_hf_raman", 400.)
        with pytest.raises(ValueError, match="i_hf_raman = 400 A"):
            exp.update_params_from_xvars()
    finally:
        device_mgr.close_devices()


@pytest.mark.parametrize("ask", [
    lambda c: c.ramp_supply(t=0.05, i_end=400., n_steps=100),
    lambda c: c.ramp_supply(t=0.05, i_start=400., i_end=0., n_steps=100),
    lambda c: c.set_supply(400.),
    lambda c: c.start_pid(280.),                    # its overhead passes the limit
    lambda c: c.ramp_pid(t=0.05, i_end=420., n_steps=100),
    lambda c: c.set_pid(420.),
], ids=["ramp up", "ramp start", "set", "servo overhead", "servo ramp", "servo set"])
def test_a_coil_asked_for_too_much_goes_to_zero_and_raises(m, ask):
    c = m.outer_coil
    c.i_control_dac.max_v = 7.
    c.on()
    c.set_voltage()
    c.ramp_supply(t=0.05, i_start=0., i_end=182., n_steps=100)
    with pytest.raises(ValueError):
        ask(c)
    assert m.supply(c)[-1][1] == pytest.approx(0.)
    assert c.i_supply == 0. and c.i_pid == 0. and not c.pid_on and c.pid_ttl.state == 0
    assert max(i for _, i in m.supply(c)) <= c.max_supply_current() + 1.e-6
    assert not c.cached_off()           # the switch is closed: the full reset still runs
    n = len(m.supply(c))
    m.reset_coils()
    assert max(i for _, i in m.supply(c)[n:]) == pytest.approx(0.)
    assert c.igbt_ttl.state == 0


@pytest.mark.parametrize("tau", [15.e-3, 20.e-3, 35.e-3])
@pytest.mark.parametrize("ask", [
    lambda c: c.set_supply(400.),
    lambda c: c.set_pid(420.),
    lambda c: c.ramp_pid(t=0.05, i_end=420., n_steps=100),
    lambda c: c.ramp_supply(t=0.05, i_end=400., n_steps=100),
], ids=["set", "servo set", "servo ramp", "supply ramp"])
def test_a_refusal_with_the_servo_on_gives_no_current_peak(m, ask, tau):
    """With the servo at 182 A the supply stands at 255 A. Were the servo switched off before the supply has fallen, all
    of that would go through the coil."""
    c = m.outer_coil
    c.i_control_dac.max_v = 7.
    c.on()
    c.set_voltage()
    c.ramp_supply(t=0.1, i_start=0., i_end=182., n_steps=100)
    language_core.delay(0.3)
    c.start_pid()
    language_core.delay(0.3)
    with pytest.raises(ValueError):
        ask(c)
    m.reset_coils()
    assert m.peak(c, "outer", tau) < 183.
    assert c.igbt_ttl.state == 0 and c.i_supply == 0.


@pytest.mark.parametrize("tau", [15.e-3, 20.e-3, 35.e-3])
@pytest.mark.parametrize("ask", [
    lambda c: c.ramp_pid(t=0.05, i_start=420., i_end=0., n_steps=100),
    lambda c: c.ramp_supply(t=0.05, i_start=400., i_end=0., n_steps=100),
], ids=["servo ramp", "supply ramp"])
def test_a_refusal_whose_own_write_fails_keeps_the_true_currents(m, ask, tau):
    """The refused start current must not get into the cache: the coil reset would act on it."""
    c = m.outer_coil
    c.i_control_dac.max_v = 7.
    c.on()
    c.set_voltage()
    c.ramp_supply(t=0.1, i_start=0., i_end=182., n_steps=100)
    language_core.delay(0.3)
    c.start_pid()
    language_core.delay(0.3)
    i_supply = c.i_supply
    m.zotino.fail_after(0)
    with pytest.raises(RTIOUnderflow):
        ask(c)
    assert c.i_pid == pytest.approx(182.) and c.i_supply == i_supply
    m.reset_coils()
    # (reset_coils itself gives up to 198 A when the servo goes off at 20 ms lag, as after every shot)
    assert m.peak(c, "outer", tau) < 215.
    assert c.igbt_ttl.state == 0 and c.i_supply == 0.


def test_a_current_within_the_limit_is_unchanged(m):
    c = m.outer_coil
    c.i_control_dac.max_v = 7.
    c.ramp_supply(t=0.05, i_start=0., i_end=194., n_steps=100)
    assert c.i_supply == 194. and len(m.supply(c)) == 100
    for i in (182., 210.):          # 210 A: the highest set point allowed for the outer coil
        c.start_pid(i)
        assert c.pid_on and c.i_supply == pytest.approx(i * 1.4)
