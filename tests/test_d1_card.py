"""The D1 gray molasses card end to end, without hardware: the real card, the
real op code and the real DDS / DAC_CH kernel methods run on the host against
a recording fake AD9910 and Zotino; the channel states come back as the
monitor writes them back."""
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from kexp.config.composite_devices import D1_GM
from kexp.config.dac_id import dac_frame
from kexp.config.dds_id import dds_frame
from kexp.config.expt_params import ExptParams
from waxx.control.artiq.DDS import DDS
from waxx.util.device_state import composite as cmp
from waxx.util.guis import composite_panel as cp, qt_upkeep

BEAMS = {"c": ("d1_3d_c", "vva_d1_3d_c"), "r": ("d1_3d_r", "vva_d1_3d_r")}


class HostCore:
    """Runs a kernel as plain Python."""
    def run(self, function, args, kwargs):
        return function.artiq_embedded.function(*args, **kwargs)


class Switch:
    level = 0

    def on(self):
        self.level = 1

    def off(self):
        self.level = 0


class AD9910:
    """What the chip holds."""
    def __init__(self):
        self.sw, self.freq, self.amp = Switch(), None, None

    def frequency_to_ftw(self, f):
        return round(f * 2**32 / 1e9)

    def ftw_to_frequency(self, ftw):
        return ftw * 1e9 / 2**32

    def amplitude_to_asf(self, a):
        return round(a * 0x3ffe)

    def asf_to_amplitude(self, asf):
        return asf / 0x3ffe

    def turns_to_pow(self, t):
        return round(t * 0x10000)

    def pow_to_turns(self, p):
        return p / 0x10000

    def set_mu(self, ftw=0, pow_=0, asf=0, ref_time_mu=0):
        self.freq, self.amp = self.ftw_to_frequency(ftw), self.asf_to_amplitude(asf)


class Zotino:
    def __init__(self):
        self.pending, self.out = {}, {}

    def write_dac(self, ch, v):
        self.pending[ch] = v

    def load(self):
        self.out.update(self.pending)


class Bench:
    """The monitor's kernel side for the two D1 beams."""

    def __init__(self, params):
        core, self.zotino = HostCore(), Zotino()
        self.dac = dac_frame(expt_params=params)
        self.dds = dds_frame(expt_params=params, dac_frame_obj=self.dac)
        self.dac.core, self.dac.dac_device = core, self.zotino
        for dac in self.dac.dac_ch_list:
            dac.core, dac.dac_device = core, self.zotino
        for dds in self.dds.dds_list:
            dds.core, dds.dds_device = core, AD9910()
            dds._ftw = dds.dds_device.frequency_to_ftw(dds.frequency)
            dds._asf = dds.dds_device.amplitude_to_asf(dds.amplitude)
            dds.dds_device.set_mu(ftw=dds._ftw, asf=dds._asf)
        for dds_name, dac_name in BEAMS.values():       # as a finished run leaves them
            getattr(self.dds, dds_name).off()

        def switch_d1_3d(state):
            for dds_name, _ in BEAMS.values():
                getattr(getattr(self.dds, dds_name), "on" if state else "off")(dac_load=False)
            self.dac.load()
        self.expt = SimpleNamespace(monitor=SimpleNamespace(t_op_slack=0.), dds=self.dds, dac=self.dac,
                                    switch_d1_3d=switch_d1_3d)
        self.table = cmp.OpTable([D1_GM])

    def config(self):
        """The state file after the monitor's write-back."""
        cfg = {"dds": {}, "dac": {}, "ttl": {}}
        for dds_name, dac_name in BEAMS.values():
            d = getattr(self.dds, dds_name)
            cfg["dds"][dds_name] = {"frequency": d.frequency, "amplitude": d.amplitude,
                                    "v_pd": d.v_pd, "sw_state": d.sw_state}
            cfg["dac"][dac_name] = {"voltage": getattr(self.dac, dac_name).v}
        return cfg

    def run(self, op, args):
        entry = self.table.get(op)
        packed = list(entry.pack(args))
        scope = {"delay": lambda t: None}
        body = "\n".join("    " + line for line in entry.body.splitlines())
        exec(f"def op({', '.join(cmp.KERNEL_PARAMS)}):\n{body}", scope)
        scope["op"](self.expt, *packed)

    def light(self, beam):
        """(on, detuning in linewidths, VVA volts) at the hardware."""
        dds = getattr(self.dds, BEAMS[beam][0])
        chip = dds.dds_device
        return (chip.sw.level, None if chip.freq is None else dds.frequency_to_detuning(chip.freq),
                self.zotino.out.get(getattr(self.dac, BEAMS[beam][1]).ch))


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class Tab:
    """The Composite tab over the bench: a click runs on it."""

    def __init__(self, params):
        self.bench = Bench(params)
        self.panel = cp.CompositePanel([D1_GM], params=params, start_sender=False,
                                       frames=SimpleNamespace(dds=self.bench.dds, dac=self.bench.dac))
        self.card = self.panel.cards[0]
        self.sync()

    def sync(self):
        self.panel.set_config(self.bench.config())
        self.panel.refresh()

    def click(self, key):
        args, _, checks = self.card.collect(key)
        assert not [c for c in checks if c.is_error]
        self.bench.run(f"d1_gm.{key}", args)
        for name in args:
            self.card.editors[name].mark_clean()
        self.sync()

    def type(self, field, value):
        self.card.editors[field].set_value(value, dirty=True)


@pytest.fixture
def tab(qapp, monkeypatch):
    store = {}
    monkeypatch.setattr(cp, "_settings", lambda: SimpleNamespace(
        value=lambda k, d=None, **kw: store.get(k, d), setValue=store.__setitem__))
    monkeypatch.setattr(qt_upkeep, "_WHEEL_GUARD", None)
    monkeypatch.setitem(DDS.update_phase_at_set.artiq_embedded.function.__globals__, "now_mu", lambda: 0)
    t = Tab(ExptParams())
    yield t
    t.panel.shutdown()


def test_turn_on_after_a_run_gives_light(tab):
    p = tab.panel.params
    tab.click("on")
    assert tab.bench.light("c") == (1, pytest.approx(p.detune_d1_c_gm, abs=.01), pytest.approx(p.v_pd_d1_c_gm, abs=1e-3))
    assert tab.bench.light("r") == (1, pytest.approx(p.detune_d1_r_gm, abs=.01), pytest.approx(p.v_pd_d1_r_gm, abs=1e-3))


def test_off_then_on_goes_back_to_the_values_last_sent(tab):
    tab.type("v_c", 1.9)
    tab.type("det_c", 6.)
    tab.click("on")
    tab.click("off")
    assert tab.bench.light("c")[0] == 0 and tab.bench.light("c")[2] == 0.
    tab.click("on")
    assert tab.bench.light("c") == (1, pytest.approx(6., abs=.01), pytest.approx(1.9))


def test_set_changes_beams_that_are_on(tab):
    tab.click("on")
    tab.type("det_r", 5.)
    tab.type("v_r", 1.2)
    tab.click("set")
    assert tab.bench.light("r") == (1, pytest.approx(5., abs=.01), pytest.approx(1.2))
    assert tab.card.editors["det_r"].value() == pytest.approx(5., abs=.01)
    assert tab.card.editors["v_r"].value() == pytest.approx(1.2)


def test_a_fresh_card_offers_the_defaults_while_the_vvas_are_at_zero(tab):
    p = tab.panel.params
    assert tab.bench.config()["dds"]["d1_3d_c"]["v_pd"] == 0.
    assert tab.card.editors["v_c"].value() == pytest.approx(p.v_pd_d1_c_gm, abs=1e-3)
    assert "cooler 0.000 V, repump 0.000 V" in tab.card.readouts[0][1].text()


def test_the_field_still_follows_a_vva_set_elsewhere(tab):
    tab.click("on")
    tab.bench.dds.d1_3d_c.update_dac_setpoint(3.3)
    tab.sync()
    assert tab.card.editors["v_c"].value() == pytest.approx(3.3)


def test_one_beam_on_and_off_from_its_lamp(tab):
    p = tab.panel.params
    cooler, repump = D1_GM.lamps
    tab.click(cooler.click_op(False))
    assert tab.bench.light("c")[0] == 1 and tab.bench.light("c")[2] == pytest.approx(p.v_pd_d1_c_gm, abs=1e-3)
    assert tab.bench.light("r")[0] == 0 and tab.bench.light("r")[2] == 0.
    tab.click(repump.click_op(False))
    tab.click(cooler.click_op(True))
    assert tab.bench.light("c")[0] == 0 and tab.bench.light("c")[2] == 0.
    assert tab.bench.light("r")[0] == 1 and tab.bench.light("r")[2] == pytest.approx(p.v_pd_d1_r_gm, abs=1e-3)
