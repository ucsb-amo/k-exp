"""Multi-pulse light shift + APD bracket, 2026-11-23 (session 2026-11-23_16-27_1).

Usage:  python -m kexp.analysis.calibrations.lightshift_apd.multipulse APD_BEFORE LS APD_AFTER [--out DIR]
(moved here 2026-11-23 from the session folder outputs\2026-11-23_imaging_ls_servo\analyze_multipulse.py)

Reading rule (written 19:2x, before any of these runs exists):
- LS run (lightshift_multipulse_1123.py): waxa ramsey_phase_scan(ad, 'atom_number', reference_xvar='pulse_config',
  reference_value=0), the ramsey_light_shift defaults (sign -1, window from -pi/2): one wrapped phase shift per
  (amp, config 1..3); every shot used; fits that are not ok are counted and their cells reported, not dropped.
  (Option B, user 19:4x: configs 1 = 1 x 5 us, 2 = 1 x 20 us, 3 = 8 x 2.5 us; the 4 x 5 us config was dropped.)
- Unwrap: config 1 (1 x 5 us) is taken as wrapped (its shift is < 2 rad at amp 0.4). The 20 us configs (2, 3) get
  the 2 pi branch nearest 4 x phi_1. A cell is flagged AMBIGUOUS when 4 sigma_1 > pi/3 or when the chosen branch is
  > 3 combined sigma from the prediction; flagged cells are reported and left out of the fits, with the count.
  Cross-check: the branch chosen from config 2 (1 x 20 us) must agree for config 3.
- Edge model, phi / 2 pi = f (T_on + K delta), T_on the nominal on-time, K the pulse count:
  (a) per amp, weighted linear fit in (f, f delta) over configs 1-3 -> f, delta, chi2 (dof 1);
  (b) global: one f per amp, one delta common to all amps (curve_fit, absolute sigma); chi2/dof printed, and the
      errors scaled by sqrt(chi2/dof) printed beside them when chi2/dof > 1 (the unscaled ones are primary).
  Naive per-config f = phi / (2 pi T_on) printed too (config 1 = the 96789 method).
- Contrast: fringe amplitude per config / the no-light fringe amplitude, per amp.
- APD runs: analyze_cal.apd_run (per-t lines, 100 us line at each amp, bracket mean, half-difference drift term).
  APD edge: per amp, weighted fit v = r t + r delta_APD over the 50/100/150 us windows (v = (v/t) t), delta_APD.
- Slope (NOT written back by this script): primary S = f_global / (v/t at 100 us, bracket mean), through the origin as
  in analyze_cal; cross-check S from config-1 naive f (the 96789 method). Compared with 1.898 (96789) and 2.993.
- Raman lock line printed beside the LS result.
"""
import os
import sys
import json
import argparse
import numpy as np
from scipy.optimize import curve_fit
from waxa import atomdata
from waxa.analysis.ramsey.phase_scan import ramsey_phase_scan
from . import cal as ac

OUT = os.getcwd()   # results go here; set by --out (main) or by assigning OUT
# pulse_config (option B, user 19:4x): 1 = 1 x 5 us, 2 = 1 x 20 us, 3 = 8 x 2.5 us (0 = no light)
T_ON = {1: 5e-6, 2: 20e-6, 3: 20e-6}
K = {1: 1, 2: 1, 3: 8}
S_9678 = 1.898


def ls_scan(rid):
    ad = atomdata(rid, roi_id='auto', lite=False)
    ac.pins_report(ad)
    sc = ramsey_phase_scan(ad, 'atom_number', reference_xvar='pulse_config', reference_value=0)
    names = list(sc.scan_names)
    ia, ic = names.index('amp_imaging'), names.index('pulse_config')
    amps = np.asarray(sc.scan_values[ia], float)
    cfgs = np.asarray(sc.scan_values[ic]).astype(int)
    ph = np.moveaxis(np.asarray(sc.phase_shift, float), (ia, ic), (0, 1))
    eph = np.moveaxis(np.asarray(sc.phase_shift_err, float), (ia, ic), (0, 1))
    fits = np.moveaxis(np.asarray(sc.fits, dtype=object), (ia, ic), (0, 1))
    # reference_fits has the scan shape (one copy of the no-light fringe per lit cell)
    ref = (np.moveaxis(np.asarray(sc.reference_fits, dtype=object), (ia, ic), (0, 1))
           if sc.reference_fits is not None else None)
    print(f"\n=== multi-pulse LS run {rid}: cells {ph.shape}, signal {sc.signal_name}, reference {sc.reference_name}")
    n_bad = sum(not f.ok for f in fits.ravel())
    print(f"  fringe fits not ok: {n_bad}/{fits.size}" +
          ("" if not n_bad else " at " + ", ".join(f"amp {amps[i]:.2f} cfg {cfgs[j]}"
                                                   for (i, j), f in np.ndenumerate(fits) if not f.ok)))
    print("  " + ac.lock_line(ad))
    return dict(ad=ad, amps=amps, cfgs=list(cfgs), ph=ph, eph=eph, fits=fits, ref=ref)


def unwrap(ls):
    amps, cfgs, ph, eph = ls['amps'], ls['cfgs'], ls['ph'], ls['eph']
    j1, j2 = cfgs.index(1), cfgs.index(2)
    phu = np.full_like(ph, np.nan)
    flag = np.zeros(ph.shape, bool)
    for i, a in enumerate(amps):
        phu[i, j1] = ph[i, j1]
        pred, spred = 4 * ph[i, j1], 4 * eph[i, j1]
        for j, c in enumerate(cfgs):
            if c == 1:
                continue
            n = np.round((pred - ph[i, j]) / (2 * np.pi))
            phu[i, j] = ph[i, j] + 2 * np.pi * n
            sc = np.hypot(spred, eph[i, j])
            if spred > np.pi / 3 or abs(phu[i, j] - pred) > 3 * sc:
                flag[i, j] = True
        # cross-check from the 1 x 20 us config
        for j, c in enumerate(cfgs):
            if c == 3:
                n2 = np.round((phu[i, j2] - ph[i, j]) / (2 * np.pi))
                if not np.isclose(ph[i, j] + 2 * np.pi * n2, phu[i, j]):
                    print(f"  !! amp {a:.2f} cfg {c}: branch from cfg 2 differs from the one from cfg 1 -> AMBIGUOUS")
                    flag[i, j] = True
    print("\n  phase shift (rad, unwrapped) and naive f = phi/(2 pi T_on):")
    for i, a in enumerate(amps):
        row = []
        for j, c in enumerate(cfgs):
            f = phu[i, j] / (2 * np.pi * T_ON[c]); ef = eph[i, j] / (2 * np.pi * T_ON[c])
            row.append(f"cfg {c} ({K[c]}x{T_ON[c]/K[c]*1e6:.1f}us) {phu[i, j]:6.3f}+/-{eph[i, j]:.3f} "
                       f"= {f/1e3:6.2f}+/-{ef/1e3:5.2f} kHz{' AMBIG' if flag[i, j] else ''}")
        print(f"  amp {a:.2f}:\n    " + "\n    ".join(row))
    print(f"  ambiguous cells left out of the fits: {int(flag.sum())}/{flag.size}")
    return phu, flag


def contrast(ls):
    amps, cfgs, fits, ref = ls['amps'], ls['cfgs'], ls['fits'], ls['ref']
    print("\n  contrast = fringe amplitude / no-light amplitude:")
    for i, a in enumerate(amps):
        r = ref[i, 0].amplitude if ref is not None else np.nan
        print(f"  amp {a:.2f}: ref {r:.3g}; " + ", ".join(f"cfg {c} {fits[i, j].amplitude / r:.2f}"
                                                         for j, c in enumerate(cfgs)))


def edge_fits(ls, phu, flag):
    amps, cfgs, eph = ls['amps'], ls['cfgs'], ls['eph']
    T = np.array([T_ON[c] for c in cfgs]); Kc = np.array([K[c] for c in cfgs], float)
    print("\n  (a) per amp: phi/2pi = f T_on + (f delta) K")
    per = []
    for i, a in enumerate(amps):
        m = ~flag[i] & np.isfinite(phu[i])
        y, s = phu[i, m] / (2 * np.pi), eph[i, m] / (2 * np.pi)
        A = np.vstack([T[m], Kc[m]]).T
        w = 1 / s**2
        cov = np.linalg.inv(A.T @ (A * w[:, None])); p = cov @ (A.T @ (w * y))
        chi2 = float(np.sum(((y - A @ p) / s)**2)); dof = int(m.sum()) - 2
        f, c = p; d = c / f
        ed = abs(d) * np.sqrt(cov[0, 0] / f**2 + cov[1, 1] / c**2 - 2 * cov[0, 1] / (f * c)) if c != 0 else np.nan
        print(f"  amp {a:.2f}: f = {f/1e3:.2f} +/- {np.sqrt(cov[0,0])/1e3:.2f} kHz, delta = {d*1e9:.0f} +/- "
              f"{ed*1e9:.0f} ns, chi2/dof {chi2:.2f}/{dof} ({int(m.sum())} configs)")
        per.append(dict(amp=float(a), f=float(f), f_err=float(np.sqrt(cov[0, 0])), delta=float(d), delta_err=float(ed)))
    # (b) global
    ii, jj = np.where(~flag & np.isfinite(phu))
    y = phu[ii, jj] / (2 * np.pi); s = eph[ii, jj] / (2 * np.pi)
    def model(X, *q):
        idx, t, k = X
        return np.asarray(q[:-1])[idx.astype(int)] * (t + k * q[-1])
    p0 = [max(r['f'], 1.) for r in per] + [0.]
    popt, pcov = curve_fit(model, (ii.astype(float), T[jj], Kc[jj]), y, p0=p0, sigma=s, absolute_sigma=True)
    chi2 = float(np.sum(((y - model((ii.astype(float), T[jj], Kc[jj]), *popt)) / s)**2)); dof = len(y) - len(popt)
    perr = np.sqrt(np.diag(pcov)); scale = np.sqrt(chi2 / dof) if dof > 0 and chi2 > dof else 1.
    print(f"\n  (b) global: delta = {popt[-1]*1e9:.0f} +/- {perr[-1]*1e9:.0f} ns, chi2/dof {chi2:.2f}/{dof}"
          + (f" (errors x{scale:.2f} if scaled: +/- {perr[-1]*scale*1e9:.0f} ns)" if scale > 1 else ""))
    for i, a in enumerate(amps):
        print(f"      amp {a:.2f}: f = {popt[i]/1e3:.2f} +/- {perr[i]/1e3:.2f} kHz"
              + (f" (scaled +/- {perr[i]*scale/1e3:.2f})" if scale > 1 else ""))
    return per, dict(f=popt[:-1], f_err=perr[:-1], delta=float(popt[-1]), delta_err=float(perr[-1]),
                     chi2=chi2, dof=dof, scale=float(scale))


def apd_edge(apd):
    print(f"\n  APD edge, run {apd['rid']}: v = r (t + delta_APD) per amp")
    out = []
    for i, a in enumerate(apd['amps']):
        t = np.asarray(apd['t'], float)
        v, sv = apd['mean'][i] * t, apd['sem'][i] * t
        p, cov, chi2, dof, _ = ac.wlinfit(t, v, sv)
        d = p[1] / p[0]; ed = abs(d) * np.sqrt(cov[1, 1] / p[1]**2 + cov[0, 0] / p[0]**2 - 2 * cov[0, 1] / (p[0] * p[1]))
        print(f"    amp {a:.2f}: r = {p[0]:.1f} V/s, delta_APD = {d*1e9:.0f} +/- {ed*1e9:.0f} ns, chi2/dof {chi2:.2f}/{dof}")
        out.append(dict(amp=float(a), delta=float(d), delta_err=float(ed)))
    return out


def main(rb, rl, ra):
    ls = ls_scan(rl)   # first, so the pi time / resonance check is at the top of the output
    before, after = ac.apd_run(rb), ac.apd_run(ra)
    phu, flag = unwrap(ls)
    contrast(ls)
    per, glob = edge_fits(ls, phu, flag)
    eb, ea = apd_edge(before), apd_edge(after)
    x, sx = [], []
    print(f"\n=== v/t at the light-shift amps ({ac.T_PRIMARY*1e6:.0f} us fits, bracket mean + drift term)")
    for a in ls['amps']:
        vb, e_b = ac.vpt_at(before, a); va, e_a = ac.vpt_at(after, a)
        drift = 0.5 * (va - vb)
        xm = 0.5 * (vb + va); sm = np.sqrt(0.25 * (e_b**2 + e_a**2) + drift**2)
        print(f"  amp {a:.2f}: before {vb:.1f}, after {va:.1f} V/s ({100*(va-vb)/vb:+.2f} %) -> {xm:.1f} +/- {sm:.1f}")
        x.append(xm); sx.append(sm)
    x, sx = np.array(x), np.array(sx)
    S, _, cov, chi2, dof = ac.slope_fit(x, sx, glob['f'], glob['f_err'])
    j1 = ls['cfgs'].index(1)
    f1 = ls['ph'][:, j1] / (2 * np.pi * T_ON[1]); e1 = ls['eph'][:, j1] / (2 * np.pi * T_ON[1])
    S1, _, cov1, chi21, dof1 = ac.slope_fit(x, sx, f1, e1)
    print(f"\n=== slope, edge-corrected f (global fit): S = {S:.4f} +/- {np.sqrt(cov[0,0]):.4f} Hz/(V/s), "
          f"chi2/dof {chi2:.2f}/{dof}")
    print(f"    cross-check, config-1 naive f (96789 method): S = {S1:.4f} +/- {np.sqrt(cov1[0,0]):.4f}, "
          f"chi2/dof {chi21:.2f}/{dof1}")
    print(f"    in params now {S_9678} (96789); before that {ac.S_OLD:.3f}")
    res = dict(runs=dict(apd_before=rb, ls=rl, apd_after=ra), amps=ls['amps'].tolist(), vpt=x.tolist(),
               vpt_err=sx.tolist(), per_amp=per, global_fit=dict(f=glob['f'].tolist(), f_err=glob['f_err'].tolist(),
               delta=glob['delta'], delta_err=glob['delta_err'], chi2=glob['chi2'], dof=glob['dof']),
               apd_edge_before=eb, apd_edge_after=ea, S=S, S_err=float(np.sqrt(cov[0, 0])), S_cfg1=S1,
               S_cfg1_err=float(np.sqrt(cov1[0, 0])), n_ambiguous=int(flag.sum()))
    with open(os.path.join(OUT, "multipulse_result.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    print(f"\nwritten {os.path.join(OUT, 'multipulse_result.json')}")


if __name__ == "__main__":
    _p = argparse.ArgumentParser(description="multi-pulse light shift + APD bracket")
    _p.add_argument("runs", type=int, nargs=3, metavar=("APD_BEFORE", "LS", "APD_AFTER"))
    _p.add_argument("--out", default=os.getcwd(), help="folder for multipulse_result.json (default: here)")
    _a = _p.parse_args()
    OUT = _a.out
    main(*_a.runs)
