"""kexp.analysis.beatlock_settle: arrival times, the linear fit, flags and the
write-back, on synthetic data (host only; the real calibration file is never
touched)."""
import math
from pathlib import Path

import numpy as np
import pytest

import kexp.analysis.beatlock_settle as bs

T_GRID = np.array([5., 10., 20., 30., 50., 75., 100., 150., 200., 300., 400., 550., 750., 1000.]) * 1e-6
T0, K = 30e-6, 220e-6 / 1e9      # 30 us + 220 us/GHz


def _run(run_id=1, steps=(100e6, 500e6, 1450e6), reps=3, k=K, t0=T0, never=None):
    step, mode, t, S = [], [], [], []
    for s in (0.,) + tuple(steps):
        for m in (0, 1):
            for tt in T_GRID:
                for _ in range(reps):
                    if s == 0.:
                        v = 40.
                    else:
                        t_arr = t0 + (k if m == 1 else 2 * k) * s
                        on = tt >= t_arr and not (never is not None and s == never and m == 1)
                        v = 40. if on else 0.
                    step.append(s); mode.append(m); t.append(tt); S.append(v)
    jr = bs.JumpRun(run_id, np.array(step), np.array(mode), np.array(t), np.array(S))
    jr.S_ref = 40.
    return jr


def _grid_ceil(x):
    return T_GRID[np.searchsorted(T_GRID, x - 1e-12)]


def test_arrival_and_fit():
    cal = bs.fit_settle([_run()])
    assert cal.flags == []
    for r in cal.rows:
        k = K if r["mode"] == 1 else 2 * K
        assert r["t_on"] == pytest.approx(_grid_ceil(T0 + k * r["step"]))
    # grid-limited arrival times: the fit is close to, not equal to, the truth
    assert cal.k == pytest.approx(K, rel=0.25)
    assert cal.t0_unc > 0 and cal.k_unc > 0


def test_censored_and_first_delay_flags():
    cal = bs.fit_settle([_run(never=500e6)])
    assert any("never stays on" in f for f in cal.flags)
    cal = bs.fit_settle([_run(t0=0., k=1e-20)])
    assert any("first delay" in f for f in cal.flags)


def test_two_runs_combine():
    cal = bs.fit_settle([_run(1), _run(2, steps=(951.5e6,))])
    assert cal.steps.size == 4 and cal.flags == []


def test_writeback(tmp_path, monkeypatch):
    path = tmp_path / "beatlock.py"
    path.write_text("x = 1\nbeatlock_settle_cal_runs = ()\nbeatlock_settle_t0 = 0. # s\n"
                    "beatlock_settle_s_per_hz = 0. # s/Hz\n")
    monkeypatch.setattr(bs, "calibration_file", lambda: path)
    cal = bs.fit_settle([_run(96794), _run(96800)])
    rep = bs.write_calibration(cal, date="2026-11-23")
    assert rep["written"], rep["reason"]
    ns = {}
    exec(path.read_text(), ns)
    assert ns["beatlock_settle_cal_runs"] == (96794, 96800)
    assert ns["beatlock_settle_s_per_hz"] == pytest.approx(cal.k, rel=0.05)
    assert "# beatlock_settle_t0 = 0. # s" in path.read_text()
