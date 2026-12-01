"""Free-space (TOF) imaging line centre from the TOF arm of insitu_line_loss_L1 (2026-11-25).

``calibrate(ad, key, state='1m1')`` fits the TOF-arm cells (kind 2) of the given state: absorbed signal = the clipped-OD
sum in the run's one fixed box vs the Andor read detuning, model A / (1 + 4 ((d - d0)/w)^2) + c, every shot, noise =
the pooled within-cell SD. Fit code and acceptance rule: ``analysis.imaging_lines.base.models`` (depth > 5 SE,
chi2r < 3, 4 <= w <= 40 MHz, d0 inside the window by w/2); the same code the reader and the synthetic check use.

The value is the centre in Hz (the units of frequency_detuned_hf_f1m1 / frequency_detuned_hf_f2m2). A fit that fails
the acceptance rule returns NaN (always flagged, never applied). The run declares it with write_back=False: the result
goes to the ledger only; it is applied with ``kcal apply <key> --run <id>`` after a physics gate on the result, at a time
when nothing that pins the key is running (gate C2, GATE_INSITU_DESIGN.md).
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

from waxx.calibration.record import CalResult

METHOD = "imaging_line_tof: Lorentzian + floor to the TOF arm (clipped OD sum, fixed box)"
TOF_COVERAGE = 1.15   # TOF-arm pull SD in the synthetic check (insitu_loss_plan.md, fixed before data)
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 4))   # the workspace root


def _imports():
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    from analysis.imaging_lines.base import models, reduce
    return models, reduce


def _run_id(ad):
    try:
        return int(np.ravel(getattr(ad.run_info, "run_id"))[0])
    except Exception:
        return 0


def _fail(key, reason, rid=0, n_used=0, excluded=None):
    return CalResult(key=key, value=math.nan, unc=None, unit="Hz", run_id=rid, n_used=n_used,
                     excluded=excluded or {"count": 0, "reason": ""}, method=METHOD,
                     fit={"ok": False, "reason": reason}, analysis="imaging_line_tof")


def calibrate(ad, key, state="1m1", figure_path=None, **opts):
    rid = _run_id(ad)
    if opts:
        return _fail(key, f"unknown option(s) {sorted(opts)}", rid)
    try:
        M, R = _imports()
        t = R.reduce_run(ad)
    except Exception as e:
        return _fail(key, f"cannot reduce the run: {type(e).__name__}: {e}", rid)
    s = {v: k for k, v in R.STATE_NAMES.items()}.get(state)
    if s is None:
        return _fail(key, f"unknown state {state!r}", rid)
    m = (t["kind"] == 2) & (t["state"] == s)
    use = m & ~t["excluded"]
    excluded = {"count": int((m & t["excluded"]).sum()), "reason": "; ".join(t["exclusion_reasons"])}
    if use.sum() < 6:
        return _fail(key, f"{int(use.sum())} usable TOF-arm shots", rid, int(use.sum()), excluded)
    f = M.fit_line(t["rdet"][use], t["N"][use], "tof")
    fitd = {k: (float(v) if isinstance(v, (float, np.floating)) else v) for k, v in f.items()
            if k in ("ok", "accepted", "reasons", "d0", "d0_se", "w", "w_se", "depth", "depth_se", "chi2r", "n",
                     "sigma")}
    try:
        fitd["c1"] = {k: v for k, v in R.c1(t).items() if k in ("ok", "pass", "R", "residual_atoms_flag")}
    except Exception as e:
        fitd["c1"] = {"ok": False, "reason": str(e)}
    if not f.get("accepted"):
        fitd["ok"] = False
        fitd["reason"] = "acceptance rule failed: " + "; ".join(f.get("reasons", []))
        return CalResult(key=key, value=math.nan, unc=None, unit="Hz", run_id=rid, n_used=int(use.sum()),
                         excluded=excluded, method=METHOD, fit=fitd, analysis="imaging_line_tof")
    fitd["coverage_factor"] = TOF_COVERAGE
    return CalResult(key=key, value=f["d0"] * 1.e6, unc=f["d0_se"] * TOF_COVERAGE * 1.e6, unit="Hz", run_id=rid,
                     n_used=int(use.sum()), excluded=excluded, method=METHOD, fit=fitd,
                     analysis="imaging_line_tof")
