"""Imaging beat lock feed-forward map -> kexp.calibrations.beatlock.

The experiment (kexp/experiments/calibration/beatlock_feed_forward_map.py)
steps the beat lock offset up and back down and, at each offset, the
feed-forward DAC over 0, +probe, -probe; each step records the mean of many
Sampler reads of the servo output, after a settle delay. One shot = one sweep.

The map (since 2026-11-23, user's decision after run 96784): the feed-forward
at each offset is the servo output measured there with no feed-forward -- the
drive voltage that set point needs. Fit to the used steps with v_ff = 0
(every one a point; repeats are not averaged first):

    v_servo = c0 + c1 x,   x = (f_offset - f_center) / f_halfspan
    written as  drive(f_offset) = beatlock_ff_v_per_hz * f_offset + beatlock_ff_v0

ordinary least squares, covariance scaled by the residual variance (the two
written constants carry the propagated uncertainties). The degree was 3, chosen
before any data; the user changed it to 1 on 2026-11-23 after run 96784: its
cubic terms were resolved (c2 -0.036 +/- 0.003 V, c3 +0.052 +/- 0.006 V) but a
line differs from the cubic by at most 43 mV over 0.25-3.2 GHz and 17 mV over
0.5-1.9 GHz, below the up/down hysteresis (23 mV rms). The steps with
feed-forward +/- probe are fit jointly (line + g * v_ff) only to REPORT g, the
feed-forward's effect on the
ch 5 reading; with the loop locked ch 5 does not show it (96784: g consistent
with 0), so g is not used and not flagged. (The first version of this module,
used on runs 96783 and 96784 at the time, made the map c_k = -a_k / g and
flagged an unresolved g; 96784 was flagged on that and not written.) Steps left
out, with their reason:

- not taken (offset non-finite or exactly 0.0: a partial run's never-taken
  steps are rows of 0.0, not NaN);
- a non-finite reading;
- a servo read at or beyond the rail (|v| >= ``ad.p.v_beatlock_servo_rail``):
  the lock may have been lost.

Nothing else is excluded. Reported alongside the fit: the hysteresis (down
minus up sweep at the same offset, no feed-forward), g (jointly and per
offset), and the within-step drift (last-quarter minus first-quarter mean: did
the servo settle?).

The write-back into kexp/calibrations/beatlock.py happens only when no flag is
raised (``FLAG_RULES``); a flagged result is printed and never written. Old
lines are commented out in place and the new ones go directly below, tagged
``#<run_id>, <date>``; digits follow waxx.calibration.precision. Revert by
hand: uncomment the old lines, delete the new ones.

The jump test (beatlock_feed_forward_jump_test.py) is read by
``jump_response`` / ``plot_jump_response``; it is a check, not a calibration,
and writes nothing.

Use from a notebook::

    from kexp.analysis.beatlock_feed_forward import calibrate_run, plot_beatlock_ff_cal
    cal = calibrate_run(run_id, write_back=False)   # fit + report only
    plot_beatlock_ff_cal(cal)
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

#: 1 since 2026-11-23 (user; was 3): see the module docstring
POLY_DEGREE = 1

#: The constants the analysis writes (kexp/calibrations/beatlock.py), in file order.
WRITTEN_NAMES = (
    "beatlock_ff_cal_run_id",
    "beatlock_ff_v_per_hz",
    "beatlock_ff_v0",
)

# ---- flag thresholds: set 2026-11-23, before any data. "span" is the range
# of the fitted servo output over the scanned offsets with no feed-forward.
#: Fewer distinct offsets used than this -> flagged.
MIN_SETPOINTS = 8
#: Residual rms above this fraction of the span -> flagged (the model does not
#: describe the data).
MAX_RESIDUAL_FRAC = 0.05
#: Hysteresis rms (down - up, no feed-forward) above this fraction of the span
#: -> flagged: a one-valued map would be wrong by that much.
MAX_HYSTERESIS_FRAC = 0.05
#: Median |last-quarter - first-quarter| within a step above this fraction of
#: the span -> flagged: not settled; raise t_beatlock_ff_cal_settle.
MAX_DRIFT_FRAC = 0.02
#: More than this fraction of the taken steps excluded -> flagged.
MAX_EXCLUDED_FRACTION = 0.25

FLAG_RULES = (
    f"fewer than {MIN_SETPOINTS} distinct offsets used",
    "a fit value or uncertainty not finite, or an uncertainty <= 0",
    "any servo read at or beyond the rail",
    f"residual rms above {MAX_RESIDUAL_FRAC:.0%} of the servo span",
    f"hysteresis rms above {MAX_HYSTERESIS_FRAC:.0%} of the servo span",
    f"median within-step drift above {MAX_DRIFT_FRAC:.0%} of the servo span",
    f"more than {MAX_EXCLUDED_FRACTION:.0%} of the taken steps excluded",
    "the map's feed-forward leaves [BEATLOCK_FF_V_MIN, BEATLOCK_FF_V_MAX] inside the scanned range",
    "the run's beatlock_sign differs from BEATLOCK_FF_SIGN",
    "kexp/calibrations/beatlock.py changed since the run started (the constants the run recorded)",
)


def calibration_file() -> Path:
    import kexp.calibrations.beatlock as bl
    return Path(bl.__file__)


@dataclass
class BeatlockFFCal:
    run_id: int
    f_center: float = math.nan
    f_halfspan: float = math.nan
    # the map in x (c0, c1 in V): linear fit of the servo output at no feed-forward
    c: np.ndarray = field(default_factory=lambda: np.full(POLY_DEGREE + 1, math.nan))
    c_unc: np.ndarray = field(default_factory=lambda: np.full(POLY_DEGREE + 1, math.nan))
    n_map_points: int = 0
    cov_map: np.ndarray = field(default_factory=lambda: np.full((POLY_DEGREE + 1,) * 2, math.nan))
    # joint fit (line a0, a1 + g * v_ff), reported only
    a: np.ndarray = field(default_factory=lambda: np.full(POLY_DEGREE + 1, math.nan))
    g: float = math.nan
    cov: np.ndarray = field(default_factory=lambda: np.full((POLY_DEGREE + 2,) * 2, math.nan))
    n_steps: int = 0
    n_taken: int = 0
    n_used: int = 0
    n_setpoints_used: int = 0
    excluded: list = field(default_factory=list)
    # used steps
    f: np.ndarray = field(default_factory=lambda: np.zeros(0))
    v_ff: np.ndarray = field(default_factory=lambda: np.zeros(0))
    direction: np.ndarray = field(default_factory=lambda: np.zeros(0, int))
    v_servo: np.ndarray = field(default_factory=lambda: np.zeros(0))
    v_servo_sem: np.ndarray = field(default_factory=lambda: np.zeros(0))
    residuals: np.ndarray = field(default_factory=lambda: np.zeros(0))   # of the map fit, its points
    f_map: np.ndarray = field(default_factory=lambda: np.zeros(0))       # the map fit's offsets
    # excluded but taken steps (offset, servo mean)
    f_excluded: np.ndarray = field(default_factory=lambda: np.zeros(0))
    v_servo_excluded: np.ndarray = field(default_factory=lambda: np.zeros(0))
    servo_span: float = math.nan
    residual_rms: float = math.nan
    hysteresis_rms: float = math.nan
    hysteresis_max: float = math.nan
    g_per_offset: np.ndarray = field(default_factory=lambda: np.zeros(0))
    g_spread: float = math.nan
    drift_median: float = math.nan
    v_ff_map_min: float = math.nan
    v_ff_map_max: float = math.nan
    n_railed: int = 0
    file_check_skipped: list = field(default_factory=list)
    file_check_off: bool = False
    # kexp.calibrations.beatlock.BEATLOCK_FF_POLARITY at fit time
    polarity: float = 1.
    flags: list = field(default_factory=list)
    writeback: Optional[dict] = None

    @property
    def v_per_hz(self) -> float:
        return float(self.c[1] / self.f_halfspan)

    @property
    def v0(self) -> float:
        return float(self.c[0] - self.c[1] * self.f_center / self.f_halfspan)

    @property
    def v_per_hz_unc(self) -> float:
        return float(math.sqrt(self.cov_map[1, 1]) / self.f_halfspan)

    @property
    def v0_unc(self) -> float:
        r = self.f_center / self.f_halfspan
        var = self.cov_map[0, 0] + r * r * self.cov_map[1, 1] - 2. * r * self.cov_map[0, 1]
        return float(math.sqrt(max(var, 0.)))

    @property
    def flagged(self) -> bool:
        return bool(self.flags)

    @property
    def g_unc(self) -> float:
        return float(math.sqrt(self.cov[-1, -1]))

    def x_of(self, f):
        return (np.asarray(f, float) - self.f_center) / self.f_halfspan

    def servo_model(self, f, v_ff=0.):
        """The joint fit (reported only)."""
        x = self.x_of(f)
        return np.polyval(self.a[::-1], x) + self.g * np.asarray(v_ff, float)

    def drive(self, f):
        """The fitted servo output at no feed-forward (the line)."""
        x = np.clip(self.x_of(f), -1., 1.)
        return np.polyval(self.c[::-1], x)

    def v_ff_map(self, f):
        """The feed-forward the map applies, polarity * drive (before the
        kernel's clamp to the DAC limits)."""
        return self.polarity * self.drive(f)

    def report(self) -> str:
        def pm(v, u):
            return f"{v:.6g} +/- {u:.2g}"

        lines = [f"[beatlock ff cal] run {self.run_id}: servo vs beat offset and feed-forward, "
                 f"{self.n_used} of {self.n_taken} taken steps used ({self.n_steps} planned), "
                 f"{len(self.excluded)} excluded, {self.n_setpoints_used} offsets"]
        reasons = {}
        for e in self.excluded:
            reasons[e["reason"]] = reasons.get(e["reason"], 0) + 1
        for r, n in reasons.items():
            lines.append(f"  excluded {n}: {r}")
        lines.append(f"  range {(self.f_center - self.f_halfspan) / 1e9:.4g}-"
                     f"{(self.f_center + self.f_halfspan) / 1e9:.4g} GHz")
        r_max = float(np.max(np.abs(self.residuals))) if self.residuals.size else math.nan
        lines.append(f"  map = servo output at no feed-forward, linear fit to {self.n_map_points} steps:")
        lines.append(f"  beatlock_ff_v_per_hz = {pm(self.v_per_hz, self.v_per_hz_unc)} V/Hz "
                     f"({self.v_per_hz * 1e9:.4f} V/GHz)")
        lines.append(f"  beatlock_ff_v0 = {pm(self.v0, self.v0_unc)} V (drive extrapolated to 0 Hz offset)")
        lines.append(f"  feed-forward applied (polarity {self.polarity:+g} x drive) over the range: "
                     f"{self.v_ff_map_min:+.4g} .. {self.v_ff_map_max:+.4g} V")
        lines.append(f"  servo span (map): {self.servo_span:.4g} V; residual rms "
                     f"{self.residual_rms * 1e3:.3g} mV, max |r| {r_max * 1e3:.3g} mV")
        lines.append(f"  feed-forward seen on ch 5 (joint fit, reported only): g = {pm(self.g, self.g_unc)} "
                     f"servo V per feed-forward V")
        lines.append(f"  hysteresis (down - up, no ff): rms {self.hysteresis_rms * 1e3:.3g} mV, "
                     f"max |.| {self.hysteresis_max * 1e3:.3g} mV")
        if self.g_per_offset.size:
            g_sd = float(np.std(self.g_per_offset, ddof=1)) if self.g_per_offset.size > 1 else math.nan
            lines.append(f"  g per offset (reported only): median {np.median(self.g_per_offset):.4g}, "
                         f"std {g_sd:.3g} over {self.g_per_offset.size} groups")
        lines.append(f"  within-step drift (last - first quarter): median |.| "
                     f"{self.drift_median * 1e3:.3g} mV")
        if self.file_check_off:
            lines.append("  file-change check OFF (check_file_unchanged=False: a refit of a run whose "
                         "own write-back is in the file)")
        if self.file_check_skipped:
            lines.append(f"  file-change check skipped for {', '.join(self.file_check_skipped)} "
                         f"(not recorded by this run)")
        if self.flags:
            lines.append("  FLAGGED -- not written back:")
            lines += [f"    - {f}" for f in self.flags]
        if self.writeback is not None:
            wb = self.writeback
            if wb.get("written"):
                lines.append(f"  written to {wb['file']}:")
                lines += [f"    {ln}" for ln in wb["new_lines"]]
            else:
                lines.append(f"  not written: {wb.get('reason', '')}")
        return "\n".join(lines)


# ---- the fit -------------------------------------------------------------------

def _per_shot(ad, key, n_steps):
    arr = np.asarray(getattr(ad.data, key), dtype=float)
    return arr.reshape(-1, n_steps)


def _ols(A, y):
    """OLS y = A @ coef; covariance scaled by the residual variance."""
    n, m = A.shape
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - A @ coef
    if n <= m:
        return coef, np.full((m, m), math.nan), res
    s2 = float(res @ res) / (n - m)
    cov = s2 * np.linalg.inv(A.T @ A)
    return coef, cov, res


def fit_beatlock_ff(ad, bl_module=None, check_file_unchanged=True) -> BeatlockFFCal:
    """Fit a run of beatlock_feed_forward_map.py (atomdata, loaded without images)."""
    if bl_module is None:
        import kexp.calibrations.beatlock as bl_module
    p = ad.p
    cal = BeatlockFFCal(run_id=int(ad.run_info.run_id))
    cal.polarity = float(getattr(bl_module, "BEATLOCK_FF_POLARITY", 1.))
    lo, hi = float(p.f_beatlock_ff_cal_lo), float(p.f_beatlock_ff_cal_hi)
    cal.f_center, cal.f_halfspan = 0.5 * (lo + hi), 0.5 * (hi - lo)
    rail = float(p.v_beatlock_servo_rail)
    n_samples = int(p.N_beatlock_ff_cal_samples)

    n_steps = np.asarray(ad.data.bl_f_offset).shape[-1]
    f = _per_shot(ad, "bl_f_offset", n_steps)
    shot = np.repeat(np.arange(f.shape[0]), n_steps).reshape(f.shape)
    cols = {k: _per_shot(ad, f"bl_{k}", n_steps).reshape(-1)
            for k in ("v_ff", "direction", "v_servo", "v_servo_std", "v_servo_min",
                      "v_servo_max", "v_servo_first", "v_servo_last")}
    f, shot = f.reshape(-1), shot.reshape(-1)
    cal.n_steps = f.size

    keep = np.zeros(f.size, bool)
    taken = np.isfinite(f) & (f != 0.)
    for i in range(f.size):
        reason = None
        if not taken[i]:
            reason = "step not taken"
        elif not all(np.isfinite(cols[k][i]) for k in ("v_ff", "v_servo", "v_servo_min", "v_servo_max")):
            reason = "non-finite reading"
        elif max(abs(cols["v_servo_min"][i]), abs(cols["v_servo_max"][i])) >= rail:
            reason = f"servo read at or beyond the rail (|v| >= {rail:g} V): lock may be lost"
            cal.n_railed += 1
        if reason is None:
            keep[i] = True
        elif taken[i]:
            cal.excluded.append({"step": i, "f_offset": float(f[i]), "reason": reason})
    cal.n_taken = int(taken.sum())
    cal.n_used = int(keep.sum())
    cal.f, cal.v_ff = f[keep], cols["v_ff"][keep]
    cal.direction = cols["direction"][keep].astype(int)
    cal.v_servo = cols["v_servo"][keep]
    cal.v_servo_sem = cols["v_servo_std"][keep] / math.sqrt(n_samples)
    cal.f_excluded = f[taken & ~keep]
    cal.v_servo_excluded = cols["v_servo"][taken & ~keep]
    cal.n_setpoints_used = int(np.unique(cal.f).size)

    # the map: linear fit of the servo output at no feed-forward
    zero_ff = cal.v_ff == 0.
    cal.n_map_points = int(zero_ff.sum())
    if cal.n_map_points > POLY_DEGREE + 1:
        x0 = cal.x_of(cal.f[zero_ff])
        A0 = np.column_stack([x0 ** k for k in range(POLY_DEGREE + 1)])
        coef, cov0, res = _ols(A0, cal.v_servo[zero_ff])
        cal.c = coef
        cal.cov_map = cov0
        cal.c_unc = np.sqrt(np.clip(np.diag(cov0), 0., None))
        cal.residuals, cal.f_map = res, cal.f[zero_ff]
        cal.residual_rms = float(np.sqrt(np.mean(res ** 2)))
        xx = np.linspace(-1., 1., 201)
        drive = cal.drive(cal.f_center + cal.f_halfspan * xx)
        cal.servo_span = float(drive.max() - drive.min())
        vmap = cal.polarity * drive
        cal.v_ff_map_min, cal.v_ff_map_max = float(vmap.min()), float(vmap.max())
    # joint fit, reported only: does the feed-forward show on ch 5?
    if cal.n_used > POLY_DEGREE + 2 and np.unique(cal.v_ff).size > 1:
        x = cal.x_of(cal.f)
        A = np.column_stack([x ** k for k in range(POLY_DEGREE + 1)] + [cal.v_ff])
        coef, cov, _ = _ols(A, cal.v_servo)
        cal.a, cal.g, cal.cov = coef[:-1], float(coef[-1]), cov

    # hysteresis: per (shot, offset), down - up at no feed-forward
    hyst = []
    used_shot = shot[keep]
    zero = cal.v_ff == 0.
    for s in np.unique(used_shot):
        for fo in np.unique(cal.f):
            sel = (used_shot == s) & (cal.f == fo) & zero
            up = cal.v_servo[sel & (cal.direction > 0)]
            dn = cal.v_servo[sel & (cal.direction < 0)]
            if up.size and dn.size:
                hyst.append(dn.mean() - up.mean())
    if hyst:
        hyst = np.asarray(hyst)
        cal.hysteresis_rms = float(np.sqrt(np.mean(hyst ** 2)))
        cal.hysteresis_max = float(np.max(np.abs(hyst)))

    # g per (shot, offset, direction): slope of servo vs feed-forward
    gs = []
    for s in np.unique(used_shot):
        for fo in np.unique(cal.f):
            for d in (1, -1):
                sel = (used_shot == s) & (cal.f == fo) & (cal.direction == d)
                if np.unique(cal.v_ff[sel]).size >= 2:
                    gs.append(np.polyfit(cal.v_ff[sel], cal.v_servo[sel], 1)[0])
    cal.g_per_offset = np.asarray(gs)
    if cal.g_per_offset.size >= 2 and math.isfinite(cal.g) and cal.g != 0:
        cal.g_spread = float(np.std(cal.g_per_offset, ddof=1) / abs(cal.g))

    drift = (cols["v_servo_last"] - cols["v_servo_first"])[keep]
    if drift.size:
        cal.drift_median = float(np.median(np.abs(drift)))

    # FLAG_RULES, in order
    span = cal.servo_span
    if cal.n_setpoints_used < MIN_SETPOINTS:
        cal.flags.append(f"only {cal.n_setpoints_used} distinct offsets used (< {MIN_SETPOINTS})")
    vals = list(cal.c) + list(cal.c_unc)
    if not all(math.isfinite(v) for v in vals) or any(u <= 0 for u in cal.c_unc):
        cal.flags.append("map fit not finite, or an uncertainty <= 0")
    if cal.n_railed:
        cal.flags.append(f"{cal.n_railed} steps read the servo at or beyond the rail ({rail:g} V)")
    if math.isfinite(span) and math.isfinite(cal.residual_rms) and cal.residual_rms > MAX_RESIDUAL_FRAC * span:
        cal.flags.append(f"residual rms {cal.residual_rms * 1e3:.3g} mV > {MAX_RESIDUAL_FRAC:.0%} of the "
                         f"span {span:.3g} V: the model does not describe the data")
    if math.isfinite(span) and math.isfinite(cal.hysteresis_rms) and cal.hysteresis_rms > MAX_HYSTERESIS_FRAC * span:
        cal.flags.append(f"hysteresis rms {cal.hysteresis_rms * 1e3:.3g} mV > {MAX_HYSTERESIS_FRAC:.0%} "
                         f"of the span: a one-valued map is off by that much")
    if math.isfinite(span) and math.isfinite(cal.drift_median) and cal.drift_median > MAX_DRIFT_FRAC * span:
        cal.flags.append(f"median within-step drift {cal.drift_median * 1e3:.3g} mV > {MAX_DRIFT_FRAC:.0%} "
                         f"of the span: not settled (raise t_beatlock_ff_cal_settle)")
    if cal.n_taken and (cal.n_taken - cal.n_used) > MAX_EXCLUDED_FRACTION * cal.n_taken:
        cal.flags.append(f"{cal.n_taken - cal.n_used} of {cal.n_taken} taken steps excluded "
                         f"(> {MAX_EXCLUDED_FRACTION:.0%})")
    if math.isfinite(cal.v_ff_map_min) and (cal.v_ff_map_min < bl_module.BEATLOCK_FF_V_MIN
                                            or cal.v_ff_map_max > bl_module.BEATLOCK_FF_V_MAX):
        cal.flags.append(f"the map spans {cal.v_ff_map_min:+.3g} .. {cal.v_ff_map_max:+.3g} V, outside "
                         f"[{bl_module.BEATLOCK_FF_V_MIN:g}, {bl_module.BEATLOCK_FF_V_MAX:g}] V")
    if int(p.beatlock_sign) != int(bl_module.BEATLOCK_FF_SIGN):
        cal.flags.append(f"run beatlock_sign {p.beatlock_sign} != BEATLOCK_FF_SIGN {bl_module.BEATLOCK_FF_SIGN}")
    cal.file_check_off = not check_file_unchanged
    try:
        in_file = {k: float(v[1]) for k, v in read_calibration_literals().items()}
        recorded = [k for k in WRITTEN_NAMES if hasattr(p, f"{k}_at_start")]
        cal.file_check_skipped = [k for k in WRITTEN_NAMES if k not in recorded]
        changed = [k for k in recorded if in_file[k] != float(getattr(p, f"{k}_at_start"))]
        if changed and check_file_unchanged:
            cal.flags.append(f"{calibration_file().name} changed since the run started ({', '.join(changed)})")
    except Exception as e:
        cal.flags.append(f"could not read {calibration_file().name}: {e}")
    return cal


# ---- the file edit -----------------------------------------------------------------

def _line_re(name):
    from waxx.calibration.precision import NUM_RE
    return re.compile(rf"^{name}\s*=\s*(?P<lit>{NUM_RE})\s*(?:#.*)?$")


def read_calibration_literals(text: Optional[str] = None) -> dict:
    """{name: (line index, literal text)} for the one active module-level
    assignment of each written constant. Raises ValueError when there is not exactly one."""
    if text is None:
        text = calibration_file().read_bytes().decode("utf-8")
    lines = text.splitlines()
    out = {}
    for name in WRITTEN_NAMES:
        pat = _line_re(name)
        hits = [(i, m.group("lit")) for i, ln in enumerate(lines) if (m := pat.match(ln))]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} active '{name} = <number>' lines (need exactly one)")
        out[name] = hits[0]
    return out


def _module_values(text) -> dict:
    vals = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in WRITTEN_NAMES:
            vals[node.targets[0].id] = ast.literal_eval(node.value)
    return vals


def _new_values(cal: BeatlockFFCal) -> dict:
    """{name: (value, uncertainty or None, unit)}"""
    return {
        "beatlock_ff_cal_run_id": (cal.run_id, None, ""),
        "beatlock_ff_v_per_hz": (cal.v_per_hz, cal.v_per_hz_unc, "V/Hz"),
        "beatlock_ff_v0": (cal.v0, cal.v0_unc, "V"),
    }


def write_calibration(cal: BeatlockFFCal, *, date: Optional[str] = None,
                      dry_run: bool = False) -> dict:
    """Write cal's map into kexp/calibrations/beatlock.py. Refuses a flagged
    result. Returns {written, file, old_lines, new_lines, reason}."""
    from waxx.calibration._lock import file_lock, replace_bytes
    from waxx.calibration.precision import format_value

    path = calibration_file()
    rep = {"written": False, "file": str(path), "old_lines": [], "new_lines": [], "reason": ""}
    if cal.flagged:
        rep["reason"] = "the result is flagged: " + "; ".join(cal.flags)
        return rep
    date = date or datetime.date.today().isoformat()
    new = _new_values(cal)
    with file_lock(path):
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        eol = "\r\n" if "\r\n" in text else "\n"
        lines = text.split(eol)
        try:
            found = read_calibration_literals(text)
        except ValueError as e:
            rep["reason"] = str(e)
            return rep
        lits = {}
        # bottom-up, so an insert does not move the lines above it
        for name, (idx, old_lit) in sorted(found.items(), key=lambda kv: -kv[1][0]):
            value, unc, unit = new[name]
            if name == "beatlock_ff_cal_run_id":
                lit = str(int(value))
            elif unc is None:
                lit = repr(float(value))
            else:
                lit = format_value(value, unc, old_lit)
            lits[name] = lit
            tag = f"#{cal.run_id}, {date}"
            if unc is None:
                new_line = f"{name} = {lit} {('# ' + unit + ' ') if unit else ''}{tag}"
            else:
                new_line = f"{name} = {lit} # +/- {unc:.2g} {unit} {tag}"
            old_line = lines[idx]
            lines[idx] = "# " + old_line
            lines.insert(idx + 1, new_line)
            rep["old_lines"].insert(0, old_line)
            rep["new_lines"].insert(0, new_line)
        new_text = eol.join(lines)
        got = _module_values(new_text)
        for name, lit in lits.items():
            if got.get(name) != ast.literal_eval(lit):
                rep["reason"] = f"verification failed: {name} would be {got.get(name)!r}, not {lit}"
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


# ---- entry points --------------------------------------------------------------------

def calibrate_run(run_id: int, *, write_back: bool = False, out=print,
                  check_file_unchanged: bool = True) -> BeatlockFFCal:
    """Load the run (read-only, no images), fit, print the report, and write
    the map when write_back and nothing is flagged and the submitter did not
    veto ($WAXX_CAL_NO_WRITE_BACK). check_file_unchanged=False: refit an older
    run on purpose (its own write-back may be in the file); the report says so."""
    from kexp.config.calibration import CALIBRATION_CONFIG
    from waxx.calibration.emit import vetoed

    ad = CALIBRATION_CONFIG.load_run(int(run_id), needs_images=False)
    cal = fit_beatlock_ff(ad, check_file_unchanged=check_file_unchanged)
    if write_back:
        if vetoed():
            cal.writeback = {"written": False, "reason": "vetoed ($WAXX_CAL_NO_WRITE_BACK)"}
        else:
            cal.writeback = write_calibration(cal)
    out(cal.report())
    return cal


def plot_beatlock_ff_cal(cal: BeatlockFFCal):
    """Servo output vs beat offset (each feed-forward value, up and down
    sweeps) with the fit; residuals; the feed-forward map."""
    import matplotlib.pyplot as plt
    fig, (ax, axr, axm) = plt.subplots(3, 1, figsize=(6.5, 8.5), sharex=True,
                                       gridspec_kw={"height_ratios": [3, 1, 2]})
    fg = cal.f / 1e9
    for j, v in enumerate(np.unique(cal.v_ff)):
        for d, mk, fill in ((1, "o", True), (-1, "s", False)):
            sel = (cal.v_ff == v) & (cal.direction == d)
            if not sel.any():
                continue
            ax.errorbar(fg[sel], cal.v_servo[sel], yerr=cal.v_servo_sem[sel], fmt=mk, ms=4,
                        color=f"C{j}", mfc=f"C{j}" if fill else "none", capsize=2,
                        label=f"ff {v:+g} V, {'up' if d > 0 else 'down'}")
    if cal.f_excluded.size:
        ax.plot(cal.f_excluded / 1e9, cal.v_servo_excluded, "x", color="C3",
                label=f"excluded ({cal.f_excluded.size})")
    ff = np.linspace(cal.f_center - cal.f_halfspan, cal.f_center + cal.f_halfspan, 200)
    if np.all(np.isfinite(cal.c)):
        ax.plot(ff / 1e9, cal.drive(ff), "-", lw=1, color="k", label="linear fit, no feed-forward")
        axr.plot(cal.f_map / 1e9, cal.residuals * 1e3, "o", ms=3)
        axm.plot(ff / 1e9, cal.v_ff_map(ff), "-", color="C4", label="map (before clamp)")
    axr.axhline(0., color="0.5", lw=0.8)
    ax.set_ylabel("servo output (V)")
    axr.set_ylabel("residual, no ff (mV)")
    axm.set_ylabel("feed-forward (V)")
    axm.set_xlabel("beat offset (GHz)")
    ax.legend(fontsize=7, ncol=2)
    ax.set_title(f"run {cal.run_id}  |  beat lock servo output vs beat offset, by feed-forward")
    axm.set_title(f"run {cal.run_id}  |  feed-forward applied = {cal.polarity:+g} x servo output at no feed-forward",
                  fontsize=9)
    fig.tight_layout()
    return fig


# ---- the jump test ---------------------------------------------------------------------

def jump_response(ad) -> dict:
    """Arrays of a beatlock_feed_forward_jump_test.py run, every taken step:
    mode (0 = feed-forward held at 0, 1 = from the map), direction (+1 = a -> b),
    t_after (s), v_before / v_after (V, servo just before the jump and t_after
    after it), shot. Not-taken steps (t_after non-finite or 0.0) are dropped and
    counted in 'n_not_taken'."""
    n = np.asarray(ad.data.jt_t_after).shape[-1]
    get = lambda k: np.asarray(getattr(ad.data, k), dtype=float).reshape(-1, n)
    t = get("jt_t_after")
    shot = np.repeat(np.arange(t.shape[0]), n)
    out = {"t_after": t.reshape(-1), "shot": shot}
    for k in ("mode", "direction", "f_from", "f_to", "v_ff_from", "v_ff_to", "v_before", "v_after"):
        out[k] = get(f"jt_{k}").reshape(-1)
    taken = np.isfinite(out["t_after"]) & (out["t_after"] != 0.)
    res = {k: v[taken] for k, v in out.items()}
    res["n_not_taken"] = int((~taken).sum())
    res["run_id"] = int(ad.run_info.run_id)
    return res


def plot_jump_response(jr: dict):
    """Servo output change after the jump (v_after - v_before) vs time after the
    jump, both directions, with and without feed-forward (mean over shots,
    bars = std over shots)."""
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, d, name in ((axes[0], 1, "a -> b"), (axes[1], -1, "b -> a")):
        for mode, label in ((0, "feed-forward held at 0"), (1, "feed-forward from map")):
            sel = (jr["direction"] == d) & (jr["mode"] == mode)
            if not sel.any():
                continue
            ts = np.unique(jr["t_after"][sel])
            dv = jr["v_after"] - jr["v_before"]
            m = np.array([dv[sel & (jr["t_after"] == t)].mean() for t in ts])
            s = np.array([dv[sel & (jr["t_after"] == t)].std() for t in ts])
            ax.errorbar(ts * 1e6, m, yerr=s, fmt="o-", ms=3, capsize=2, label=label)
        ax.set_xscale("log")
        ax.axhline(0., color="0.5", lw=0.8)
        ax.set_xlabel("time after jump (us)")
        ax.set_title(f"run {jr['run_id']}  |  servo change after jump {name}", fontsize=9)
        ax.legend(fontsize=7)
    axes[0].set_ylabel("servo output - before jump (V)")
    fig.tight_layout()
    return fig
