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

The fits are in waxa.analysis.lightshift (apd_slope, apd_fringes; moved 2026-12-01). What stays here
is what is specific to this machine: loading the runs, the comparison with ExptParams, the pulse
settings of the experiments, the printed report and the JSON files.
"""
