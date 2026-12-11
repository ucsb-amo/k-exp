"""The fastest loop's gap table (p.fastest_gap_table_mu / p.fastest_gap_pattern; user 2026-12-01).

On the host down to rtio_output (fastpath_rtio_harness.py): each pulse starts where its gaps say, a lengthened
gap does not chain and a zero one does, a row holding only the first-gap stretch is the default loop event for
event, the phase follows the gaps, and replay rebuilds the kernel's times. Also the checks before a run id;
the compiles are in test_fastest_gap_table_compiles.py (this file's fake clock would break them). Compiled CPU time is not tested: that needs the no-atom slack test.
Skipped without %db% / %code%.
"""
import os
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("db") and os.environ.get("code")),
                                reason="needs the lab env vars %db% and %code%")

import fastpath_rtio_harness as h  # noqa: E402
from feedback_compile_harness import EXPT, _build  # noqa: E402

N = h.NARROW_GRID["N_pulses"]
SHORT, LONG = 5000, 51792
TABLE = np.array([[SHORT] * 10, [LONG] * 10, [LONG] * 5 + [SHORT] * 5, [SHORT] * 5 + [LONG] * 5,
                  [SHORT] + [0] * 9, [SHORT, 0, LONG, 0, 0, SHORT, SHORT, 0, LONG, LONG]], dtype=np.int64)


@pytest.fixture(autouse=True)
def _no_liveod(monkeypatch):
    import waxx.util.live_od.live_od_client as c

    def refuse(*a, **k):
        raise RuntimeError("test: no liveOD connection")

    monkeypatch.setattr(c.LiveODClient, "__init__", refuse)


@pytest.fixture(scope="module")
def loops(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("gap_table")
    with pytest.MonkeyPatch.context() as mp:
        (tmp / "off").mkdir()
        (tmp / "on").mkdir()
        off, dm0 = h.build(mp, tmp / "off", fast=False, slack_mu=-416)
        mp.setattr(h, "EXPT", h.EXPT.replace(
            "        self.xvar(", f"        self.p.fastest_gap_table_mu = np.array({TABLE.tolist()}, dtype=np.int64)\n"
            "        self.xvar(", 1))
        on, dm1 = h.build(mp, tmp / "on", fast=False, slack_mu=-416)
        assert int(off.p.fastest_gap_table_on) == 0 and not hasattr(off.data, "fastest_gap_extra_mu")
        assert int(on.p.fastest_gap_table_on) == 1 and on.fast_loop == 1
        yield mp, off, on
        dm0.close_devices()
        dm1.close_devices()


def _train(mp, exp, row=0, update=0, fastest=None):
    phases = []
    exp.p.fastest_gap_pattern = row
    reads = list(np.random.default_rng(5).uniform(-0.190, -0.130, N))
    with pytest.MonkeyPatch.context() as m2:
        lp = type(exp).lean_propagate
        m2.setattr(exp, "lean_propagate", lambda t, phase=0.: (phases.append((t, phase)), lp(exp, t, phase))[1])
        ev, r = h.run_train(mp, exp, reads, slack_mu=-416, offset=0.0, update=update, fastest=fastest or {})
    r.phases = np.array(phases)
    return ev, r


def _pulse_on(exp, ev):
    sw = exp.raman.dds_sw.dds_device.sw.target_o
    return [e for e in ev if e.target == sw and e.data == 1]


@pytest.mark.parametrize("update", (0, 1))
@pytest.mark.parametrize("row", range(len(TABLE)))
def test_each_gap_is_its_table_entry(loops, row, update):
    mp, off, on = loops
    ev0, r0 = _train(mp, off, update=update, fastest={"fastest_first_gap_extra_mu": 0})
    ev1, r1 = _train(mp, on, row=row, update=update)
    t0 = sorted(e.t for e in _pulse_on(off, ev0))
    on1 = sorted(_pulse_on(on, ev1), key=lambda e: e.t)
    t1 = [e.t for e in on1]
    assert len(t0) == len(t1) == N and t0[0] == t1[0]
    assert np.array_equal(np.diff(t1) - np.diff(t0), TABLE[row])
    np.testing.assert_array_equal(on.data.fastest_gap_extra_mu.shot_data, np.r_[TABLE[row], 0])

    # chained (the previous read's trace starts the pulse, written before its frequency word) only after a 0
    words = [w for w in ev1 if w.target == on.raman._fw_data_target]
    for i, e in enumerate(on1[1:]):
        last_word = [w for w in words if w.t < e.t][-1]
        assert (e.seq < last_word.seq) == (TABLE[row][i] == 0), i

    # same reads; t and the phase follow the added time
    np.testing.assert_array_equal(r0.apd, r1.apd)
    added = np.r_[0, np.cumsum(TABLE[row])] * 1e-9
    np.testing.assert_allclose(r1.t - r0.t, added, rtol=0, atol=1e-14)
    np.testing.assert_allclose(r1.phases[:, 0] - r0.phases[:, 0], added, rtol=0, atol=1e-14)
    if update == 0:
        offset = r1.phases[0, 1] - r0.phases[0, 1]
        d = r1.phases[:, 1] - r0.phases[:, 1] - offset - r0.omega_drives * added
        d = (d + np.pi) % (2 * np.pi) - np.pi
        # the frequency word's LSB over the added time, and one phase-word step or so per pulse
        assert np.all(np.abs(d) <= 2 * np.pi * 0.5 * added + (4 + np.arange(N)) * 2 * np.pi / 32768), d
    m = h.lane_model(ev1)
    assert m["n_sequence_errors"] == 0, m


@pytest.mark.parametrize("update", (0, 1))
def test_a_first_gap_row_is_the_default_loop(loops, update):
    mp, off, on = loops
    ev0, r0 = _train(mp, off, update=update, fastest={"fastest_first_gap_extra_mu": SHORT})
    ev1, r1 = _train(mp, on, row=4, update=update)
    key = (lambda e: (e.seq, e.t, e.target, e.data)) if update == 0 else (lambda e: (e.seq, e.t, e.target))
    assert [key(e) for e in ev0] == [key(e) for e in ev1]
    np.testing.assert_array_equal(r0.t, r1.t)


@pytest.mark.parametrize("row", range(len(TABLE)))
def test_replay_rebuilds_the_times(loops, row):
    from kexp.analysis.feedback import FeedbackReplayCore
    mp, off, on = loops
    ev, r = _train(mp, on, row=row, update=1)
    p = on.p
    fr = FeedbackReplayCore.__new__(FeedbackReplayCore)
    # a first-gap stretch in the params must not be added on top of the table
    fr._default_timing = {"first_gap_extra_mu": SHORT}
    fr._t_between_base_mu = int(p.t_calculation_slack_compensation_mu + p.t_raman_set_pretrigger_mu
                                + np.int64(float(p.t_img_pulse) * 1e9) + p.t_fifo_mu)
    fr._t_between_base_valid = True
    rec = np.array(on.data.fastest_gap_extra_mu.shot_data, dtype=float)[None, :]
    fr._gap_extra_rr_mu = fr._recorded_gap_extra_rr_mu(
        SimpleNamespace(p=SimpleNamespace(fastest_gap_table_on=1), data=SimpleNamespace(fastest_gap_extra_mu=rec)))
    dT = fr._compute_dT_rr_mu(r.t_pulses[None, :])[0]
    t_in = np.concatenate(([0], np.cumsum(dT[:-1]))) * 1e-9
    np.testing.assert_allclose(t_in + r.t_pulses + float(p.t_img_pulse), r.t, rtol=0, atol=1e-14)


def test_replay_refuses_a_missing_or_partial_record():
    from kexp.analysis.feedback import FeedbackReplayCore
    fr = FeedbackReplayCore.__new__(FeedbackReplayCore)
    on = SimpleNamespace(fastest_gap_table_on=1)
    assert fr._recorded_gap_extra_rr_mu(SimpleNamespace(p=SimpleNamespace(), data=SimpleNamespace())) is None
    with pytest.raises(ValueError, match="missing"):
        fr._recorded_gap_extra_rr_mu(SimpleNamespace(p=on, data=SimpleNamespace()))
    ok = np.array([[5000., 0.], [np.nan, np.nan]])
    got = fr._recorded_gap_extra_rr_mu(SimpleNamespace(p=on, data=SimpleNamespace(fastest_gap_extra_mu=ok)))
    assert got.tolist() == [[5000, 0], [0, 0]]
    bad = np.array([[5000., np.nan], [5000., 0.]])
    with pytest.raises(ValueError, match="whole"):
        fr._recorded_gap_extra_rr_mu(SimpleNamespace(p=on, data=SimpleNamespace(fastest_gap_extra_mu=bad)))


def _text(lines):
    return EXPT.replace("        self.p.N_repeats = 1\n", "        self.p.N_repeats = 1\n" + "".join(
        f"        {line}\n" for line in lines))


TABLE3 = "self.p.fastest_gap_table_mu = np.array([[5000, 5000], [51792, 5000]], dtype=np.int64)"


@pytest.mark.parametrize("lines, match", [
    (["self.p.fastest_gap_table_mu = np.array([[5000, 5000, 5000]])"], "columns"),
    (["self.p.fastest_gap_table_mu = np.array([[5000, 4992]])"], "entries must be 0"),
    (["self.p.fastest_gap_table_mu = np.array([[5000, 5001]])"], "entries must be 0"),
    (["self.p.fastest_gap_table_mu = np.array([[5000, 2000000]])"], "entries must be 0"),
    (["self.p.fastest_gap_table_mu = np.array([[5000, -5000]])"], "entries must be 0"),
    (["self.p.fastest_gap_table_mu = np.array([[0, 5000]])"], "first gap"),
    ([TABLE3, "self.p.fastest_gap_pattern = 2"], "must be a row"),
    ([TABLE3, "self.xvar('fastest_gap_pattern', np.array([0, 1, 2]))"], "must be a row"),
    ([TABLE3, "self.p.fast_path = 0"], "would not run"),
    ([TABLE3, "self.xvar('t_img_pulse', np.array([5.e-6, 6.e-6]))"], "would not run"),
    (["self.xvar('fastest_gap_pattern', np.array([0, 1]))"], "is off"),
])
def test_bad_settings_are_refused_before_a_run_id(monkeypatch, tmp_path, lines, match):
    with pytest.raises(ValueError, match=match):
        _build(monkeypatch, tmp_path, expt=_text(lines))
