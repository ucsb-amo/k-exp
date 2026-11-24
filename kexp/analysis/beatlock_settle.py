"""Imaging beat lock jump settle time vs step size -> kexp.calibrations.beatlock.

Data: runs of kexp/experiments/calibration/beatlock_feed_forward_atom_jump.py
(HF tweezer BEC imaged on the f1m1 line after the imaging detuning was parked
red of it and jumped onto it t before the image). Two layouts are read:

- the step-size scan (from 2026-11-23 evening): xvars df_beatlock_step
  (0 = no park, the reference), beatlock_jump_mode (0 ff 0 V, 1 ff from map),
  t_beatlock_jump;
- run 96794: xvars beatlock_jump_mode (0, 1, 2 = no park), t_beatlock_jump,
  one step = frequency_detuned_beatlock_target - frequency_detuned_beatlock_park.

Per shot (rules fixed before the step-size data, session log 2026-11-23):
  S = sum of OD in a 21x21 px box - 441 * mean OD of the ring 41-81 px around
  it (OD is clipped at 0, so a ring MEDIAN under-subtracts); the box centre is
  the peak of the reference shots' mean OD (5x5 smoothed). Per run, S_ref =
  mean S of its reference shots. t_on(step, mode) = shortest delay from which
  the mean S/S_ref (over repeats) is >= ON_THRESHOLD at every longer delay of
  that step and mode -- a grid point, so an upper bound on the arrival time.
  No shot is excluded.

The calibration: t_on = t0 + k * step, ordinary least squares over the steps
of the feed-forward mode (mode 1: the baseline since 2026-11-23), uncertainties
from the covariance scaled by the residual variance. Written to
kexp/calibrations/beatlock.py (beatlock_settle_*) only when no flag is raised.
"""
from __future__ import annotations

import ast
import datetime
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

ON_THRESHOLD = 0.8
BOX_HALF = 10
RING_IN, RING_OUT = 20, 40
MODE_FF = 1

WRITTEN_NAMES = ("beatlock_settle_cal_runs", "beatlock_settle_t0", "beatlock_settle_s_per_hz")

#: rules that block the write-back, stated before the step-size data
MIN_STEPS = 3
FLAG_RULES = (
    f"fewer than {MIN_STEPS} step sizes with an arrival time in the feed-forward mode",
    "a step whose signal never stays >= the threshold within the delay grid (censored)",
    "a step whose arrival is at the grid's first delay (only an upper bound of the grid floor)",
    "slope not finite, or <= 0, or an uncertainty not finite or <= 0",
    "the reference signal mean <= 0 in a run",
    "kexp/calibrations/beatlock.py has no single active line for a written constant",
)


def calibration_file() -> Path:
    import kexp.calibrations.beatlock as bl
    return Path(bl.__file__)


# ---- per-shot signal --------------------------------------------------------------

def box_signal(od, ref_mask):
    """S per shot for an OD stack (..., H, W); ref_mask selects the reference
    shots (same leading shape). Returns (S, (cy, cx))."""
    from scipy.ndimage import uniform_filter
    od = np.asarray(od, float)
    H, W = od.shape[-2:]
    flat = od.reshape(-1, H, W)
    ref_mean = np.nanmean(flat[np.asarray(ref_mask).reshape(-1)], axis=0)
    sm = uniform_filter(np.nan_to_num(ref_mean), 5)
    cy, cx = np.unravel_index(np.argmax(sm), sm.shape)
    yy, xx = np.mgrid[0:H, 0:W]
    cheb = np.maximum(abs(yy - cy), abs(xx - cx))
    box = cheb <= BOX_HALF
    ring = (cheb > RING_IN) & (cheb <= RING_OUT)
    S = np.array([np.nansum(img[box]) - box.sum() * np.nanmean(img[ring]) for img in flat])
    return S.reshape(od.shape[:-2]), (int(cy), int(cx))


@dataclass
class JumpRun:
    run_id: int
    step: np.ndarray        # per shot, Hz (0 = reference)
    mode: np.ndarray        # per shot
    t: np.ndarray           # per shot, s
    S: np.ndarray           # per shot
    S_ref: float = math.nan
    centre: tuple = (0, 0)


def load_jump_run(ad) -> JumpRun:
    """Per-shot arrays from an atomdata of either layout (see module doc)."""
    names = [str(n) for n in ad.xvarnames]
    xv = {n: np.asarray(v) for n, v in zip(names, ad.xvars)}
    shape = tuple(int(d) for d in ad.xvardims)
    grids = np.meshgrid(*[xv[n] for n in names], indexing="ij")
    g = {n: a for n, a in zip(names, grids)}
    t = g["t_beatlock_jump"]
    if "df_beatlock_step" in g:
        step, mode = g["df_beatlock_step"], g["beatlock_jump_mode"]
    else:
        m = g["beatlock_jump_mode"]
        df = float(ad.p.frequency_detuned_beatlock_target) - float(ad.p.frequency_detuned_beatlock_park)
        step = np.where(m == 2, 0., df)
        mode = np.where(m == 2, MODE_FF, m)
    ref = step == 0.
    S, centre = box_signal(ad.od_raw, ref)
    jr = JumpRun(int(ad.run_info.run_id), step.reshape(-1), mode.reshape(-1).astype(int),
                 t.reshape(-1), S.reshape(-1), centre=centre)
    assert S.shape == shape
    jr.S_ref = float(S[ref].mean())
    return jr


# ---- arrival times + fit ----------------------------------------------------------

@dataclass
class SettleCal:
    run_ids: list
    rows: list = field(default_factory=list)   # per (run, step, mode): dict
    steps: np.ndarray = field(default_factory=lambda: np.zeros(0))
    t_on: np.ndarray = field(default_factory=lambda: np.zeros(0))
    t0: float = math.nan
    k: float = math.nan
    t0_unc: float = math.nan
    k_unc: float = math.nan
    residuals: np.ndarray = field(default_factory=lambda: np.zeros(0))
    flags: list = field(default_factory=list)
    writeback: Optional[dict] = None

    @property
    def flagged(self):
        return bool(self.flags)

    def report(self) -> str:
        L = [f"[beatlock settle] runs {self.run_ids}: arrival t_on (S/S_ref >= {ON_THRESHOLD} from then on)"]
        for r in self.rows:
            L.append(f"  run {r['run']} step {r['step'] / 1e6:7.1f} MHz mode {r['mode']}: "
                     f"t_on = {r['t_on'] * 1e6 if math.isfinite(r['t_on']) else math.nan:.4g} us "
                     f"(previous delay {r['t_prev'] * 1e6 if math.isfinite(r['t_prev']) else math.nan:.4g} us; "
                     f"{r['note']})")
        L.append(f"  fit (mode {MODE_FF}): t_on = t0 + k * step; t0 = {self.t0 * 1e6:.4g} +/- "
                 f"{self.t0_unc * 1e6:.2g} us, k = {self.k * 1e15:.4g} +/- {self.k_unc * 1e15:.2g} us/GHz"
                 f" over {self.steps.size} steps")
        if self.residuals.size:
            L.append("  residuals (us): " + ", ".join(f"{r * 1e6:+.0f}" for r in self.residuals))
        if self.flags:
            L.append("  FLAGGED -- not written back:")
            L += [f"    - {f}" for f in self.flags]
        if self.writeback is not None:
            wb = self.writeback
            if wb.get("written"):
                L.append(f"  written to {wb['file']}:")
                L += [f"    {ln}" for ln in wb["new_lines"]]
            else:
                L.append(f"  not written: {wb.get('reason', '')}")
        return "\n".join(L)


def arrival(t, r, threshold=ON_THRESHOLD):
    """(t_on, t_prev, note) for mean ratios r at sorted delays t."""
    ok = r >= threshold
    for i in range(t.size):
        if ok[i:].all():
            return t[i], (t[i - 1] if i else math.nan), ("at the first delay" if i == 0 else "")
    return math.nan, math.nan, "never stays on within the grid"


def fit_settle(runs: list) -> SettleCal:
    cal = SettleCal(run_ids=[r.run_id for r in runs])
    pts = {}
    for jr in runs:
        if not (jr.S_ref > 0):
            cal.flags.append(f"run {jr.run_id}: reference signal mean {jr.S_ref:.3g} <= 0")
            continue
        for step in np.unique(jr.step[jr.step > 0]):
            for mode in np.unique(jr.mode):
                sel = (jr.step == step) & (jr.mode == mode)
                if not sel.any():
                    continue
                ts = np.unique(jr.t[sel])
                r = np.array([jr.S[sel & (jr.t == t)].mean() / jr.S_ref for t in ts])
                t_on, t_prev, note = arrival(ts, r)
                cal.rows.append({"run": jr.run_id, "step": float(step), "mode": int(mode),
                                 "t_on": float(t_on), "t_prev": float(t_prev), "note": note,
                                 "t": ts, "ratio": r})
                if mode == MODE_FF:
                    if note == "never stays on within the grid":
                        cal.flags.append(f"run {jr.run_id} step {step / 1e6:.1f} MHz: never stays on (censored)")
                    elif note == "at the first delay":
                        cal.flags.append(f"run {jr.run_id} step {step / 1e6:.1f} MHz: on at the first delay "
                                         f"({t_on * 1e6:.3g} us): only an upper bound")
                    if math.isfinite(t_on):
                        pts.setdefault(float(step), []).append(float(t_on))
    steps = np.array(sorted(pts))
    t_on = np.array([np.mean(pts[s]) for s in steps])
    cal.steps, cal.t_on = steps, t_on
    if steps.size < MIN_STEPS:
        cal.flags.append(f"only {steps.size} step sizes with an arrival time (< {MIN_STEPS})")
    if steps.size >= 2:
        A = np.vstack([np.ones(steps.size), steps]).T
        coef, *_ = np.linalg.lstsq(A, t_on, rcond=None)
        res = t_on - A @ coef
        cal.t0, cal.k, cal.residuals = float(coef[0]), float(coef[1]), res
        if steps.size > 2:
            cov = float(res @ res) / (steps.size - 2) * np.linalg.inv(A.T @ A)
            cal.t0_unc, cal.k_unc = float(math.sqrt(cov[0, 0])), float(math.sqrt(cov[1, 1]))
    if not (math.isfinite(cal.k) and cal.k > 0 and math.isfinite(cal.k_unc) and cal.k_unc > 0
            and math.isfinite(cal.t0_unc) and cal.t0_unc > 0):
        cal.flags.append("slope not finite / <= 0, or an uncertainty not finite / <= 0")
    return cal


# ---- write-back --------------------------------------------------------------------

def _line_re(name):
    return re.compile(rf"^{name}\s*=\s*(?P<lit>[^#]+?)\s*(?:#.*)?$")


def read_literals(text: str) -> dict:
    lines = text.splitlines()
    out = {}
    for name in WRITTEN_NAMES:
        hits = [(i, m.group("lit")) for i, ln in enumerate(lines) if (m := _line_re(name).match(ln))]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} active '{name} = ...' lines (need exactly one)")
        out[name] = hits[0]
    return out


def write_calibration(cal: SettleCal, *, date: Optional[str] = None, dry_run=False) -> dict:
    from waxx.calibration._lock import file_lock, replace_bytes
    from waxx.calibration.precision import format_value
    path = calibration_file()
    rep = {"written": False, "file": str(path), "old_lines": [], "new_lines": [], "reason": ""}
    if cal.flagged:
        rep["reason"] = "the result is flagged: " + "; ".join(cal.flags)
        return rep
    date = date or datetime.date.today().isoformat()
    tag = "#" + "+".join(str(r) for r in cal.run_ids) + f", {date}"
    with file_lock(path):
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        eol = "\r\n" if "\r\n" in text else "\n"
        lines = text.split(eol)
        try:
            found = read_literals(text)
        except ValueError as e:
            rep["reason"] = str(e)
            return rep
        new = {
            "beatlock_settle_cal_runs": (repr(tuple(int(r) for r in cal.run_ids)), None),
            "beatlock_settle_t0": (format_value(cal.t0, cal.t0_unc, found["beatlock_settle_t0"][1]),
                                   f"# +/- {cal.t0_unc:.2g} s"),
            "beatlock_settle_s_per_hz": (format_value(cal.k, cal.k_unc, found["beatlock_settle_s_per_hz"][1]),
                                         f"# +/- {cal.k_unc:.2g} s/Hz"),
        }
        for name, (idx, _) in sorted(found.items(), key=lambda kv: -kv[1][0]):
            lit, unc = new[name]
            old = lines[idx]
            new_line = f"{name} = {lit} {(unc + ' ') if unc else ''}{tag}"
            lines[idx] = "# " + old
            lines.insert(idx + 1, new_line)
            rep["old_lines"].insert(0, old)
            rep["new_lines"].insert(0, new_line)
        new_text = eol.join(lines)
        vals = {}
        for node in ast.parse(new_text).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) \
                    and node.targets[0].id in WRITTEN_NAMES:
                vals[node.targets[0].id] = ast.literal_eval(node.value)
        if abs(vals.get("beatlock_settle_s_per_hz", math.nan) - cal.k) > 0.05 * abs(cal.k) \
                or tuple(vals.get("beatlock_settle_cal_runs", ())) != tuple(cal.run_ids):
            rep["reason"] = f"verification failed: {vals}"
            return rep
        if dry_run:
            rep["reason"] = "dry run"
            rep["text"] = new_text
            return rep
        new_raw = new_text.encode("utf-8")
        replace_bytes(path, new_raw)
        if path.read_bytes() != new_raw:
            replace_bytes(path, raw)
            rep["reason"] = "the file did not read back as written; original restored"
            return rep
    rep["written"] = True
    return rep


def calibrate_runs(run_ids, *, write_back=False, out=print) -> SettleCal:
    """Load the runs (read-only, lite=False), compute arrival times, fit, print,
    and write when write_back and nothing is flagged."""
    from waxa import atomdata
    runs = [load_jump_run(atomdata(int(r), roi_id="auto", lite=False)) for r in run_ids]
    cal = fit_settle(runs)
    if write_back:
        from waxx.calibration.emit import vetoed
        cal.writeback = ({"written": False, "reason": "vetoed ($WAXX_CAL_NO_WRITE_BACK)"}
                         if vetoed() else write_calibration(cal))
    out(cal.report())
    cal._runs = runs
    return cal


def plot_settle(cal: SettleCal):
    """Left: S/S_ref vs delay per step (feed-forward mode solid, 0 V dashed).
    Right: arrival time vs step with the fit."""
    import matplotlib.pyplot as plt
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4))
    steps = sorted({r["step"] for r in cal.rows})
    for i, s in enumerate(steps):
        for r in cal.rows:
            if r["step"] == s:
                a.plot(r["t"] * 1e6, r["ratio"], "o-" if r["mode"] == MODE_FF else "s--", ms=3,
                       color=f"C{i}", label=f"{s / 1e6:.0f} MHz, {'ff map' if r['mode'] == MODE_FF else 'ff 0 V'}"
                                            f" (run {r['run']})")
    a.axhline(ON_THRESHOLD, color="0.6", ls=":", lw=0.8)
    a.set_xscale("log")
    a.set_xlabel("time from jump to image (us)")
    a.set_ylabel("background-subtracted OD sum / no-park ref")
    a.legend(fontsize=6)
    for mode, mk in ((MODE_FF, "o"), (0, "s")):
        pts = [(r["step"], r["t_on"], r["t_prev"]) for r in cal.rows if r["mode"] == mode and math.isfinite(r["t_on"])]
        if pts:
            s_, t_, p_ = map(np.array, zip(*pts))
            b.errorbar(s_ / 1e9, t_ * 1e6, yerr=[np.nan_to_num(t_ - p_) * 1e6, np.zeros_like(t_)], fmt=mk,
                       capsize=2, label=f"t_on, {'ff map' if mode == MODE_FF else 'ff 0 V'} (bar: previous delay)")
    if math.isfinite(cal.k):
        xx = np.linspace(0, max(steps) * 1.05, 50)
        b.plot(xx / 1e9, (cal.t0 + cal.k * xx) * 1e6, "-", color="C0",
               label=f"fit: {cal.t0 * 1e6:.0f} us + {cal.k * 1e15:.0f} us/GHz")
    b.set_xlabel("step size (GHz)")
    b.set_ylabel("arrival time (us)")
    b.legend(fontsize=7)
    runs = "+".join(str(r) for r in cal.run_ids)
    a.set_title(f"runs {runs}  |  HF image signal after a jump onto f1m1, by step size", fontsize=9)
    b.set_title(f"runs {runs}  |  arrival time (S/S_ref >= {ON_THRESHOLD}) vs step size", fontsize=9)
    fig.tight_layout()
    return fig
