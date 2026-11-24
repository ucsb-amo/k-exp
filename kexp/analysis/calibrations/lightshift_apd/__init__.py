"""Light shift <-> integrated APD voltage calibration (slope_imaging_lightshift_per_v_per_t).

Command-line analyses for the procedure on the wiki page "Calibrations":

    python -m kexp.analysis.calibrations.lightshift_apd.cal        APD_BEFORE LS APD_AFTER [--out DIR]
    python -m kexp.analysis.calibrations.lightshift_apd.multipulse APD_BEFORE LS APD_AFTER [--out DIR]
    python -m kexp.analysis.calibrations.lightshift_apd.read_apd   APD_RUN [--out DIR]
    python -m kexp.analysis.calibrations.lightshift_apd.ramsey_apd RUN [--ref-run REF] [--out DIR]
        (light shift at the atoms read on the APD, experiment lightshift_ramsey_apd_servo.py)

Each prints its result and writes one JSON file under --out (default: the current folder). The data
are only read. Nothing is written back to the params; the user edits expt_params.py by hand.

These are NOT registry analyses: there is no calibrate(ad, key) here, so `self.calibrates(...)` and
`kcal analyses` do not see this subpackage.

NOTE (user, 2026-11-23): these do not really belong in kexp at all. They were moved here from a
session output folder so the wiki procedure points at code in the repo. A clean-up of kexp.analysis
is planned (what stays in kexp, what moves to waxa or to the analysis/ repo); treat this location as
temporary.
"""
