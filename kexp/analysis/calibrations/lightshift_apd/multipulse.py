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
from waxa import atomdata
from waxa.analysis.lightshift import apd_slope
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
    phu, flag, mismatches = apd_slope.unwrap_by_on_time(ph, eph, cfgs, t_on=T_ON, base=1, check=(2, 3))
    for i, c in mismatches:
        print(f"  !! amp {amps[i]:.2f} cfg {c}: branch from cfg 2 differs from the one from cfg 1 -> AMBIGUOUS")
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
    fits, g = apd_slope.edge_fits(amps, cfgs, phu, eph, flag, t_on=T_ON, n_pulses=K)
    print("\n  (a) per amp: phi/2pi = f T_on + (f delta) K")
    for r in fits:
        print(f"  amp {r['amp']:.2f}: f = {r['f']/1e3:.2f} +/- {r['f_err']/1e3:.2f} kHz, delta = {r['delta']*1e9:.0f} +/- "
              f"{r['delta_err']*1e9:.0f} ns, chi2/dof {r['chi2']:.2f}/{r['dof']} ({r['n']} configs)")
    per = [{k: r[k] for k in ('amp', 'f', 'f_err', 'delta', 'delta_err')} for r in fits]
    popt, perr = np.append(g['f'], g['delta']), np.append(g['f_err'], g['delta_err'])
    chi2, dof, scale = g['chi2'], g['dof'], g['scale']
    print(f"\n  (b) global: delta = {popt[-1]*1e9:.0f} +/- {perr[-1]*1e9:.0f} ns, chi2/dof {chi2:.2f}/{dof}"
          + (f" (errors x{scale:.2f} if scaled: +/- {perr[-1]*scale*1e9:.0f} ns)" if scale > 1 else ""))
    for i, a in enumerate(amps):
        print(f"      amp {a:.2f}: f = {popt[i]/1e3:.2f} +/- {perr[i]/1e3:.2f} kHz"
              + (f" (scaled +/- {perr[i]*scale/1e3:.2f})" if scale > 1 else ""))
    return per, g


def apd_edge(apd):
    print(f"\n  APD edge, run {apd['rid']}: v = r (t + delta_APD) per amp")
    out = []
    for r in apd_slope.apd_edge_fits(apd):
        print(f"    amp {r['amp']:.2f}: r = {r['rate']:.1f} V/s, delta_APD = {r['delta']*1e9:.0f} +/- "
              f"{r['delta_err']*1e9:.0f} ns, chi2/dof {r['chi2']:.2f}/{r['dof']}")
        out.append({k: r[k] for k in ('amp', 'delta', 'delta_err')})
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
    for b in apd_slope.bracket_rates(before, after, ls['amps'], ac.T_PRIMARY):
        vb, va, xm, sm = (b[k] for k in ('before', 'after', 'mean', 'err'))
        print(f"  amp {b['amp']:.2f}: before {vb:.1f}, after {va:.1f} V/s ({100*(va-vb)/vb:+.2f} %) -> {xm:.1f} +/- {sm:.1f}")
        x.append(xm); sx.append(sm)
    x, sx = np.array(x), np.array(sx)
    S, _, cov, chi2, dof = apd_slope.slope_fit(x, sx, glob['f'], glob['f_err'])
    j1 = ls['cfgs'].index(1)
    f1 = ls['ph'][:, j1] / (2 * np.pi * T_ON[1]); e1 = ls['eph'][:, j1] / (2 * np.pi * T_ON[1])
    S1, _, cov1, chi21, dof1 = apd_slope.slope_fit(x, sx, f1, e1)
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
