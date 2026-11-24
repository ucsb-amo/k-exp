"""Light-shift <-> integrated APD calibration, 2026-11-23 (session 2026-11-23_16-27_1).

Usage:  python -m kexp.analysis.calibrations.lightshift_apd.cal APD_BEFORE LS APD_AFTER [--out DIR]
(moved here 2026-11-23 from the session folder outputs\2026-11-23_imaging_ls_servo\analyze_cal.py)

Reading rule (written 16:4x before any of these runs was loaded):
- APD runs: per (amp, t) mean and SE of v_per_t = (v_light - v_dark)/t over the 20 repeats; every shot used, NaNs
  counted and reported. Per t, a weighted straight-line fit v/t = a*amp + b (chi2/dof and max |resid|/SE printed).
  t-flatness: ratio of each t's fitted slope a to the 100 us slope.
- Primary v/t at the light-shift amps: the 100 us straight-line fit evaluated at the amp (fit covariance), MEAN of the
  before and after runs; half their difference is added in quadrature as a drift term and also printed on its own.
  If chi2/dof of that fit > 3, that is reported as nonlinearity (the primary number is not changed).
- LS run: waxa ramsey_light_shift(ad) (signal atom_number, on/off axis auto-detected, t_pulse = t_ramsey), one shift
  per amp. Lock line (frequency_detuned_raman) printed beside it.
- Slope: f = S * (v/t) through the origin, weighted, errors in both (effective variance), iterated. Also a fit with
  an intercept, to test the zero offset. Compared with the current 2.993 Hz/(V/s) (75913/75914, 2026-08).
"""
import os
import sys
import json
import argparse
import numpy as np
from waxa import atomdata
from waxa.analysis.lightshift.ramsey_phase import ramsey_light_shift

OUT = os.getcwd()   # results go here; set by --out (main) or by assigning OUT
T_PRIMARY = 100e-6
S_OLD = 2.993175961841646


def wlinfit(x, y, s):
    """Weighted y = a x + b. Returns (a, b), cov, chi2, dof."""
    w = 1.0 / s**2
    A = np.vstack([x, np.ones_like(x)]).T
    cov = np.linalg.inv(A.T @ (A * w[:, None]))
    p = cov @ (A.T @ (w * y))
    r = (y - A @ p) / s
    return p, cov, float(np.sum(r**2)), len(x) - 2, r


def apd_run(rid):
    ad = atomdata(rid, roi_id='auto', lite=False)
    names = list(ad.xvarnames)
    i_amp, i_t = names.index('amp_imaging'), names.index('t_img_pulse')
    amp_all = np.asarray(ad.xvars[i_amp], float)
    t_vals = np.asarray(ad.xvars[i_t], float)
    vpt = np.asarray(ad.data.v_per_t, float).reshape(len(amp_all), len(t_vals))
    vd = np.asarray(ad.data.v_dark, float).ravel()
    n_nan = int(np.sum(~np.isfinite(vpt)))
    amps = np.unique(amp_all)
    mean = np.array([[np.nanmean(vpt[amp_all == a, j]) for j in range(len(t_vals))] for a in amps])
    sem = np.array([[np.nanstd(vpt[amp_all == a, j], ddof=1) / np.sqrt(np.sum(np.isfinite(vpt[amp_all == a, j])))
                     for j in range(len(t_vals))] for a in amps])
    fits = {}
    for j, t in enumerate(t_vals):
        p, cov, chi2, dof, r = wlinfit(amps, mean[:, j], sem[:, j])
        fits[float(t)] = dict(p=p, cov=cov, chi2=chi2, dof=dof, maxres=float(np.max(np.abs(r))))
    print(f"\n=== APD run {rid}: {vpt.size} shots, {n_nan} NaN; v_dark mean {np.nanmean(vd)*1e3:.2f} mV, "
          f"SD {np.nanstd(vd)*1e3:.2f} mV")
    for t, f in fits.items():
        a, b = f['p']
        ea, eb = np.sqrt(np.diag(f['cov']))
        print(f"  t {t*1e6:5.0f} us: v/t = ({a:.5g} +/- {ea:.2g}) * amp + ({b:.4g} +/- {eb:.2g}) V/s; "
              f"chi2/dof {f['chi2']:.1f}/{f['dof']} = {f['chi2']/f['dof']:.2f}; max |res|/SE {f['maxres']:.1f}")
    a0 = fits[T_PRIMARY]['p'][0]
    for t, f in fits.items():
        print(f"  slope ratio t {t*1e6:.0f} / 100 us: {f['p'][0]/a0:.4f} +/- "
              f"{np.sqrt(f['cov'][0,0]/a0**2 + fits[T_PRIMARY]['cov'][0,0]*f['p'][0]**2/a0**4):.4f}")
    return dict(rid=rid, amps=amps, t=t_vals, mean=mean, sem=sem, fits=fits, vdark=vd)


def vpt_at(apd, amp, t=T_PRIMARY):
    f = apd['fits'][t]
    J = np.array([amp, 1.0])
    return float(J @ f['p']), float(np.sqrt(J @ f['cov'] @ J))


def lock_line(ad):
    try:
        f = np.asarray(ad.data.frequency_detuned_raman, float).ravel()
        ts = np.asarray(ad.timestamp_shot_end, float).ravel()
        f = f[np.argsort(ts)]
        ok = f != 0
        fr = f[ok] / 1e9
        steps = np.abs(np.diff(fr)) * 1e3
        return (f"lock: read {ok.mean()*100:.0f} %, mean {fr.mean():.4f} GHz, SD {fr.std()*1e3:.1f} MHz, "
                f"SD last 20 {fr[-20:].std()*1e3:.1f} MHz, max step {steps.max():.1f} MHz")
    except Exception as e:  # report, never hide
        return f"lock: could not read ({e!r})"


PIN_KEYS = (("t_raman_pi_pulse", 1e6, "us"), ("frequency_raman_transition", 1.0, "Hz"))


def pins_report(ad):
    """Printed FIRST: the pi time and Raman resonance the light-shift run used, next to ExptParams now.

    The Ramsey pulses are t_pi/2 long and sit on the resonance, so stale values cost contrast and add a
    phase offset that reads as light shift. Returns True when the run's values equal ExptParams now.
    """
    from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
    now = ExptParams()
    rid = ad.run_info.run_id
    print(f"\n=== CHECK FIRST: pi time and Raman resonance (light-shift run {rid} vs ExptParams now)")
    same = True
    for key, scale, unit in PIN_KEYS:
        used = float(np.ravel(getattr(ad.p, key))[0])
        cur = float(getattr(now, key))
        ok = np.isclose(used, cur, rtol=0, atol=abs(cur) * 1e-12)
        same &= bool(ok)
        print(f"  {key}: run {used * scale:.10g} {unit}, ExptParams now {cur * scale:.10g} {unit}"
              f"{'' if ok else '   <-- DIFFERENT'}")
    if same:
        print("  same as ExptParams. They are only as fresh as the last Rabi / Ramsey resonance written there:")
        print("  check the run ids and dates on those two lines in kexp/config/expt_params.py.")
    else:
        print("  !! the run did not use the values in ExptParams. Either ExptParams is stale (update it: comment")
        print("  !! out the old line, tag the new one) or the run used older values (then redo the run).")
    return same


def ls_run(rid):
    ad = atomdata(rid, roi_id='auto', lite=False)
    pins_report(ad)
    ls = ramsey_light_shift(ad)
    amps = np.asarray(ls.scan_values[list(ls.scan_names).index('amp_imaging')], float)
    f = np.ravel(ls.f_lightshift_Hz)
    e = np.ravel(ls.f_lightshift_err_Hz)
    print(f"\n=== light-shift run {rid} ({ls.signal_name}, t_pulse {ls.t_pulse*1e6:.2f} us, ref axis {ls.reference_name})")
    for a, fi, ei, fit in zip(amps, f, e, np.ravel(ls.fits)):
        print(f"  amp {a:.2f}: {fi/1e3:7.2f} +/- {ei/1e3:.2f} kHz  (fringe fit ok {fit.ok}, amplitude {fit.amplitude:.3g})")
    print("  " + lock_line(ad))
    return dict(rid=rid, amps=amps, f=f, e=e)


def slope_fit(x, sx, y, sy, intercept=False):
    S = np.sum(x * y) / np.sum(x * x)
    b = 0.0
    for _ in range(20):
        s = np.sqrt(sy**2 + (S * sx)**2)
        if intercept:
            p, cov, chi2, dof, _ = wlinfit(x, y, s)
            S, b = p
        else:
            w = 1 / s**2
            S = np.sum(w * x * y) / np.sum(w * x * x)
            cov = np.array([[1 / np.sum(w * x * x)]])
            chi2 = float(np.sum(((y - S * x) / s)**2)); dof = len(x) - 1
    return S, b, cov, chi2, dof


def main(rb, rl, ra):
    ls = ls_run(rl)   # first, so the pi time / resonance check is at the top of the output
    before, after = apd_run(rb), apd_run(ra)
    x, sx, rows = [], [], []
    print(f"\n=== v/t at the light-shift amps (t {T_PRIMARY*1e6:.0f} us fits)")
    for a in ls['amps']:
        vb, eb = vpt_at(before, a); va, ea = vpt_at(after, a)
        drift = 0.5 * (va - vb)
        xm = 0.5 * (vb + va); sm = np.sqrt(0.25 * (eb**2 + ea**2) + drift**2)
        print(f"  amp {a:.2f}: before {vb:.1f} +/- {eb:.1f}, after {va:.1f} +/- {ea:.1f} V/s "
              f"(after-before {va-vb:+.1f} = {100*(va-vb)/vb:+.2f} %) -> {xm:.1f} +/- {sm:.1f}")
        x.append(xm); sx.append(sm)
    x, sx = np.array(x), np.array(sx)
    S, _, cov, chi2, dof = slope_fit(x, sx, ls['f'], ls['e'])
    eS = np.sqrt(cov[0, 0])
    S2, b2, cov2, chi22, dof2 = slope_fit(x, sx, ls['f'], ls['e'], intercept=True)
    print(f"\n=== slope through origin: S = {S:.4f} +/- {eS:.4f} Hz/(V/s), chi2/dof {chi2:.2f}/{dof}")
    print(f"    vs current {S_OLD:.4f}: ratio {S/S_OLD:.3f} +/- {eS/S_OLD:.3f}")
    print(f"    with intercept: S = {S2:.4f} +/- {np.sqrt(cov2[0,0]):.4f}, intercept {b2/1e3:.2f} +/- "
          f"{np.sqrt(cov2[1,1])/1e3:.2f} kHz, chi2/dof {chi22:.2f}/{dof2}")
    for a, xi, fi, ei in zip(ls['amps'], x, ls['f'], ls['e']):
        print(f"    per-amp ratio f/(v/t) at amp {a:.2f}: {fi/xi:.4f} +/- {ei/xi:.4f}")
    res = dict(runs=dict(apd_before=rb, ls=rl, apd_after=ra), amps=ls['amps'].tolist(), vpt=x.tolist(),
               vpt_err=sx.tolist(), f_ls=ls['f'].tolist(), f_ls_err=ls['e'].tolist(), S=S, S_err=eS,
               chi2=chi2, dof=dof, S_with_intercept=S2, intercept_Hz=b2, intercept_err_Hz=float(np.sqrt(cov2[1, 1])))
    with open(OUT + r"\cal_result.json", "w") as fh:
        json.dump(res, fh, indent=1)
    print(f"\nwritten {OUT}\\cal_result.json")


if __name__ == "__main__":
    _p = argparse.ArgumentParser(description="light shift <-> integrated APD slope")
    _p.add_argument("runs", type=int, nargs=3, metavar=("APD_BEFORE", "LS", "APD_AFTER"))
    _p.add_argument("--out", default=os.getcwd(), help="folder for cal_result.json (default: here)")
    _a = _p.parse_args()
    OUT = _a.out
    main(*_a.runs)
