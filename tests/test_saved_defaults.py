"""Device Control's defaults from the saved expt_params.py, with the lab's real
params file and DDS / DAC frames (a copy is edited, never the file itself)."""
import inspect
import os

from kexp.config import expt_params
from kexp.util.guis.device_state_gui.saved_defaults import build_defaults, saved_defaults
from waxx.util.guis.saved_defaults import SavedDefaults


def test_reads_the_labs_file_and_matches_a_fresh_start():
    from kexp.config.dac_id import dac_frame
    from kexp.config.dds_id import dds_frame
    saved = saved_defaults()
    assert saved.path == expt_params.__file__
    assert saved.check(), saved.error
    dac = dac_frame()
    dds = dds_frame(dac_frame_obj=dac)
    assert [c.v for c in saved.value.dac.dac_ch_list] == [c.v for c in dac.dac_ch_list]
    for new, old in zip(saved.value.dds.dds_list, dds.dds_list):
        assert (new.key, new.frequency, new.amplitude, new.v_pd, new.transition, new.dac_ch) == \
            (old.key, old.frequency, old.amplitude, old.v_pd, old.transition, old.dac_ch)
    # the Composite tab's "adopt as default" text looks the source file up
    assert inspect.getsourcefile(type(saved.value.params)) == expt_params.__file__


def test_a_changed_param_reaches_the_dac_and_dds_defaults(tmp_path):
    copy = tmp_path / "expt_params.py"
    with open(expt_params.__file__, "rb") as f:
        source = f.read()
    copy.write_bytes(source)
    saved = SavedDefaults(copy, expt_params.__name__, build_defaults)
    assert saved.check(), saved.error
    before = saved.value
    # params used directly and as a detuning
    copy.write_bytes(source + (
        b"\r\n\r\n_init = ExptParams.__init__\r\ndef _changed(self):\r\n    _init(self)\r\n"
        b"    self.v_zshim_current += 0.1\r\n    self.amp_push += 0.01\r\n"
        b"    self.detune_push += 1.\r\nExptParams.__init__ = _changed\r\n"))
    os.utime(copy, (2e9, 2e9))
    assert saved.check(), saved.error
    after = saved.value
    assert abs(after.dac.zshim_current_control.v - before.dac.zshim_current_control.v - 0.1) < 1e-9
    assert abs(after.dds.push.amplitude - before.dds.push.amplitude - 0.01) < 1e-9
    assert after.dds.push.frequency != before.dds.push.frequency
    assert expt_params.ExptParams().amp_push == before.params.amp_push     # the import is untouched


def test_the_d1_card_has_one_button_for_all_four_defaults():
    from kexp.config.composite_devices import D1_GM
    from waxx.util.device_state.composite import Context
    names = [n for row in D1_GM.layout for n in getattr(row, "defaults", ())]
    assert names == ["det_c", "det_r", "v_c", "v_r"]
    p = expt_params.ExptParams()
    assert [D1_GM.get_field(n).default_value(Context({}, p, None)) for n in names] == \
        [p.detune_d1_c_gm, p.detune_d1_r_gm, p.v_pd_d1_c_gm, p.v_pd_d1_r_gm]
