"""A coil current above the limit, asked for inside `with self.dac.record():`.

Nothing of the refused ramp is stored, and the supply's 0 A goes out at once: only recorded, it would never be played,
and the servo would go off with the supply still above its set point. The real coil, reset_coils and recorder run on
the host on the fakes of test_coil_over_limit."""
from types import SimpleNamespace

import numpy as np
import pytest
from artiq.language import core as language_core

from waxx.control.artiq.zotino import Zotino

from test_coil_over_limit import FakeTTL, m     # noqa: F401 (m is a fixture)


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


def recorder(m):
    """The real recorder on the fake bus, as the DAC of both coils."""
    parts = {"core": m.core, "spi": FakeBus(m.zotino), "ldac": FakeTTL(m.timeline, [], "ldac")}
    dac = Zotino(SimpleNamespace(get=lambda name: parts[name]), "spi", ldac_device="ldac")
    dac._block.core = m.core
    dac._word = np.zeros(len(dac._word), dtype=np.int64)        # Python does not wrap the words to 32 bits
    for coil in (m.outer_coil, m.inner_coil):
        for ch in (coil.v_control_dac, coil.i_control_dac, coil.pid_dac):
            ch.dac_device = dac
    return dac


@pytest.fixture
def r(m):       # noqa: F811
    """The outer coil at 182 A, everything played."""
    m.dac = recorder(m)
    m.dac.dac_device = m.dac       # stands for the dac frame too
    c = m.outer_coil
    c.i_control_dac.max_v = 7.
    c.on()
    c.set_voltage()
    c.ramp_supply(t=0.1, i_start=0., i_end=182., n_steps=100)
    language_core.delay(0.3)
    return m


@pytest.mark.parametrize("tau", [15.e-3, 20.e-3, 35.e-3])
@pytest.mark.parametrize("servo", [False, True], ids=["servo off", "servo on"])
@pytest.mark.parametrize("ask", [
    lambda c: c.ramp_supply(t=0.05, i_end=400., n_steps=100),
    lambda c: c.ramp_supply(t=0.05, i_start=400., i_end=0., n_steps=100),
    lambda c: c.ramp_pid(t=0.05, i_end=420., n_steps=100),
    lambda c: c.ramp_pid_and_supply(0.05, 420., 100),
    lambda c: c.ramp_pid_and_supply(0.05, 280., 100),       # its overhead passes the limit
    lambda c: c.set_supply(400.),
    lambda c: c.set_pid(420.),
], ids=["ramp up", "ramp start", "servo ramp", "both", "both, overhead", "set", "servo set"])
def test_a_refusal_while_recording(r, ask, servo, tau):
    c = r.outer_coil
    c.set_pid(182.)
    if servo:
        c.start_pid()
        language_core.delay(0.3)
    stored = []
    with pytest.raises(ValueError, match="coil current of"):
        with r.dac.record():
            c.set_supply(c.i_supply)
            stored.append(r.dac._n)
            ask(c)
    assert r.dac._n == stored[0]
    assert r.supply(c)[-1][1] == pytest.approx(0., abs=0.02) and not r.dac._recording
    assert c.i_supply == 0. and c.i_pid == 0. and not c.pid_on and c.pid_ttl.state == 0
    r.reset_coils()
    assert r.peak(c, "outer", tau) < 183. and c.igbt_ttl.state == 0


def test_the_inner_coils_refusal_keeps_what_the_outer_one_really_has(r):
    """199 A is recorded for the outer coil and never sent: the reset must not take it for real."""
    c = r.outer_coil
    c.set_pid(199.)
    r.inner_coil.i_control_dac.max_v = 7.
    n = len(r.supply(c))
    with pytest.raises(ValueError, match="coil current of"):
        with r.dac.record():
            c.ramp_supply(t=0.05, i_end=199., n_steps=100)
            r.inner_coil.set_supply(400.)
    assert r.dac.not_played
    r.reset_coils()
    assert max(i for _, i in r.supply(c)[n:]) < 182.1 and c.igbt_ttl.state == 0


def test_a_recorded_ramp_within_the_limit_is_played_unchanged(r):
    c = r.outer_coil
    n = len(r.supply(c))
    with r.dac.record():
        c.ramp_supply(t=0.05, i_end=194., n_steps=100)
    assert len(r.supply(c)) == n
    r.dac.play()
    assert len(r.supply(c)) == n + 100 and r.supply(c)[-1][1] == pytest.approx(194., abs=0.02)
    assert not r.dac.not_played
