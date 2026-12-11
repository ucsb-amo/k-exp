from kexp.config import ExptParams as expt_params_kexp
import numpy as np
from numpy import int64

class ExptParams(expt_params_kexp):
    def __init__(self):
        super().__init__()

        # run 76036
        # self.frequency_detuned_hf_f1m1 = -574.51e6
        # self.frequency_detuned_hf_f10 = -465.38e6
        # self.frequency_detuned_hf_midpoint = -519.94e6

        self.update_raman_frequency_bool = 0
        self.include_photon_noise = 1

        # self.feedback_grid_size = 21
        # self.feedback_grid_size = 11 # user, 2026-10-28
        self.feedback_grid_size = 21 # user, 2026-10-30: as the FB/NA files (fbna_FB_c7s0.py)
        self.N_pulses = 17
        self.N_repeats = 5

        ### hypothesis grid (kexp.base.feedback, 'hypothesis grid')
        # full width in Hz; initial drive - resonance as a fraction of the largest allowed offset
        # (-1..1, > 0 = drive above resonance); grid shift in grid steps (-1/2..1/2, > 0 = grid up).
        # feedback_guess_span_Omega and feedback_initial_offset_Omega are derived; setting them is refused.
        self.feedback_grid_convention = 2
        # self.frequency_feedback_grid_full_span = 12.75e3 # 0.1 Omega at t_pi 3.9229 us (#89418): the old 0.05 Omega half-width
        # self.frequency_feedback_grid_full_span = 12.e3 # user, 2026-10-28 (with feedback_grid_size 11: step 1.2 kHz)
        self.frequency_feedback_grid_full_span = 8844.4 # user, 2026-10-30: as the FB/NA files (step 442.2 Hz)
        self.feedback_fractional_initial_offset = 0.0
        self.feedback_grid_shift = 0.0
        # 1: a tie for the posterior maximum gives the mean of the tied points, which may be
        # off grid (user, 2026-10-30; Feedback.map_frequency). 0, or no key: the first maximum
        self.feedback_map_tie_mean = 1
        # convention 1 only: 1 = centred on the exact offset, 0 = on round(offset)
        self.feedback_grid_center_exact_offset = 0.
        # self.feedback_guess_span_Omega = 0.1 / 2 # convention 1: grid HALF-width in Omega

        # Threshold for adaptive remesh: if posterior std < threshold * Omega,
        # halve the grid span and re-centre on omega_raman.  0.0 = disabled.
        self.feedback_remesh_threshold_Omega = 0.0
        self.remesh_interpolate_posterior = 0
        self.remesh_interpolate_states = 0
        self.remesh_expand_clipped_grid_to_requested_size = 1
        self.remesh_scale_factor = 0.5
        self.remesh_threshold_scale_factor = 0.5
        self.remesh_after_n_good_shots = 1
        self.remesh_reset_counter_threshold_fraction = 1.5
        self.n_initial_shots_before_remesh = 2

        self.t_raman_pulse = self.t_raman_pi_pulse / 2
        # AOM/switch turn-on latency: programmed pulse minus coherent rotation time
        self.t_raman_pulse_offset = 127.e-9
        self.t_raman_pulse_ideal = self.t_raman_pulse - self.t_raman_pulse_offset

        # self.frequency_lightshift = 4.794e+04  # Hz, +/- 1.3e+03 Hz, imaging amp 0.4, t_pulse 5 us #96084
        # self.frequency_lightshift = 2.370e+04  # Hz, +/- 1.4e+03 Hz (stat), imaging amp 0.2, t_pulse 5 us #96090, 2026-11-21
        # self.frequency_lightshift = 2.177e+04  # Hz, +/- 2.2e+03 Hz (lab-fit SE), imaging amp 0.2, t_pulse 5 us #96380, 2026-11-21: MEASURED no-light reference in the same run, with the adopted ramp; pulse areas from t_pi 9.947 us (#96378)
        self.frequency_lightshift = 2.814e+04  # Hz, +/- 2.07e+03 Hz, #96811, 2026-11-23: imaging power from the servo at imaging_lightshift_servo_hz = 30 kHz with the dispersive-spot factor 1.324; t_pulse 5 us, 300 ms hold, APD midpoint read 1 (reads 2-5: 25.8-28.6 kHz). No-light phase BORROWED from #96802 (same pins); the Raman lock moved 66 MHz between the runs (pre-registered limit 10 MHz): written on the user's word (lightshift_apd.ramsey_apd)
        # #96090: pi/2 from pin 9.683 us (adopted t_pi 9.600); f_rabi pin sensitivity 3-7 kHz per 1 %; 11 % below #95967 (26.67 kHz, amp 0.2), unexplained
        self.frequency_lightshift_1m1_2m2 = 2.735e+04  # Hz, +/- 2.60e+03 Hz, #97932, 2026-11-26: |1,-1>-|2,-2> pair (f2m2 feedback track, step B2; NOTHING READS THIS KEY yet). Servo label imaging_lightshift_servo_hz = 29 kHz (L*, chosen for the |1,0> chain's 28.14 kHz from the B2 fit), light rate R* 10.93 kV/s, set point V* 0.1943 V median, v_target 1 V, t_int 91.3 us; imaging detuning -644.6 MHz (d* = M0, B1 #97918 inconclusive); MEASURED no-light reference in the same run; t_pulse 5 us, 300 ms hold, APD read 1; sign as measured (+). Organizer-2 write-back (measured + trusted rule)

        # calibration run 89425 (S_z endpoints from 'fit', deg-2 S_z response fit)
        self.t_img_pulse = 5e-06  # s
        # self.amp_imaging = 0.4
        self.amp_imaging = 0.2  # user 2026-11-21: "use 0.2"; paired with frequency_lightshift #96090
        # imaging intensity servo (user 2026-11-23): per shot, FeedbackExpt runs self.imaging.stabilize_lightshift(this)
        # instead of set_power(amp_imaging). A SERVO SETPOINT that fixes the intensity against drift, NOT a light shift:
        # the light shift is measured in calibration (frequency_lightshift above). 0 = off (set_power(amp_imaging)).
        self.imaging_lightshift_servo_hz = 30.e3
        self.frac_err_threshold_imaging_pid = 0.02  # servo tolerance (code-99: 0.005 is below the APD noise, 96793)
        # APD readout calibration, runs 89442 (sigma_z), python -m kexp.analysis.apd_state_mapping
        # (retry of the suspicious 89440: agrees within 0.6 / 1.8 mV, contrast +6 %)
        # APD readout calibration, run 89746 (sigma_z 7 pt, t_pi #89744), python -m kexp.analysis.apd_state_mapping --degree 1
        # (curvature resolved in 89746: deg-2 midpoint 0.691 +/- 0.055, 3.5 sigma; degree 1 kept per the standing procedure)
        # self.v_apd_all_up = -0.12456
        # self.v_apd_all_up = -0.12918 #89442, 2026-10-29  # S_z=+1 of the degree-1 single-shot fit, +/- 0.0013 V
        # self.v_apd_all_up = -0.13232 #89746, 2026-10-29  # S_z=+1 of the degree-1 single-shot fit, +/- 0.0013 V
        # self.v_apd_all_up = -0.13814 #89937, 2026-10-29  # S_z=+1 of the degree-1 single-shot fit, +/- 0.0017 V; retry 89938 -0.13693 agrees
        # self.v_apd_all_up = -0.13801 #89960, 2026-10-29  # periodic recal 3-pt, +/- 0.0014 V; retry 89962 -0.13895 agrees
        # self.v_apd_all_up = -0.13616 #90019, 2026-10-30  # refit-block recal 3-pt, +/- 0.0020 V; retry 90020 -0.13648 agrees
        # self.v_apd_all_up = -0.1409 #90202, 2026-10-30  # S_z=+1 of the degree-1 single-shot fit, +/- 0.0021 V
        # self.v_apd_all_up = -0.14588 #92603, 2026-11-05  # S_z=+1 of the degree-2 single-shot fit, reads 3-5, +/- 0.0014 V; contrast 14.2 +/- 1.9 mV (read 1 alone 24.7 +/- 3.3)
        # APD readout calibration #96098, 2026-11-21 (python -m kexp.analysis.apd_state_mapping 96098 --sz-source params --degree 2 --pulses 3 4 5):
        # FIRST-READS map (reads 3-5 primary; read 1 alone: C 55.2 mV, midpoint 0.65 +/- 0.05), 66.7 us read spacing, 45 ms painting
        # ramp-off before the reads (user 11-21), phase_slm_mask 0.37 pi, amp 0.2, settle 2 us, no Raman between reads: NOT a train map
        # (90552). Residual SD by S_z bin 5.7-10.2 mV (largest near S_z 0, 8 shots). Pre-registered fold rule: REMOVED on read 1 and reads 3-5.
        # self.v_apd_all_up = -0.13868 #96098, 2026-11-21  # S_z=+1 of the degree-2 single-shot fit, reads 3-5, +/- 0.0013 V; contrast 51.3 +/- 1.6 mV
        self.v_apd_all_up = -0.13976 #96298, 2026-11-21  # 4th periodic 3-pt recal, reads 3-5, +/- 0.0015 V; -1.1 mV vs #96098 (rule base), -5.0 mV vs #96235; contrast 45.6 +/- 2.1 mV (-11 % vs #96098: contrast falling, flagged)
        # self.v_apd_all_up = -0.13477 #96235, 2026-11-21  # 3rd periodic 3-pt recal, reads 3-5, +/- 0.0017 V; +0.6 mV vs #96173; contrast 52.1 +/- 2.3 mV
        # self.v_apd_all_up = -0.13538 #96173, 2026-11-21  # 2nd periodic 3-pt recal, reads 3-5, +/- 0.0017 V; +0.3 mV vs #96130; contrast 51.8 +/- 2.4 mV
        # self.v_apd_all_up = -0.13569 #96130, 2026-11-21  # periodic 3-pt recal (t_pi x 0, .5, 1; 10 reps), reads 3-5, +/- 0.0018 V; +3.0 mV vs #96098 (within the 5 mV rule); contrast 53.8 +/- 2.6 mV
        # self.v_apd_all_down = -0.16908
        # self.v_apd_all_down = -0.16948 #89442, 2026-10-29  # S_z=-1 of the degree-1 single-shot fit, +/- 0.0013 V
        # self.v_apd_all_down = -0.16677 #89746, 2026-10-29  # S_z=-1 of the degree-1 single-shot fit, +/- 0.0014 V
        # self.v_apd_all_down = -0.16945 #89937, 2026-10-29  # S_z=-1 of the degree-1 single-shot fit, +/- 0.0018 V; retry 89938 -0.16817 agrees
        # self.v_apd_all_down = -0.16109 #89960, 2026-10-29  # periodic recal 3-pt, +/- 0.0015 V; retry 89962 -0.16114 agrees (contrast 31.3 -> 23.1 mV)
        # self.v_apd_all_down = -0.17389 #90019, 2026-10-30  # refit-block recal 3-pt, +/- 0.0021 V; retry 90020 -0.17579 agrees (contrast 23.1 -> 37.7 mV)
        # self.v_apd_all_down = -0.17856 #90202, 2026-10-30  # S_z=-1 of the degree-1 single-shot fit, +/- 0.0022 V
        # self.v_apd_all_down = -0.16012 #92603, 2026-11-05  # S_z=-1 of the degree-2 single-shot fit, reads 3-5, +/- 0.0015 V
        # self.v_apd_all_down = -0.18997 #96098, 2026-11-21  # S_z=-1 of the degree-2 single-shot fit, reads 3-5, +/- 0.0011 V (down rises ~8 mV from read 1 to read 5)
        self.v_apd_all_down = -0.18541 #96298, 2026-11-21  # 4th periodic 3-pt recal, reads 3-5, +/- 0.0015 V; +4.6 mV vs #96098, +1.5 mV vs #96235
        # self.v_apd_all_down = -0.18691 #96235, 2026-11-21  # 3rd periodic 3-pt recal, reads 3-5, +/- 0.0017 V; +0.2 mV vs #96173
        # self.v_apd_all_down = -0.18715 #96173, 2026-11-21  # 2nd periodic 3-pt recal, reads 3-5, +/- 0.0017 V; +2.3 mV vs #96130
        # self.v_apd_all_down = -0.18944 #96130, 2026-11-21  # periodic 3-pt recal, reads 3-5, +/- 0.0018 V; +0.6 mV vs #96098
        # self.n_photons_per_shot = 691.7
        # self.n_photons_per_shot = 614.32 #89442, 2026-10-29  # scope integral, up minus down per pulse, +/- 30
        # self.n_photons_per_shot = 538.19 #89746, 2026-10-29  # scope integral, up minus down per pulse, +/- 33
        # self.n_photons_per_shot = 415.32 #89937, 2026-10-29  # scope integral, up minus down per pulse, +/- 51
        # self.n_photons_per_shot = 308.16 #89960, 2026-10-29  # scope integral, up minus down per pulse, +/- 42
        # self.n_photons_per_shot = 545.02 #90019, 2026-10-30  # scope integral, up minus down per pulse, +/- 53
        # self.n_photons_per_shot = 551.95 #90202, 2026-10-30  # scope integral, up minus down per pulse, +/- 53
        # self.n_photons_per_shot = 751.5 #96098, 2026-11-21  # scope integral, up minus down per pulse, reads 3-5, +/- 26; SR560 gain 500 / LP 300 kHz per the user 11-21 (not recorded in the run file)
        self.n_photons_per_shot = 626.5 #96298, 2026-11-21  # 4th periodic recal, scope integral, reads 3-5 (-16 % vs #96235)
        # self.n_photons_per_shot = 749.1 #96235, 2026-11-21  # 3rd periodic recal, scope integral, reads 3-5
        # self.n_photons_per_shot = 829.2 #96173, 2026-11-21  # 2nd periodic recal, scope integral, reads 3-5
        # self.n_photons_per_shot = 814.4 #96130, 2026-11-21  # periodic recal, scope integral, reads 3-5; SR560 gain 500 / LP 300 kHz per the user 11-21
        # self.std_n_photons_up = 132
        # self.std_n_photons_down = 97.663
        # self.std_n_photons_per_shot = 114.83 # avg of up/down
        # self.std_n_photons_per_shot = 97.663 # using down std
        # self.std_n_photons_per_shot = 131.75 #89442, 2026-10-29  # 614.3 * 8.64 mV / 40.30 mV (within-run, up = the larger)
        # self.std_n_photons_per_shot = 141.53 #89746, 2026-10-29  # 538.2 * 9.06 mV / 34.45 mV (within-run, down = the larger)
        # self.std_n_photons_per_shot = 130.23 #89937, 2026-10-29  # 415.3 * 9.82 mV / 31.31 mV (within-run, down)
        # self.std_n_photons_per_shot = 112.31 #89960, 2026-10-29  # 308.2 * 8.41 mV / 23.08 mV (within-run, up)
        # self.std_n_photons_per_shot = 124.0 #90019, 2026-10-30  # 545 * 8.59 mV / 37.73 mV (within-run, up)
        # self.std_n_photons_per_shot = 151.98 #90202, 2026-10-30  # 552 * 10.37 mV / 37.66 mV (within-run, up)
        # self.std_n_photons_per_shot = 367.98 #92603, 2026-11-05  # 552 * 9.49 mV / 14.24 mV (within-run, down; reads 3-5; n_photons kept, scope check failed)
        # self.std_n_photons_per_shot = 111.38 #96098, 2026-11-21  # 751.5 * 7.60 mV / 51.29 mV (within-run, up; reads 3-5)
        self.std_n_photons_per_shot = 114.10 #96298, 2026-11-21  # 626.5 * 8.31 mV / 45.65 mV (within-run, largest endpoint noise; 10 shots per area); midpoint kept at #96098
        # self.std_n_photons_per_shot = 122.65 #96235, 2026-11-21  # 749.1 * 8.54 mV / 52.14 mV (within-run, largest endpoint noise; 10 shots per area); midpoint kept at #96098
        # self.std_n_photons_per_shot = 140.61 #96173, 2026-11-21  # 829.2 * 8.78 mV / 51.77 mV (within-run, largest endpoint noise; 10 shots per area); midpoint kept at #96098
        # self.std_n_photons_per_shot = 167.06 #96130, 2026-11-21  # 814.4 * 11.03 mV / 53.75 mV (within-run, largest endpoint noise; 10 shots per area, so noisier than #96098's estimate); midpoint kept at #96098 (physicist amendment: 3 areas = 0 dof)
        # self.feedback_measurement_midpoint_fraction = 0.50278
        # self.feedback_measurement_midpoint_fraction = 0.5 #89442, 2026-10-29  # linear map (quadratic term not resolved)
        # self.feedback_measurement_midpoint_fraction = 0.5 #89746, 2026-10-29  # linear map (degree 1 by procedure; deg-2 midpoint 0.691 +/- 0.055 NOT used)
        # self.feedback_measurement_midpoint_fraction = 0.5 #89937, 2026-10-29  # linear map (quadratic term not resolved)
        # self.feedback_measurement_midpoint_fraction = 0.5 #89960, 2026-10-29  # linear map
        # self.feedback_measurement_midpoint_fraction = 0.5 #90019, 2026-10-30  # linear map
        # self.feedback_measurement_midpoint_fraction = 0.5 #90202, 2026-10-30  # linear map (degree 1 by procedure; deg-2 midpoint 0.85 +/- 0.07 NOT used)
        # self.feedback_measurement_midpoint_fraction = 0.58247 #92603, 2026-11-05  # quadratic fit, reads 3-5, +/- 0.14; quadratic term not resolved (F p .55), 0.6 SE from 0.5
        self.feedback_measurement_midpoint_fraction = 0.58198 #96098, 2026-11-21  # quadratic fit, reads 3-5, +/- 0.030 (read 1 alone 0.65 +/- 0.05)

        self.back_action_coherence = 0.8445 #88845-88847, 2026-10-26  # open-loop simcheck re-measure (SIMCHECK_PREREG.md sha c3448752, fit_remeasure.py 489c70c0): C0 under the live model, APD scale fixed at map #88792,88794 (34.21 mV), +/- 0.006, Raman lock 44.89 GHz, f_LS 26.2 kHz

        # State-dependent read model (READ_TWIST_SIGN in kexp.base.feedback): the read's z twist (rad)
        # and coherence slope per unit s_z at the read. 0 = off.
        self.read_twist_per_sz = 0.7226 #96962+96964+96966+96981-96984, 2026-11-25  # user 11-25 "Replace the twist for now". Twist ext. E1 pooled 7 T1 runs at 0.21 V set_power (f_LS 30.8 +/- 0.8 kHz), +/- 0.0545 (chi2_red 1.18, 3 dof), FIGURE-QUALITY with the optional-stopping label (extension decided after T1a-c missed SE <= 0.06); alpha 0.967 +/- 0.026; reference measured per theta; agrees with 0.7799 at -0.56 SE. CAVEAT (gate GATE_EXTENSION_READ.md): measured at 0.21 V set_power, NOT under the feedback read's servo light shift; not validated by a sim check
        # self.read_twist_per_sz = 0.7799 #96383, 2026-11-21  # check_twist with the 45 ms ramp, t_pi 9.947 us (#96378, one set with it), larger-of-two phase SE: +/- 0.0874 (chi2_red 2.97, 3 dof, errors scaled); clipped-OD fixed box; unclipped N gives 0.877 +/- 0.073; t0 127->400 ns moves it +0.007; Raman lock 49.096 GHz (SD 1.6 MHz); reference assumed pi. Not yet validated by a sim check at these constants
        # self.read_twist_per_sz = 0.976 #89437, 2026-10-28  # check_twist Ramsey phase vs s_z, +/- 0.111 (chi2_red 1.67, 3 dof, errors scaled), Raman lock 46.055 GHz (SD 2.8 MHz); contrast/sin(theta) not flat; reference assumed pi
        # self.read_twist_per_sz = 1.350 #88845-88847, 2026-10-26  # open-loop simcheck re-measure (SIMCHECK_PREREG.md sha c3448752): twist per unit s_z, +/- 0.063, Raman lock 44.89 GHz, f_LS 26.2 kHz
        self.back_action_coherence_slope = 0.0
        self.read_alpha_lightshift = 0.7380 #96383, 2026-11-21  # same fit, +/- 0.0419; agrees with light shift #96380 (0.684 +/- 0.069 rad over 5 us, 0.67 SE); conditional on t0: 127->400 ns moves it +0.059 (+1.4 SE)
        # self.read_alpha_lightshift = 0.948 #89437, 2026-10-28  # same fit, +/- 0.046; intercept carries the reference phase and Raman detuning
        # self.read_alpha_lightshift = 1.191 #88845-88847, 2026-10-26
        self.feedback_measurement_midpoint_remap_enabled = True

        ### which feedback loop (FeedbackExpt; fastest/fastest_loop.py). 2: the fastest loop (default since
        # 2026-11-04, user: "build it, make it default"); 0: the standard loop. FeedbackExpt records here the
        # loop that ran (0 for a class with its own loop or one the fastest loop refused, with the reason printed).
        self.fast_path = 2
        # integrator settle for feedback reads, with the fastest-loop default (user 2026-11-04: the APD
        # calibrations wait for "the change to the integration settle and such"). 4 -> 2 us: no-atom bench
        # 90907 (+2.1 us margin a step, level unchanged); 1 us rejected (no-atom level -33 mV). The library
        # value (kexp ExptParams) stays 4 us. v_apd_all_up / v_apd_all_down (above) were measured at 4 us:
        # recalibrate the APD at 2 us before trusting feedback reads.
        # self.t_integrator_settle = 4.0e-6 #83674, 2026-09-29 (kexp ExptParams)
        self.t_integrator_settle = 2.0e-6 # fastest bench 90907, 2026-11-02; default for feedback 2026-11-04

        ### timing
        self.t_between_pulses_mu = int64(0)
        self.t_calculation_slack_compensation_mu = int64(0.7 * self.feedback_grid_size * 1.e3) + 15000 if self.feedback_grid_size > 10 else int64(10000)
        # +10 us: the new integrator window moved the APD sample 4.7 us later, and ~40 us DRTIO stalls
        # happen (83670-83672); 29.7 -> 39.7 us at grid 21 (user, 2026-09-29)
        self.t_calculation_slack_compensation_mu = self.t_calculation_slack_compensation_mu + int64(10000)
        # The fastest loop replaces the slack above with the measured required slack
        # (fastest/fastest_timing.py required_slack_mu: about -0.42 us, T ~ 26.6 us at grid 21 with the two
        # defaults below; user, 2026-11-05: "pick the wait time from the measured required slack. make this the
        # default behavior"), unless the experiment sets t_calculation_slack_compensation_mu itself or this is 0.
        # A grid above 21 is refused until it has a slack test (fastest/README.md "Slack test"; user 2026-11-05).
        # FeedbackExpt records here whether it was applied (1) or not (0). The standard loop always uses the
        # slack above.
        self.fastest_slack_auto = 1
        # The fastest loop's posterior numerics: 1 lean (fastest_loop.LeanPosterior, the bench kernel's, which
        # every bench floor was measured with), 0 the library's (OverlapPosterior, bit for bit
        # Feedback.generate_posterior on the host). User, 2026-11-05: "port the S2 numerics and fix it to be
        # default if it works fine". FeedbackExpt records the one that ran (0 for the standard loop). Also for runs
        # that keep their own slack (their RTIO schedule is unchanged, their posterior arithmetic is not: equal to
        # rounding); a copy that must match earlier library-posterior runs bit for bit sets this to 0.
        self.fastest_posterior = 1
        # The fastest loop's first gap (pulse 0 -> 1) longer than the rest, step 0 not chained, as every bench
        # rung ran (the first post-read step has ~4.4 us less margin; 90873). User, 2026-11-05: "lengthen only
        # the first gap if it gets rid of the 5us". -1 = auto: 5000 ns when the loop takes the measured required
        # slack (above), 0 when the experiment keeps its own slack (its timeline stays as it was); >= 0 (a
        # multiple of 8 ns) as set. FeedbackExpt records the one that ran (0 for the standard loop).
        self.fastest_first_gap_extra_mu = int64(-1)
        # The fastest loop's gap table (user 2026-12-01: "update fastest loop to support changing gap"):
        # row = gap pattern, column i = ns added to the gap after pulse i, N_pulses - 1 columns. Each entry is
        # 0 (chained, the usual gap) or >= 5000 and a multiple of 8 (not chained). It replaces the first-gap
        # stretch above, so column 0 must be at least that stretch. All zeros = off (the default). Fixed for the run.
        # Set it as a 2-D array. finish_prepare stores it flat, row after row (N_pulses - 1 entries each), as
        # floats holding whole ns: array params must be 1-D float arrays, or no feedback run compiles.
        self.fastest_gap_table_mu = np.zeros(1)
        # the table row a shot uses (scannable); the gaps used are saved per shot in data.fastest_gap_extra_mu
        self.fastest_gap_pattern = 0
        # FeedbackExpt records here whether the table ran (1) or not (0)
        self.fastest_gap_table_on = 0
        self.t_fifo_mu = int64(18416)
        self.t_raman_set_pretrigger_mu = int64(800) & ~7 # int64(1260)

        ### randomized raman pulse times
        # uniform in [min_frac, max_frac] * t_raman_pi_pulse, a pure function of the seed; seed 0 = a
        # fresh seed every shot. Seed and times are saved per shot.
        self.t_raman_pulse_random_bool = 1
        self.t_raman_pulse_seed = 532
        self.t_raman_pulse_min_frac_pi = 1/2
        self.t_raman_pulse_max_frac_pi = 1
        # per-shot drawn pulse times; populated in finish_prepare / scan_kernel
        self.t_raman_pulse_list = np.array([self.t_raman_pulse])

        ### other
        self.pulse_list_span_Omega = 0.
        self.pulse_list_seed = 0
        # 1: FeedbackExpt rewrites the SLM phase-dot mask every shot (see
        # base_expt_feedback.scan_kernel); 0: only at init_kernel (as before 2026-09-28)
        # self.slm_mask_every_shot = 0
        self.slm_mask_every_shot = 1 # 2026-09-30: default on for every FeedbackExpt (user: all APD experiments write the SLM mask per shot; 83472/83473 contrast 32 -> 14 mV with init-only)

        self.t_tweezer_hold = 30.e-3

        self.compute_feedback_grid()

    def compute_feedback_grid(self):
        """The kernel's Omega-unit grid parameters from the base ones (run by compute_derived).
        Convention 1: the offset is already in Omega and is copied."""
        if not hasattr(self, "feedback_grid_convention"):
            return # expt_params_kexp.__init__ runs compute_derived before these exist
        from kexp.base.feedback import feedback_grid_derived
        if int(np.ravel(self.feedback_grid_convention)[0]) < 2:
            self.feedback_initial_offset_Omega = self.feedback_fractional_initial_offset
            return
        try:
            span_Omega, offset_Omega = feedback_grid_derived(
                self.frequency_feedback_grid_full_span, self.feedback_grid_size,
                self.t_raman_pi_pulse, self.feedback_fractional_initial_offset)
        except ValueError:
            # scanned arrays that do not broadcast (end of a 2-D scan): NaN, not a stale value
            span_Omega, offset_Omega = np.nan, np.nan
        self.feedback_guess_span_Omega = span_Omega
        self._feedback_guess_span_Omega_derived = span_Omega
        self.feedback_initial_offset_Omega = offset_Omega


