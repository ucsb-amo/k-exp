"""A shot that fails around `with self.dac.record():` ... `self.dac.play()` must not make the cleanup raise the current.

While recording, the coil's cache runs ahead of the hardware: it holds what was stored, not what was sent. The cleanup
then goes to 0 A at once, whether the shot fails while recording, before play(), or in the middle of play(). A ramp sent directly is protected as in test_coil_ramp_failure. The real coil, reset_coils and recorder run on
the host on the fakes of test_coil_ramp_failure."""
from types import SimpleNamespace

import numpy as np
import pytest
from artiq.experiment import RTIOUnderflow
from artiq.language import core as language_core

from waxx.control.artiq.zotino import Zotino

from test_coil_ramp_failure import FakeTTL, I_HF, _cleanup_keeps_the_current_down, m     # noqa: F401 (m is a fixture)

DAC_STEP = 0.02     # A, rounding of a set point read back from the DAC word


class FakeBus:
    """The Zotino's SPI bus: hands each word to the FakeZotino as (channel, volts)."""
    ref_period_mu = 8
    xfer_duration_mu = 1400

    def __init__(self, zotino):
        self.zotino = zotino

    def update_xfer_duration_mu(self, div, length):
        pass

    def write(self, word):
        self.zotino.write_dac(((word >> 24) & 0x3f) - 8, (((word >> 8) & 0xffff) - 32768) * 20. / 65536.)
        language_core.delay_mu(self.xfer_duration_mu)


class Recorder(Zotino):
    """The real recorder on the fake bus. `fail_store`: storing raises once that many events are recorded."""
    fail_store = None

    def __init__(self, m):
        parts = {"core": m.core, "spi": FakeBus(m.zotino), "ldac": FakeTTL(m.timeline, [], "ldac")}
        Zotino.__init__(self, SimpleNamespace(get=lambda name: parts[name]), "spi", ldac_device="ldac")
        self._block.core = m.core
        self._word = np.zeros(len(self._word), dtype=np.int64)      # Python does not wrap the words to 32 bits

    def _store(self, word):
        if self.fail_store is not None and self._n >= self.fail_store:
            raise ValueError("forced while recording")
        Zotino._store(self, word)


@pytest.fixture
def r(m):       # noqa: F811
    m.dac = Recorder(m)
    m.dac.dac_device = m.dac       # stands for the dac frame too
    for coil in (m.outer_coil, m.inner_coil):
        for ch in (coil.v_control_dac, coil.i_control_dac, coil.pid_dac):
            ch.dac_device = m.dac
    return m


def _run_and_fail(r, ramp, stage, k):
    """`ramp` recorded and played, failing at `stage`; k: events stored, or writes sent, before the failure."""
    with pytest.raises((RTIOUnderflow, ValueError)):
        r.dac.fail_store = k if stage == "recording" else None
        with r.dac.record():
            ramp(r.outer_coil)
        if stage == "between":
            raise ValueError("forced between the block and play()")
        r.zotino.fail_after(k)
        r.dac.play()
    r.dac.fail_store = None
    assert r.dac.not_played and not r.dac._recording


STAGES = [("recording", 0), ("recording", 1), ("recording", 101), ("between", 0),
          ("playing", 0), ("playing", 1), ("playing", 50), ("playing", 99)]


@pytest.mark.parametrize("stage, k", STAGES)
@pytest.mark.parametrize("i_start, i_end", [(I_HF, 0.), (194., 20.), (20., 194.)], ids=["to 0 A", "down", "up"])
def test_a_recorded_supply_ramp(r, i_start, i_end, stage, k):
    r.at_field(i_start)
    r.outer_coil.set_pid(194.)
    _run_and_fail(r, lambda c: c.ramp_supply(t=0.05, i_end=i_end, n_steps=100), stage, k)
    _cleanup_keeps_the_current_down(r, i_highest=DAC_STEP)
    assert not r.dac.not_played


@pytest.mark.parametrize("stage, k", STAGES)
@pytest.mark.parametrize("i_end", [20., 194.], ids=["down", "up"])
@pytest.mark.parametrize("both", [False, True], ids=["servo", "servo and supply"])
def test_a_recorded_servo_ramp(r, both, i_end, stage, k):
    r.at_field()
    r.outer_coil.start_pid()
    language_core.delay(0.3)
    if both:
        _run_and_fail(r, lambda c: c.ramp_pid_and_supply(0.05, i_end, 100), stage, k)
    else:
        _run_and_fail(r, lambda c: c.ramp_pid(t=0.05, i_end=i_end, n_steps=100), stage, k)
    _cleanup_keeps_the_current_down(r, i_highest=DAC_STEP)


def test_the_full_reset_without_a_recording(r):
    r.at_field()
    r.outer_coil.start_pid()
    language_core.delay(0.3)
    # 3.3 A at the opening is what this lag model gives for the full reset from 182 A on the servo
    _cleanup_keeps_the_current_down(r, i_highest=I_HF + DAC_STEP, i_open=3.6)


@pytest.mark.parametrize("n_done", [1, 50, 99])
def test_a_direct_ramp_before_play(r, n_done):
    """A ramp sent directly between the block and play() fails part-way: 0 A at once."""
    r.at_field()
    with r.dac.record():
        r.inner_coil.set_supply(0.)
    r.zotino.fail_after(n_done)
    with pytest.raises(RTIOUnderflow):
        r.outer_coil.ramp_supply(t=0.05, i_end=0., n_steps=100)
    _cleanup_keeps_the_current_down(r, i_highest=DAC_STEP)


@pytest.mark.parametrize("n_done", [1, 50, 99])
def test_a_direct_ramp_after_play(r, n_done):
    """All is sent, so the cache counts, and it holds the ramp's lower end."""
    r.at_field()
    with r.dac.record():
        r.outer_coil.ramp_supply(t=0.05, i_end=194., n_steps=100)
    r.dac.play()
    r.outer_coil.set_pid(194.)
    r.zotino.fail_after(n_done)
    with pytest.raises(RTIOUnderflow):
        r.outer_coil.ramp_supply(t=0.05, i_end=20., n_steps=100)
    _cleanup_keeps_the_current_down(r, i_highest=20. + DAC_STEP)


@pytest.mark.parametrize("n_done", [0, 1, 20])
def test_a_second_failure_inside_the_cleanup(r, n_done):
    r.at_field()
    _run_and_fail(r, lambda c: c.ramp_supply(t=0.05, i_end=0., n_steps=100), "playing", 50)
    r.zotino.fail_after(n_done)
    with pytest.raises(RTIOUnderflow):
        r.reset_coils()
    _cleanup_keeps_the_current_down(r, i_highest=DAC_STEP)


def test_a_played_ramp_is_unchanged(r):
    r.at_field()
    c = r.outer_coil
    n = len(r.supply(c))
    with r.dac.record():
        c.ramp_supply(t=0.05, i_end=100., n_steps=100)
    assert len(r.supply(c)) == n
    r.dac.play()
    ramp = [i for _, i in r.supply(c)[n:]]
    assert len(ramp) == 100 and ramp[-1] == pytest.approx(100., abs=DAC_STEP)
    assert c.i_supply == 100. and not r.dac.not_played
