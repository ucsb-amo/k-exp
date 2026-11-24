"""Beat lock feed-forward map (kexp.calibrations.beatlock,
kexp.analysis.beatlock_feed_forward, kexp.control.imaging_beat_lock,
Image.set_beatlock_offset, experiments/calibration/beatlock_feed_forward_*.py).

Host-only: the fit recovers a known model from synthetic data shaped like the
experiment's containers; exclusions and flags; the write-back on a temp copy of
the calibration file (the real file is never touched); the kernel map function
with the written constants.

Compile (skipped without %db% / %code%): both experiments and a sequence
calling set_imaging_detuning (DDS + feed-forward) type-check with ARTIQ's compiler (no core
connection; feedback_compile_harness).
"""
import math
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import kexp.analysis.beatlock_feed_forward as bff
import kexp.calibrations.beatlock as bl

LO, HI, NSET = 0.45e9, 1.80e9, 28
PROBE = 0.1
A_TRUE = np.array([1.2, -2.5])   # servo V: a line in x (the map is linear since 2026-11-23)
G_TRUE = -3.0                                # servo V per ff V


@pytest.fixture
def cal_file(tmp_path, monkeypatch):
    path = tmp_path / "beatlock.py"
    shutil.copy(bl.__file__, path)
    monkeypatch.setattr(bff, "calibration_file", lambda: path)
    return path


def _steps():
    up = np.linspace(LO, HI, NSET)
    offs = np.concatenate([up, up[::-1]])
    dirs = np.concatenate([np.ones(NSET), -np.ones(NSET)])
    probes = np.array([0., PROBE, -PROBE])
    return np.repeat(offs, 3), np.repeat(dirs, 3), np.tile(probes, offs.size)


def _fake_ad(n_shots=3, noise=2.e-3, hysteresis=0., rail_at=None, untaken_last=0, seed=1):
    rng = np.random.default_rng(seed)
    f, d, v = _steps()
    n = f.size
    fc, fh = 0.5 * (LO + HI), 0.5 * (HI - LO)
    x = (f - fc) / fh
    s = np.polyval(A_TRUE[::-1], x) + G_TRUE * v + 0.5 * hysteresis * d
    data = {k: np.zeros((n_shots, n)) for k in
            ("f_offset", "v_ff", "direction", "v_servo", "v_servo_std", "v_servo_min",
             "v_servo_max", "v_servo_first", "v_servo_last")}
    for i in range(n_shots):
        si = s + rng.normal(0., noise, n)
        data["f_offset"][i], data["v_ff"][i], data["direction"][i] = f, v, d
        data["v_servo"][i] = si
        data["v_servo_std"][i] = 5.e-3
        data["v_servo_min"][i] = si - 0.01
        data["v_servo_max"][i] = si + 0.01
        data["v_servo_first"][i] = si + 1.e-4
        data["v_servo_last"][i] = si - 1.e-4
    if rail_at is not None:
        data["v_servo_max"][0, rail_at] = 9.9
    if untaken_last:
        for k in data:
            data[k][-1, -untaken_last:] = 0.   # a partial run: rows of exactly 0.0
    p = SimpleNamespace(f_beatlock_ff_cal_lo=LO, f_beatlock_ff_cal_hi=HI,
                        v_beatlock_servo_rail=9.5, N_beatlock_ff_cal_samples=200,
                        beatlock_sign=bl.BEATLOCK_FF_SIGN)
    lits = bff.read_calibration_literals()
    for k, (_, lit) in lits.items():
        setattr(p, f"{k}_at_start", float(lit))
    return SimpleNamespace(p=p, run_info=SimpleNamespace(run_id=99999),
                           data=SimpleNamespace(**{f"bl_{k}": v for k, v in data.items()}))


def test_fit_recovers_the_model(cal_file):
    cal = bff.fit_beatlock_ff(_fake_ad())
    assert cal.flags == []
    assert cal.n_used == cal.n_taken == cal.n_steps == 3 * 2 * NSET * 3
    # the map is the servo output at no feed-forward, from those steps only
    assert cal.n_map_points == 3 * 2 * NSET
    np.testing.assert_allclose(cal.c, A_TRUE, atol=2.e-3)
    assert np.all(cal.c_unc > 0)
    # the written constants: drive = v_per_hz * f + v0
    fc, fh = 0.5 * (LO + HI), 0.5 * (HI - LO)
    assert cal.v_per_hz == pytest.approx(A_TRUE[1] / fh, rel=2.e-3)
    assert cal.v0 == pytest.approx(A_TRUE[0] - A_TRUE[1] * fc / fh, abs=5.e-3)
    assert cal.v_per_hz_unc > 0 and cal.v0_unc > 0
    ff = np.linspace(LO, HI, 50)
    x = (ff - 0.5 * (LO + HI)) / (0.5 * (HI - LO))
    np.testing.assert_allclose(cal.drive(ff), np.polyval(A_TRUE[::-1], x), atol=5.e-3)
    # the feed-forward applied is the drive with the polarity of kexp.calibrations.beatlock
    np.testing.assert_allclose(cal.v_ff_map(ff), bl.BEATLOCK_FF_POLARITY * cal.drive(ff))
    assert cal.residual_rms < 3.e-3
    # g is still measured and reported
    assert abs(cal.g - G_TRUE) < 0.01


def test_rail_partial_run_and_hysteresis(cal_file):
    cal = bff.fit_beatlock_ff(_fake_ad(rail_at=5, untaken_last=12))
    assert cal.n_taken == cal.n_steps - 12          # zero rows are "not taken", not data
    assert cal.n_used == cal.n_taken - 1
    assert [e["reason"] for e in cal.excluded] == [
        "servo read at or beyond the rail (|v| >= 9.5 V): lock may be lost"]
    assert any("rail" in f for f in cal.flags)

    cal = bff.fit_beatlock_ff(_fake_ad(hysteresis=0.5))
    assert abs(cal.hysteresis_rms - 0.5) < 0.01
    assert any("hysteresis" in f for f in cal.flags)


def test_feed_forward_not_seen_on_ch5_is_reported_not_flagged(cal_file, monkeypatch):
    # run 96784: the locked loop holds the ch 5 reading whatever the feed-forward
    monkeypatch.setattr(__import__(__name__), "G_TRUE", 0.)
    cal = bff.fit_beatlock_ff(_fake_ad())
    assert cal.flags == []
    assert abs(cal.g) < 5 * cal.g_unc
    np.testing.assert_allclose(cal.c, A_TRUE, atol=2.e-3)


def test_map_beyond_the_dac_limits_is_flagged(cal_file, monkeypatch):
    monkeypatch.setattr(__import__(__name__), "A_TRUE", np.array([1., 12.]))
    cal = bff.fit_beatlock_ff(_fake_ad())
    assert any("outside" in f for f in cal.flags)


def test_writeback_and_the_kernel_map(cal_file):
    cal = bff.fit_beatlock_ff(_fake_ad())
    ad_during = _fake_ad()   # a run that started before the write below
    rep = bff.write_calibration(cal, date="2026-11-23")
    assert rep["written"], rep["reason"]
    text = cal_file.read_text()
    assert "# beatlock_ff_v_per_hz = " in text and "# beatlock_ff_v0 = " in text
    assert "beatlock_ff_cal_run_id = 99999 #99999, 2026-11-23" in text
    # the written module, run: its map matches the fit's
    ns = {}
    exec(compile(text, str(cal_file), "exec"), ns)
    for f in np.linspace(LO, HI, 9):
        assert abs(ns["beatlock_feed_forward_v"](f) - cal.v_ff_map(f)) < 5.e-3
    # a line: no range clamp (set_beat_offset refuses offsets outside the lock's range)
    assert ns["beatlock_feed_forward_v"](HI + 0.1e9) - ns["beatlock_feed_forward_v"](HI) == pytest.approx(
        ns["BEATLOCK_FF_POLARITY"] * cal.v_per_hz * 0.1e9, rel=1.e-3)
    # a run that started before the write: the file changed under it
    cal2 = bff.fit_beatlock_ff(ad_during)
    assert any("changed since the run started" in f for f in cal2.flags)
    assert not bff.write_calibration(cal2)["written"]


def test_flagged_result_is_not_written(cal_file):
    before = cal_file.read_bytes()
    cal = bff.fit_beatlock_ff(_fake_ad(rail_at=0))
    rep = bff.write_calibration(cal)
    assert not rep["written"] and "flagged" in rep["reason"]
    assert cal_file.read_bytes() == before


def test_uncalibrated_map_is_zero():
    ns = {}
    exec(Path(bl.__file__).read_text().replace("beatlock_ff_v_per_hz =", "beatlock_ff_v_per_hz = 0. #")
         .replace("beatlock_ff_v0 =", "beatlock_ff_v0 = 0. #"), ns)
    assert ns["beatlock_feed_forward_v"](1.e9) == 0.


# ---- compile ------------------------------------------------------------------------

import feedback_compile_harness as harness  # noqa: E402

EXPT_DIR = Path(bff.__file__).parents[1] / "experiments" / "calibration"

FF_SEQUENCE = '''
from artiq.experiment import *
from kexp import Base
import numpy as np

class BeatlockFFSequence(EnvExperiment, Base):
    def prepare(self):
        Base.__init__(self, setup_camera=False, suppress_live_od=True, save_data=False,
                      diagnostic_images=False)
        self.p.frequency_detuned_imaging_ff_test = 300.e6
        self.xvar('frequency_detuned_imaging_ff_test', np.array([300.e6, -500.e6]))
        self.finish_prepare(shuffle=False)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(self.p.frequency_detuned_imaging_ff_test)
        delay(1.e-3)
        self.set_high_field_imaging(182.)
        delay(1.e-3)
        self.set_beatlock_offset(1.e9, 0.05)
        delay(1.e-3)
        t = self.imaging.settle_time_to(-568.e6)
        self.set_imaging_detuning(-568.e6)
        delay(t)
        self.imaging.step_detuning(300.e6)
        self.imaging.step_detuning(-568.e6, 50.e-6)

    @kernel
    def run(self):
        self.init_kernel()
        self.scan()
'''


def _source(name):
    return (EXPT_DIR / name).read_text().replace(
        "save_data=True,", "save_data=False, suppress_live_od=True,")


@harness.pytestmark
def test_map_experiment_compiles(monkeypatch, tmp_path):
    cls, exp, _ = harness._build(monkeypatch, tmp_path, expt=_source("beatlock_feed_forward_map.py"))
    assert exp._n_steps == 2 * 60 * 3
    assert exp.p.f_beatlock_ff_cal_lo == exp.p.frequency_minimum_offset_beatlock
    assert exp.p.f_beatlock_ff_cal_hi / exp.p.N_offset_lock_reference_multiplier == 400.e6
    harness._compile(cls, exp)


@harness.pytestmark
def test_jump_test_compiles(monkeypatch, tmp_path):
    monkeypatch.setattr(bl, "beatlock_ff_cal_run_id", 1)
    cls, exp, _ = harness._build(monkeypatch, tmp_path,
                                 expt=_source("beatlock_feed_forward_jump_test.py"))
    harness._compile(cls, exp)


@harness.pytestmark
def test_set_imaging_detuning_with_feed_forward_compiles(monkeypatch, tmp_path):
    cls, exp, _ = harness._build(monkeypatch, tmp_path, expt=FF_SEQUENCE)
    harness._compile(cls, exp)


def test_imaging_object_holds_ff_at_zero_on_a_sign_mismatch(capsys, monkeypatch):
    import kexp.control.imaging_beat_lock as ibl
    from kexp.config.expt_params import ExptParams
    monkeypatch.setattr(ibl, "beatlock_ff_cal_run_id", 1)
    p = ExptParams()
    p.beatlock_sign = -bl.BEATLOCK_FF_SIGN
    im = ibl.BeatLockImagingFF(expt_params=p)
    assert im._ff_map_on is False and im.feed_forward_v(1.e9) == 0.
    assert "WARNING" in capsys.readouterr().out
    p.beatlock_sign = bl.BEATLOCK_FF_SIGN
    im = ibl.BeatLockImagingFF(expt_params=p)
    assert im._ff_map_on is True
    assert im.feed_forward_v(1.e9) == bl.beatlock_feed_forward_v(1.e9)


@harness.pytestmark
def test_atom_jump_compiles(monkeypatch, tmp_path):
    cls, exp, _ = harness._build(monkeypatch, tmp_path,
                                 expt=_source("beatlock_feed_forward_atom_jump.py"))
    harness._compile(cls, exp)


def test_refit_with_the_file_check_off(cal_file):
    """A refit of a run whose own write-back is in the file: the check flags it,
    unless switched off on purpose, which the report then says."""
    ad = _fake_ad()
    ad.p.beatlock_ff_cal_run_id_at_start = -12345.
    assert any("changed since the run started" in f for f in bff.fit_beatlock_ff(ad).flags)
    cal = bff.fit_beatlock_ff(ad, check_file_unchanged=False)
    assert cal.flags == [] and cal.file_check_off
    assert "file-change check OFF" in cal.report()


def test_settle_time_function():
    """beatlock_settle_time: |step|, the calibrated line, the uncalibrated fallback."""
    ns = {}
    src = Path(bl.__file__).read_text()
    exec(src, ns)
    f = ns["beatlock_settle_time"]
    assert f(1.e9) == pytest.approx(ns["beatlock_settle_t0"] + ns["beatlock_settle_s_per_hz"] * 1.e9)
    assert f(-5.e8) == f(5.e8)
    ns2 = {}
    exec(src.replace("\nbeatlock_settle_s_per_hz =", "\nbeatlock_settle_s_per_hz = 0. #"), ns2)
    assert ns2["beatlock_settle_time"](1.e9) == ns2["BEATLOCK_SETTLE_FALLBACK"]


def test_imaging_object_tracks_the_offset():
    """settle_time_offset: the lock's span before anything is set, then the step
    from the offset last set (host side; the kernel path is in the compile test)."""
    import kexp.control.imaging_beat_lock as ibl
    from kexp.config.expt_params import ExptParams
    im = ibl.BeatLockImagingFF(expt_params=ExptParams())
    assert im.settle_time_offset(1.e9) == bl.beatlock_settle_time(bl.BEATLOCK_SETTLE_UNKNOWN_STEP)
    im._f_offset_now = 1.7e9
    assert im.settle_time_offset(0.7e9) == pytest.approx(bl.beatlock_settle_time(1.e9))
