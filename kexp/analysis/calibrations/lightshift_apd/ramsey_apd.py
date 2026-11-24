"""Light shift at the atoms from a Ramsey run read out on the APD (experiment lightshift_ramsey_apd_servo.py).

Usage:  python -m kexp.analysis.calibrations.lightshift_apd.ramsey_apd RUN [--ref-run REF] [--out DIR]

Per APD read and per arm, the raw APD voltage vs the second pi/2's phase is fit with a cosine
(waxa ramsey_light_shift: free offset, amplitude, phase; unweighted on the per-phase means, covariance
scaled by the residuals). The APD levels are not calibrated: the fit gives each fringe's high and low
voltage (offset +/- amplitude). Light shift = phase shift / (2 pi t_ramsey), lab sign convention.
Read 1 is the primary number; reads 2-5 are printed beside it, never pooled.

Reference (no-light) phase:
- the run has a with_imaging 0/1 xvar: measured in the run itself;
- otherwise --ref-run REF: the no-light fringe phase of each read in run REF, its error added in
  quadrature. This assumes the Raman resonance and pulse settings have not changed between the runs
  (the settings that set the no-light phase are compared and printed; DIFFERENT is a warning, not
  a refusal). A resonance shift of 1 kHz moves the no-light phase by about 2 pi * 1 kHz * 15 us,
  i.e. ~3 kHz of apparent light shift with a 5 us pulse.

Also printed: the servo record (target, factor applied, set point, convergence, its own read-back),
the no-atom and dark levels, and the Raman lock. Writes ramsey_apd_<RUN>.json and two PNGs under --out.
Only reads data.
"""
import os
import json
import argparse
import numpy as np
from waxa import atomdata
from waxa.analysis.lightshift.ramsey_phase import ramsey_light_shift
from waxa.analysis.ramsey.phase_scan import wrap_phase_shift, DEFAULT_SIGN, DEFAULT_WINDOW_MIN

C_REF, C_LIT = "#2a78d6", "#eb6834"
REF_KEYS = (("t_ramsey", 1e6, "us"), ("t_raman_pulse", 1e6, "us"), ("frequency_raman_transition", 1.0, "Hz"),
            ("frequency_detuned_hf_midpoint", 1e-6, "MHz"), ("phase_slm_mask", 1 / np.pi, "pi"),
            ("t_hold_post_evap", 1e3, "ms"))


def _p(ad, key):
    try:
        return float(np.ravel(getattr(ad.p, key))[0])
    except Exception:
        return np.nan


def _flat(x):
    return np.asarray(x, float).reshape(-1)


def _levels(fit):
    a, o, c = fit.amplitude, fit.offset, fit.cov
    return (o + a, float(np.sqrt(c[2, 2] + c[0, 0] + 2 * c[0, 2])),
            o - a, float(np.sqrt(c[2, 2] + c[0, 0] - 2 * c[0, 2])))


def _has_onoff(ad):
    return 'with_imaging' in list(ad.xvarnames)


def reference_phases(ref_rid):
    """No-light fringe phase (rad) and error per read, from a run with a with_imaging 0/1 xvar."""
    ad = atomdata(ref_rid, roi_id='auto', lite=False)
    if not _has_onoff(ad):
        raise ValueError(f"reference run {ref_rid} has no with_imaging xvar")
    apd = np.asarray(ad.data.apd, float)
    out = []
    for k in range(apd.shape[-1]):
        ls = ramsey_light_shift(ad, signal=apd[..., k])
        ref = np.ravel(ls.reference_fits)[0]
        out.append((float(ref.phase), float(ref.phase_err), bool(ref.ok)))
    return ad, out


def lock_line(ad):
    try:
        f = _flat(ad.data.frequency_detuned_raman)
        ok = f != 0
        fr = f[ok] / 1e9
        return f"Raman lock: read {ok.mean()*100:.0f} %, mean {fr.mean():.4f} GHz, SD {fr.std()*1e3:.1f} MHz"
    except Exception as e:  # report, never hide
        return f"Raman lock: could not read ({e!r})"


def main(rid, ref_rid=None, out=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = out or os.getcwd()
    os.makedirs(out, exist_ok=True)
    ad = atomdata(rid, roi_id='auto', lite=False)
    ri = ad.run_info
    t_pulse = _p(ad, 't_ramsey')
    f_target = _p(ad, 'frequency_lightshift_target')
    k_applied = _p(ad, 'lightshift_slope_factor_applied')
    print(f"=== run {rid}: data_complete {getattr(ri, 'data_complete', '?')}; xvars {list(ad.xvarnames)}")
    print(f"  servo target {f_target/1e3:.2f} kHz, slope {_p(ad, 'slope_imaging_lightshift_per_v_per_t'):.3f} Hz/(V/s), "
          f"spot factor in params {_p(ad, 'factor_imaging_lightshift_dispersive_spot'):.3f}, applied "
          f"{k_applied:.3f}" + ("" if np.isfinite(k_applied) else " (not recorded: run before the factor existed)"))
    print(f"  t_ramsey {t_pulse*1e6:.2f} us, hold {_p(ad, 't_hold_post_evap')*1e3:.0f} ms; " + lock_line(ad))

    apd = np.asarray(ad.data.apd, float)
    n_reads = apd.shape[-1]
    print(f"  data.apd shape {apd.shape}, NaN {int(np.sum(~np.isfinite(apd)))} of {apd.size}")

    # servo record
    sv = {}
    for key in ("imaging_servo_setpoint", "servo_n_iter", "servo_frac_err", "servo_t_integration", "servo_f_readback"):
        try:
            sv[key] = _flat(getattr(ad.data, key))
        except Exception:
            pass
    thr = _p(ad, 'frac_err_threshold_imaging_pid')
    if "servo_frac_err" in sv:
        fe = sv["servo_frac_err"]
        print(f"\n=== servo: set point {np.nanmean(sv['imaging_servo_setpoint']):.4f} +/- "
              f"{np.nanstd(sv['imaging_servo_setpoint']):.4f} V (SD); n_iter mean {np.nanmean(sv['servo_n_iter']):.2f}; "
              f"frac_err > {thr:g}: {int(np.sum(fe > thr))} of {fe.size}; window {np.nanmean(sv['servo_t_integration'])*1e6:.1f} us; "
              f"own read-back {np.nanmean(sv['servo_f_readback'])/1e3:.2f} kHz (SD {np.nanstd(sv['servo_f_readback'])/1e3:.2f})")
    emp = np.asarray(ad.data.apd_empty, float).reshape(-1, n_reads)
    print(f"  no-atom level read 1 {np.nanmean(emp[:, 0])*1e3:.1f} mV (SD {np.nanstd(emp[:, 0])*1e3:.1f}); "
          f"dark {np.nanmean(_flat(ad.data.apd_dark))*1e3:.1f} mV")

    # reference
    ref = None
    if not _has_onoff(ad):
        if ref_rid is None:
            raise SystemExit("this run has no no-light arm: give --ref-run (a run of the same experiment with one)")
        ad_ref, ref = reference_phases(ref_rid)
        print(f"\n=== no-light phase from run {ref_rid} (assumes the Raman resonance has not moved)")
        for key, scale, unit in REF_KEYS:
            a, b = _p(ad, key), _p(ad_ref, key)
            same = np.isclose(a, b, rtol=0, atol=abs(b) * 1e-9 + 1e-15) or (np.isnan(a) and np.isnan(b))
            print(f"  {key}: run {a*scale:.10g} {unit}, ref {b*scale:.10g} {unit}{'' if same else '   <-- DIFFERENT'}")
        print("  ref " + lock_line(ad_ref))

    res = dict(run_id=rid, ref_run=ref_rid if ref is not None else rid, t_pulse=t_pulse, f_target=f_target,
               factor_applied=k_applied, reads=[])
    fig, axes = plt.subplots(2, 3, figsize=(14, 8))
    print("\n=== light shift per read (raw APD volts)")
    xx = np.linspace(0, 2.5 * np.pi, 300)
    for k in range(n_reads):
        if ref is None:
            ls = ramsey_light_shift(ad, signal=apd[..., k], t_pulse=t_pulse)
            lit = np.ravel(ls.fits)[0]
            rfit = np.ravel(ls.reference_fits)[0]
            dphi = float(np.ravel(ls.phase_shift)[0]); edphi = float(np.ravel(ls.phase_shift_err)[0])
            ref_phase, ref_err = rfit.phase, rfit.phase_err
        else:
            ref_phase, ref_err, _ok = ref[k]
            ls = ramsey_light_shift(ad, signal=apd[..., k], t_pulse=t_pulse, reference_phase=ref_phase)
            lit = np.ravel(ls.fits)[0]
            rfit = None
            dphi = float(wrap_phase_shift(DEFAULT_SIGN * (lit.phase - ref_phase), DEFAULT_WINDOW_MIN))
            edphi = float(np.hypot(lit.phase_err, ref_err))
        f = dphi / (2 * np.pi * t_pulse); ef = edphi / (2 * np.pi * t_pulse)
        hi, ehi, lo, elo = _levels(lit)
        tag = " (primary)" if k == 0 else ""
        print(f"  read {k+1}{tag:10s}: {f/1e3:6.2f} +/- {ef/1e3:.2f} kHz  (dphi {dphi:+.3f} +/- {edphi:.3f} rad; "
              f"lit fringe high {hi*1e3:.1f} +/- {ehi*1e3:.1f}, low {lo*1e3:.1f} +/- {elo*1e3:.1f} mV; fit ok {lit.ok})"
              + (f"  measured/target {f/f_target:.3f} +/- {ef/f_target:.3f}" if np.isfinite(f_target) else ""))
        res["reads"].append(dict(read=k + 1, f_Hz=f, f_err_Hz=ef, dphi=dphi, dphi_err=edphi, ref_phase=ref_phase,
                                 ref_phase_err=ref_err, V_high=hi, V_high_err=ehi, V_low=lo, V_low_err=elo,
                                 ok=bool(lit.ok)))
        ax = axes.flat[k]
        fits = [(lit, C_LIT, "imaging pulse on")] + ([(rfit, C_REF, "no light")] if rfit is not None else [])
        for fit, col, lab in fits:
            ax.errorbar(fit.phase_values / np.pi, fit.mean * 1e3, yerr=fit.sem * 1e3, fmt="o", ms=5, color=col,
                        capsize=2, lw=1, label=lab)
            if fit.ok:
                ax.plot(xx / np.pi, fit.model(xx) * 1e3, color=col, lw=2)
        if rfit is None:
            ax.axvline((ref_phase % (2 * np.pi)) / np.pi, color=C_REF, ls="--", lw=1, label=f"no-light peak (run {ref_rid})")
        ax.set_xlabel("second pi/2 phase (pi rad)"); ax.set_ylabel("APD integrated voltage (mV)")
        ax.set_title(f"Run {rid}: read {k+1}, APD voltage vs Ramsey phase"); ax.grid(alpha=0.25)
        if k == 0:
            ax.legend(fontsize=8)
    ax = axes.flat[5]
    r = np.arange(1, n_reads + 1)
    fl = np.array([d["f_Hz"] for d in res["reads"]]); efl = np.array([d["f_err_Hz"] for d in res["reads"]])
    ax.errorbar(r, fl / 1e3, yerr=efl / 1e3, fmt="o", ms=7, color=C_LIT, capsize=3)
    if np.isfinite(f_target):
        ax.axhline(f_target / 1e3, color="0.5", ls="--", lw=1)
        ax.text(n_reads + 0.1, f_target / 1e3, "servo target", va="bottom", ha="right", fontsize=8, color="0.3")
    ax.set_xticks(r); ax.set_xlabel("APD read"); ax.set_ylabel("light shift (kHz)")
    ax.set_title(f"Run {rid}: light shift from each read"); ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(os.path.join(out, f"ramsey_apd_{rid}.png"), dpi=130)

    with open(os.path.join(out, f"ramsey_apd_{rid}.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    print(f"\nwritten {out}\\ramsey_apd_{rid}.png, ramsey_apd_{rid}.json")
    return res


if __name__ == "__main__":
    _a = argparse.ArgumentParser(description="Ramsey light shift on the APD")
    _a.add_argument("run", type=int)
    _a.add_argument("--ref-run", type=int, default=None, help="run with a no-light arm, for runs without one")
    _a.add_argument("--out", default=os.getcwd())
    a = _a.parse_args()
    main(a.run, a.ref_run, a.out)
