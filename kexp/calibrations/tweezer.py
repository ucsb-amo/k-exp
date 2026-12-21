import numpy as np
from artiq.experiment import TFloat, TArray, portable, rpc

#Calibration coefficients are from
#k-jam\analysis\measurements\PID1_vs_PID2.ipynb
#
#To recalibrate (PID2 photodiode vs PID1 setpoint, Sampler ch0/ch1):
#run kexp/experiments/calibration/tweezer_pid2_vs_pid1.py. Its analyze()
#fits the sweep (kexp.analysis.tweezer_pid_calibration) and, when nothing is
#flagged, writes vpd2_per_vpd1_slope and v_pd2_y_intercept below (old line
#commented out, new one tagged #run_id, date). The _squeezer pair is separate
#and not touched by it.

# PID1 setpoint -> PID2 SETPOINT (not the Sampler PD2 reading): 87438 PD2 = 21.361(7) s1 - 0.6212(16) V (paint on,
# settled + tracking shots) divided through by 87439's PD2 = 0.99037(102) s2 - 4.1(14) mV while PID2 holds.
# vpd2_per_vpd1_slope = 21.5684 # +/- 0.023 V/V #87438+87439, 2026-10-20
# v_pd2_y_intercept = -0.623155 # +/- 0.0025 V #87438+87439, 2026-10-20
# 2026-10-22: PID2 photodiode adjusted by the user (gain x3.2, PD2 saturates at PID1 ~0.163 V). 87842 PD2 =
# 68.75(6) s1 - 2.029(5) V (paint on) divided through by 87843's PD2 = 0.99815(14) s2 - 8.08(24) mV while PID2 holds.
# vpd2_per_vpd1_slope = 68.882 # +/- 0.063 V/V #87842+87843, 2026-10-22
# vpd2_per_vpd1_slope = 71.794 # +/- 0.066 V/V #96059+87843, 2026-11-20
vpd2_per_vpd1_slope = 69.619 # +/- 0.061 V/V #104755+87843, 2026-12-19
# v_pd2_y_intercept = -2.0245 # +/- 0.0054 V #87842+87843, 2026-10-22
# v_pd2_y_intercept = -2.1187 # +/- 0.0083 V #96059+87843, 2026-11-20
v_pd2_y_intercept = -2.1455 # +/- 0.0078 V #104755+87843, 2026-12-19

# needs recalibration
# vpd2_per_vpd1_slope_squeezer =  70.20864948083167
# v_pd2_y_intercept_squeezer =  -.9167412763522654
# 2026-10-23: squeeze hand-back (PID2 -> PID1) measured on the new PD2, no atoms (S1 #88152): the hand-back PID1 setpoint
# from the measured PD2 and from the main map agree, so the squeezer pair = the main map. Bumpless only when the
# hand-back setpoint ~ PID1's upstream level (H ~3.3 V at evap-1 end 0.08 V: +3.5 % at 0-2 ms, +0.4 % at 10-15 ms).
vpd2_per_vpd1_slope_squeezer = 68.882 # +/- 0.063 V/V, = main map #88152 (#87842+87843), 2026-10-23
v_pd2_y_intercept_squeezer = -2.0245 # +/- 0.0054 V, = main map #88152 (#87842+87843), 2026-10-23

@portable(flags={"fast-math"})
def tweezer_vpd1_to_vpd2(vpd_pid1) -> TFloat:
    return vpd_pid1 * vpd2_per_vpd1_slope + v_pd2_y_intercept

@portable(flags={"fast-math"})
def tweezer_vpd2_to_vpd1(vpd_pid2) -> TFloat:
    return (vpd_pid2 - v_pd2_y_intercept) / vpd2_per_vpd1_slope

@portable(flags={"fast-math"})
def tweezer_vpd2_to_vpd1_squeezer(vpd_pid2) -> TFloat:
    return (vpd_pid2 - v_pd2_y_intercept_squeezer) / vpd2_per_vpd1_slope_squeezer

"""
To recalibrate:
1. Run tweezer_xpf_calibration.py, making sure that frequency, amplitude
lists produce a pair of trapped tweezers for both cateye (ce) and
non-cateye (nce).
2. Run analysis file:
k-jam/analysis/measurements/tweezer_xgrid_calibration.ipynb
3. Replace x_per_f_ce, x_per_f_nce, x_to_f_offset_ce, and
x_to_f_offset_nce (output of last cell).
"""

F_CE_MAX = 74.5e6
F_CE_MIN = 70.e6
F_NCE_MAX = 82.e6
F_NCE_MIN = 76.e6

# X_TO_F_OFFSET_CE = 0.0013388522 #87558-87562, 2026-10-21
# X_TO_F_OFFSET_NCE = -0.0014003160 #87558-87562, 2026-10-21
# X_PER_F_CE = -1.8347e-11 # +/- 0.097e-11 m/Hz #87558-87562, 2026-10-21
# X_PER_F_NCE = 1.8347e-11 # +/- 0.097e-11 m/Hz #87558-87562, 2026-10-21
# Slope measured at 75.0-75.8 MHz, between the two branches, on the Andor at 0.976 um/px. Offsets scaled with the slope,
# so every x = 0 frequency and every commanded tone is unchanged; only the um scale moves.
# X_TO_F_OFFSET_CE = 0.0013388522 * (1.620 / 1.8347) #90586-90589, 2026-10-31
# X_TO_F_OFFSET_NCE = -0.0014003160 * (1.620 / 1.8347) #90586-90589, 2026-10-31
# X_PER_F_CE = -1.620e-11 # +/- 0.034e-11 m/Hz #90586-90589, 2026-10-31
# X_PER_F_NCE = 1.620e-11 # +/- 0.034e-11 m/Hz #90586-90589, 2026-10-31
# 2026-12-01: tones 74.2-75.8 MHz (no cloud seen at 75.8 MHz, slope the same without it), 2 ms TOF, on the Andor at magnification
# 20.02 (0.799 um/px, #101314): 17.26 +/- 0.27 px/MHz. Error = fit 0.022e-11 and magnification 0.034e-11 in quadrature.
# Offsets scaled with the slope as before, so every x = 0 frequency is unchanged; a move given in um now takes 1.174x the tone step.
# X_TO_F_OFFSET_CE = 0.0013388522 * (1.380 / 1.8347) #101333-101338, 2026-12-01
# X_TO_F_OFFSET_NCE = -0.0014003160 * (1.380 / 1.8347) #101333-101338, 2026-12-01
# X_PER_F_CE = -1.380e-11 # +/- 0.040e-11 m/Hz #101333-101338, 2026-12-01
# X_PER_F_NCE = 1.380e-11 # +/- 0.040e-11 m/Hz #101333-101338, 2026-12-01
# 2026-12-20 (user OK): tones 74.2-75.4 MHz, 10 shots each, 17.25 +/- 0.27 px/MHz (same pixel slope as 12-01) at magnification 18.61
# (#104814+104815, zero-field fall): 14.84 +/- 0.29 um/MHz. Offsets scaled as before (x = 0 frequencies unchanged); a move given in um
# now takes 0.930x the tone step it took with 1.380e-11.
X_TO_F_OFFSET_CE = 0.0013388522 * (1.484 / 1.8347) #104816-104822, 2026-12-20
X_TO_F_OFFSET_NCE = -0.0014003160 * (1.484 / 1.8347) #104816-104822, 2026-12-20
X_PER_F_CE = -1.484e-11 # +/- 0.029e-11 m/Hz #104816-104822, 2026-12-20
X_PER_F_NCE = 1.484e-11 # +/- 0.029e-11 m/Hz #104816-104822, 2026-12-20

from waxx.control.tweezer.tweezer_xmesh import tweezer_xmesh as mesh
tweezer_xmesh = mesh(F_CE_MAX,F_CE_MIN,F_NCE_MAX,F_NCE_MIN,X_TO_F_OFFSET_CE,X_TO_F_OFFSET_NCE,X_PER_F_CE,X_PER_F_NCE)