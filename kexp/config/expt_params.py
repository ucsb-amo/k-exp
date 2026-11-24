import numpy as np
from numpy import int64
from waxx.config.expt_params import ExptParams as ExptParamsWaxx
from kexp.config.dds_calibration import DDS_VVA_Calibration

class ExptParams(ExptParamsWaxx):
    def __init__(self):
        super().__init__()

        self.t_rtio = 8.e-9

        self.N_shots = 1
        self.N_warmup_shots = 0
        self.N_repeats = 1
        self.N_img = 1
        self.N_shots_with_repeats = 1
        self.N_pwa_per_shot = 1

        #Magnet
        self.t_keysight_analog_response = 27.2e-3
        self.t_hbridge_switch_delay = 80.e-3
        self.t_contactor_close_delay = 25.e-3
        self.t_contactor_open_delay = 12.e-3

        #Imaging
        self.t_imaging_pulse = 10.e-6
        self.t_imaging_pulse_apd_abs = 5.e-6
        self.t_tof_apd_abs = 250.e-6 # affects APD absorption calibration

        # img beam settings
        self.frequency_detuned_imaging = 24.e6
        self.frequency_detuned_imaging_F1 = 445.e6
        self.imaging_state = 2. 
        
        # beatlock settings
        self.beatlock_sign = -1
        self.N_offset_lock_reference_multiplier = 8
        self.frequency_minimum_offset_beatlock = 250.e6
        
        # low field imaging settings at i_spin_mixture = 19.48
        # (free space)
        self.frequency_detuned_imaging_m1 = 290.e6
        self.frequency_detuned_imaging_0 = 322.e6
        self.frequency_detuned_imaging_midpoint = 301.3e6
        # self.frequency_detuned_imaging_midpoint = 608.e6

        # hf imaging settings with i_outer = 182
        # 1,-1 to 2,-2
        # self.frequency_detuned_hf_f1m1 = -545.e6 # 176.5 A
        self.frequency_detuned_hf_f1m1 = -568.e6 # 182 A
        self.frequency_detuned_hf_f2m2 = -710.e6 # - 182 A
        # self.frequency_detuned_hf_midpoint = -640.e6

        # 1,-1 to 1,0
        # self.frequency_detuned_hf_f10 = 
        # self.frequency_detuned_hf_midpoint = -516.5e6 #-504.e6
        self.frequency_detuned_hf_midpoint = -519.5e6 #-504.e6
        # far-detuned total-atom-number APD read ("number PCI"), user 2026-11-23: midpoint - 1.5 GHz. 1.6 GHz is out of
        # reach: beat offset 3.2503 GHz needs a 406 MHz beat ref (DDS limit 400 MHz, N = 8); this is offset 3.1503 GHz,
        # ref 393.8 MHz (beat lock held to 3.2 GHz in #96784). Set point 2.0 V: user after #96808 (midpoint - 1 GHz).
        self.frequency_detuned_imaging_hf_far = -2019.5e6
        self.amp_imaging_hf_far = 2.0

        # self.frequency_detuned_hf_midpoint = -489.5e6 #176.5 A

        ## 3D MOT beam imaging settings        
        self.t_repump_flash_imaging = 10.e-6
        self.detune_d2_r_imaging = 0.
        self.amp_d2_r_imaging = 0.065

        self.t_cooler_flash_imaging = 15.e-6
        self.detune_d2_c_imaging = 0.
        self.amp_d2_c_imaging = 0.065
        
        ## 2D MOT imaging settings
        self.amp_d2_2d_c_imaging = 0.188
        self.amp_d2_2d_r_imaging = 0.188
        self.detune_d2_2d_c_imaging = -1.6
        self.detune_d2_2d_r_imaging = -4.4

        # SLM settings
        self.dimension_slm_mask = 16.e-6 # this parameter has a bug -- it is actually writing "20 px", which ends up being 160um diameter (8 um per px)
        # self.phase_slm_mask = 0.323077 * np.pi  # 89420
        # self.phase_slm_mask = 0.5 * np.pi  #90243, 2026-10-30  # contrast 56 mV vs 35 at the old value, middle of the 0.425-0.575 pi plateau (user)
        # self.phase_slm_mask = 0.52 * np.pi  #90249, 2026-10-30  # fine scan, pre-registered rule (user): best balance about the midpoint with read 1 >= 2/3 of reads 2-5; unconstrained pick 0.5375 pi
        self.phase_slm_mask = 0.37 * np.pi  #96096, 2026-11-21  # user's pick ("Take the 0.37pi") from the ramp phase scan 0.22-0.82 pi x 13 (reads 1-2 kernel): C 59.6 +/- 4.8 mV, SNR 7.6, midpoint 0.58 vs 24.0 +/- 6.0 mV, SNR 2.1 at 0.52 pi; no interleaved confirm run
        self.px_slm_grating_position_x = 994
        self.px_slm_grating_position_y = 824
        self.px_slm_phase_mask_position_x = 1128
        self.px_slm_phase_mask_position_y = 827

        # Cooling timing
        self.t_tof = 20.e-6
        self.t_discharge_igbt = 2.e-3
        
        self.t_mot_kill = 1.
        self.t_2D_mot_load_delay = 1.
        # self.t_mot_load = 1.0
        self.t_mot_load = 1.0
        
        self.t_d2cmot = 50.e-3
        self.t_d1cmot = 10.e-3
        
        self.t_magnet_off_pretrigger = 220.e-6
        self.t_shim_change_pretrigger = 0.e-3
       
        self.t_gm = 3.e-3
        self.t_gmramp = 6.e-3 #CC changed from 6.5e-3

        # Diagnostic reference images (Base.__init__(diagnostic_images=True)):
        # the 2D-MOT-only window (push off) at the start of mot(). Where each
        # frame sits is on its DiagnosticImage in kexp.config.camera_id
        # (the t_diag_* params until 2026-10-19).
        self.t_2dmot_prephase = 150.e-3

        # MOT pre-load (Base(mot_preload=True), off by default): the MOT is
        # switched on at the end of each shot and loads through the gap to the
        # next shot's mot(). do_mot_preload records whether the run used it
        # (set by Base.__init__; not an xvar). t_mot_load_total > 0 makes the
        # in-shot load max(t_mot_load_min, t_mot_load_total - pre-load time)
        # instead of t_mot_load; 0 keeps t_mot_load. Both durations land in
        # data.mot_preload every shot. With the per-shot field read on, a
        # pre-load run takes it at the end of the shot (coils off), not at the
        # shot's start.
        self.do_mot_preload = 0
        # self.t_mot_load_total = 0.
        self.t_mot_load_total = 1.0 #90212+90213, 2026-10-30  # four-knob bundle: N x1.53/1.50, width same, period 4.62 -> 4.47 s (mot_preload runs only)
        self.t_mot_load_min = 0.1
        
        self.t_pump_to_F1 = 150.e-6
        self.t_optical_pumping = 200.e-6
        self.t_optical_pumping_bias_rampup = 2.e-3
        
        self.t_lightsheet_rampup = 75.e-3
        self.t_lf_lightsheet_rampdown = 1.13
        # self.t_hf_lightsheet_rampdown = 1.1
        # self.t_hf_lightsheet_rampdown = 0.3
        # self.t_hf_lightsheet_rampdown = 0.45 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        self.t_hf_lightsheet_rampdown = .27 #91427+91428+91434, 2026-11-02  # six-knob evap bundle (+0.8 s/shot), user OK
        self.t_hf_lightsheet_rampdown2 = .74
        self.t_lf_lightsheet_rampdown2 = .02
        # self.t_lightsheet_rampdown3 = 200.e-3
        self.t_lightsheet_rampdown3 = 0.1 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        self.t_lightsheet_load = 10.e-3
        self.t_lightsheet_hold = 200.e-3
        
        self.t_tweezer_ramp = .56
        self.t_tweezer_hold = 10.e-3
        self.t_lf_tweezer_1064_ramp = .18
        self.t_lf_tweezer_1064_rampdown = 140.e-3 
        self.t_lf_tweezer_1064_rampdown2 = 450.e-3   
        self.t_lf_tweezer_1064_rampdown3 = .5
        self.t_hf_tweezer_1064_ramp = 0.19 # 0.16 # .285
        # self.t_hf_tweezer_1064_rampdown = 550.e-3 # 200.e-3
        # self.t_hf_tweezer_1064_rampdown = 0.2 #87461, 2026-10-20
        self.t_hf_tweezer_1064_rampdown = 0.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        # self.t_hf_tweezer_1064_rampdown2 = 300.e-3
        # self.t_hf_tweezer_1064_rampdown2 = 0.1 #87461, 2026-10-20
        # self.t_hf_tweezer_1064_rampdown2 = 0.2 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        self.t_hf_tweezer_1064_rampdown2 = 0.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        self.t_tweezer_1064_adiabatic_stretch_ramp = .322
        self.t_tweezer_single_move = 4.e-3
        self.t_tweezer_movement_dt = 10.e-6
        self.t_tweezer_amp_ramp_dt = 10.e-6
        self.t_tweezer_pid1_int_clear_delay = 10.e-6 # tweezer.on: switch-on to PID1 integrator clear

        self.t_tweezer_paint_rampdown1 = 45.e-3
        self.t_tweezer_paint_rampdown2 = 8.e-3
        self.t_tweezer_squeezer_ramp_1 = 13.e-3
        self.t_tweezer_squeezer_ramp_2 = 11.e-3
        # self.t_tweezer_squeezer_ramp_2 = 17.e-3

        self.t_ramp_down_painting_amp = 15.e-3
        
        self.t_mot_reload = 2.
        self.t_bias_off_wait = 20.e-3
        
        # self.t_recover = 100.e-3 # removed 2026-10-21 (user): no delay between shots; it guarded scope reads, which cannot outlast the re-arm (both blocking kernel RPCs)
        self.t_magtrap_delay = 1.e-3
        self.t_pre_lightsheet_rampup_delay = 0.e-3
        self.t_magtrap = 1.2
        self.t_magtrap_ramp = .4
        # self.t_magtrap_ramp = 4.4
        self.t_magtrap_rampdown = .05
        self.t_yshim_rampdown = 10.e-3
        
        self.t_feshbach_field_rampup = 50.e-3
        self.t_lf_feshbach_field_rampup = 50.e-3
        self.t_feshbach_field_ramp = 12.e-3
        self.t_feshbach_field_ramp2 = 12.e-3
        self.t_feshbach_field_decay = 20.e-3
        self.t_forced_evap_ramp = 2.

        self.t_feshbach_field_ramp_special = 20.e-3

        # self.t_raman_pi_pulse = 7.0299e-06 #95837, 2026-11-17
        # self.t_raman_pi_pulse = 7.4862e-06 #95942, 2026-11-19
        # self.t_raman_pi_pulse = 8.5226e-06 #95976, 2026-11-19
        # self.t_raman_pi_pulse = 9.3566e-06 #96075, 2026-11-20
        # self.t_raman_pi_pulse = 9.600e-06 #96086+#96089, 2026-11-21  # rate 1/(2f), inverse-variance mean of 9.683 +/- 0.110 and 9.492 +/- 0.126 us (agree 1.1 sigma), +/- 0.083 us (lower bound, fits chi2r ~2); +2.6 % vs #96075, cause unknown
        # self.t_raman_pi_pulse = 9.247e-06 #96755+#96756, 2026-11-23  # Rabi after the Raman relock (49.8739 GHz), 45 ms ramp + 400 ms hold, weighted mean of the two runs, +/- 0.091 us (organizer P0 pin, written back 11-23 on the user's word)
        # self.t_raman_pi_pulse = 9.038e-06 #96814+#96815, 2026-11-23  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), inverse-variance mean of Andor absorption 9.053 +/- 0.110 us (#96814, chi2r 0.80) and APD PCI read 1 9.027 +/- 0.095 us (#96815, servo on, chi2r 1.19; agree 0.2 sigma), +/- 0.072 us; -2.1 % vs 9.247; 400 ms Rabi #96768 read 9.372 +/- 0.092 (2.2 sigma from #96814)
        self.t_raman_pi_pulse = 9.371e-06 #96853+#96854, 2026-11-24  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, imaging servo era; the pair DISAGREES: 9.025 +/- 0.106 (#96853) vs 9.371 +/- 0.122 us (#96854), +2.13 combined SE, 27 min apart -> the later one by the registered pair rule (REINIT_TOMO Rev 19), +/- 0.122 us; +3.7 % vs #96814+#96815 (9.038, same hold, ~4 h earlier); Rabi rate unstable at the few-% level, cause unknown. Organizer 4 write-back (user 11-23: always write back a Rabi refit; user 11-24 04:4x: make reasonable choices)
        # self.t_raman_pi_pulse = 9.947e-06 #96378, 2026-11-21  # Rabi WITH the 45 ms painting ramp-off, rate 1/(2f), +/- 0.110 us (chi2/dof 1.39); +3.6 % (~2.5 SE) vs 9.600 (no ramp). One set with read_alpha_lightshift / read_twist_per_sz #96383 (expt_params_feedback.py). One run; the Rabi rate has been unstable: a later ramp Rabi > 2 SE away reopens it
         
        # DAC controlled AO amplitudes
        self.amp_d1_3d_c = 0.3
        self.amp_d1_3d_r = 0.3

        # push beam
        self.detune_push = -3.
        self.amp_push = 0.188

        #2D MOT
        self.detune_d2v_c_2dmot = -2.9
        self.amp_d2v_c_2dmot = 0.188

        self.detune_d2h_c_2dmot = -2.29
        self.amp_d2h_c_2dmot = 0.188

        self.detune_d2v_r_2dmot = -3.85
        self.amp_d2v_r_2dmot = 0.188

        self.detune_d2h_r_2dmot = -6.73
        self.amp_d2h_r_2dmot = 0.188

        self.v_2d_mot_current = 2.42

        #MOT
        self.detune_d2_c_mot = -2.35
        self.amp_d2_c_mot = 0.188

        self.detune_d2_r_mot = -5.8
        self.amp_d2_r_mot = 0.188

        self.detune_d2_c_hmot = -1.7
        self.detune_d2_r_hmot = -3.2

        self.detune_d1_c_mot = 11.
        self.v_pd_d1_c_mot = 5.0

        self.detune_d1_r_mot = 7.5
        self.v_pd_d1_r_mot = 5.0

        self.i_mot = 23.

        self.v_zshim_current = .15
        self.v_xshim_current = 2.8
        self.v_yshim_current = .86

        #D2 CMOT
        self.detune_d2_c_d2cmot = -0.9
        self.amp_d2_c_d2cmot = 0.14

        self.detune_d2_r_d2cmot = -1.5
        self.amp_d2_r_d2cmot = 0.188

        self.v_d2cmot_current = .98


        #D1 CMOT
        self.detune_d1_c_d1cmot = 7. # 12.1
        self.pfrac_d1_c_d1cmot =  0.99 # .57

        self.detune_d2_r_d1cmot = -5.3
        self.amp_d2_r_d1cmot =  0.05 # 0.047

        self.detune_d1_c_sweep_d1cmot_start = 9.
        self.detune_d1_c_sweep_d1cmot_end = 7.
        self.detune_d2_r_sweep_d1cmot_start = -3.
        self.detune_d2_r_sweep_d1cmot_end = -5.
        self.n_d1cmot_detuning_sweep_steps = 100

        self.i_cmot = self.i_mot
        
        #GM
        self.pfrac_d1_c_gm = .79
        self.pfrac_d1_r_gm = .89

        self.pfrac_c_gmramp_end = 0.05
        self.pfrac_r_gmramp_end = 0.5

        self.v_xshim_current_gm = 0.25
        self.v_yshim_current_gm = 2.14
        self.v_zshim_current_gm = 0.85

        self.detune_d1_c_gm = 7.5 # 7.37F
        # self.pfrac_d1_c_gm = .736 # there is an ND on this photodiode -- much higher power/volt than the repump
        self.detune_d1_r_gm = 7.5
        # self.pfrac_d1_r_gm = .99

        # Discrete GM ramp
        #v_pd values for start and end of ramp
        # self.pfrac_c_gmramp_end = .04 #0.01
        # self.pfrac_r_gmramp_end = .63# 0.729
        self.n_gmramp_steps = 100

        # mag trap
        self.i_magtrap_init = 79.
        self.i_magtrap_ramp_end = 100.

        self.v_xshim_current_magtrap = 2.3
        self.v_yshim_current_magtrap = 0.
        self.v_zshim_current_magtrap = 0.0
        
        #Optical Pumping
        self.detune_optical_pumping_op = 0.0
        self.amp_optical_pumping_op = 0.22
        self.v_anti_zshim_current_op = 0.
        self.v_zshim_current_op = 0.
        self.v_yshim_current_op = 2.0
        self.v_xshim_current_op = 0.17
        self.detune_optical_pumping_r_op = 0.0
        self.amp_optical_pumping_r_op = 0.25

        # ODT
        self.v_pd_lightsheet_pd_minimum = 0.025
        self.v_lightsheet_paint_amp_max = 3.6

        # self.n_lightsheet_rampup_tau_fraction = 1.5
        self.v_pd_lightsheet = 6.9
        self.v_pd_lightsheet_rampup_start = self.v_pd_lightsheet_pd_minimum
        self.v_pd_lightsheet_rampup_end = 6.8
        self.v_pd_lf_lightsheet_rampdown_end = 1.0 #4.16
        self.v_pd_hf_lightsheet_rampdown_end = 0.65 # 0.85 #4.16
        self.v_pd_hf_lightsheet_rampdown2_end = 0.0
        self.v_pd_lightsheet_rampdown3_end = .0
        self.n_lightsheet_ramp_steps = 200
        self.n_lightsheet_evap1_decay_coeff = 1.5

        #1064 tweezer
        self.amp_tweezer_pid1 = .45
        self.amp_tweezer_pid2 = .45 # brimrose AO
        self.v_pd_tweezer_1064 = 5.

        self.v_pd_lf_tweezer_1064_ramp_end = 8.8
        self.v_pd_lf_tweezer_1064_rampdown_end = 1.25
        self.v_pd_lf_tweezer_1064_rampdown2_end = .18
        self.v_pd_lf_tweezer_1064_rampdown3_end = 2.

        self.v_pd_hf_tweezer_1064_ramp_end = 8.4
        self.v_pd_hf_tweezer_1064_rampdown_end = 0.16 #87461, 2026-10-20
        # self.v_pd_hf_tweezer_1064_rampdown2_end = 0.5
        self.v_pd_hf_tweezer_1064_rampdown2_end = 0.85 # taken at the new PID2 map (#96059), 2026-11-20
        self.n_tweezer_ramp_steps = 200
        # HF tweezer evap 1 painting law: paint_frac = (P/P_max)**e (0.3333 = constant trap frequency)
        # self.paint_amp_exponent_hf_tweezer = 1.0 #87461 (e 0.85-1 best), 2026-10-20
        self.paint_amp_exponent_hf_tweezer = 1.25 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        # HF evap 2: PID2 start = this x tweezer_vpd1_to_vpd2(evap-1 end) (bias low: integral2 preload at AO2's peak)
        self.fraction_hf_tweezer_evap2_start = 0.95 #87461, 2026-10-20
        # HF evap 2: 1. = painting held at its evap-1 end value; 0. = constant-trap-frequency law in PID2 units
        self.do_hold_painting_hf_tweezer_evap2 = 0. #87461, 2026-10-20

        self.v_tweezer_paint_rampdown_end1 = -4.985
        self.v_tweezer_paint_rampdown_end2 = -6.5
        # INVALID since PD2 move 2026-10-22: 9.99 > PD2 saturation 9.5 V on new map #87842; recalibrate before use
        # self.v_pd_tweezer_squeeze_rampup_handoff_lp = 9.99 # 0.155 on vpd1
        # PID2 V: PID1 (upstream, at the evap-1 end 0.08 V) caps PID2 at ~3.5 V; 3.3 V is held and hands back to PID1 0.077 V
        # bumplessly (+3.5 % at 0-2 ms, +0.4 % at 10-15 ms; lower H bumps up to +173 %). No atom test yet.
        self.v_pd_tweezer_squeeze_rampup_handoff_lp = 3.3 #88152, 2026-10-23
        self.v_pd_hf_tweezer_squeeze_power = .444

        self.n_tweezers = 2

        self.frequency_tweezer_list1 = [72250000.,72833333.33333333,73416666.66666667,74000000.]
        self.frequency_tweezer_list2 = [74050000.,74683333.33333333,75316666.66666667,75950000.]

        self.amp_tweezer_list1 = [.25,.25,.25,.25]
        self.amp_tweezer_list2 = [.25,.25,.25,.25]

        self.frequency_aod_center = 75.e6

        self.frequency_tweezer_list = [75.e6]
        self.amp_tweezer_list = [.5] 

        self.v_lf_tweezer_paint_amp_max = .5
        # self.v_hf_tweezer_paint_amp_max = -1.94 # -1.7
        # self.v_hf_tweezer_paint_amp_max = 3.25 # 2.0
        self.v_hf_tweezer_paint_amp_max = 4.99 #87465, 2026-10-20


        self.v_paint_amp_end = -5.444444
        self.v_hf_paint_amp_end = -5.4

        # tweezer movement params
        # self.n_steps_tweezer_move = 100
        self.y_tweezer_move = 10.e-6
        self.which_tweezer = 0

        # RF
        self.amp_rf_source = 0.99
        self.n_rf_sweep_steps = 300

        self.t_rf_sweep_state_prep = 100.e-3
        self.frequency_rf_sweep_state_prep_center = 459.3543e6
        self.frequency_rf_sweep_state_prep_fullwidth = 30.e3
        
        # RF
        self.t_rf_state_xfer_sweep = 60.e-3
        self.frequency_rf_state_xfer_sweep_center = 461.7e6
        self.frequency_rf_state_xfer_sweep_fullwidth = 2.e6

        # feshbach field rampup
        # self.i_feshbach_field_rampup_start = 0.
        self.n_field_ramp_steps = 100

        # rydberg
        self.frequency_ao_ry_405_switch = 80.0e6
        self.frequency_ao_ry_980_switch = 80.0e6
        self.amp_ao_ry_405_switch = 0.10
        self.amp_ao_ry_980_switch = 0.34

        # raman
        self.frequency_raman_zeeman_state_xfer_sweep_center = 40.e6
        self.frequency_raman_zeeman_state_xfer_sweep_fullwidth = 5.e6
        self.fraction_power_raman = 0.25
        self.fraction_power_raman_nf = 1.
        # Raman intensity PID: photodiode setpoints (V) for fraction_power_raman = 1, and the
        # photodiode readings with no light. RamanBeamsPID sets each loop to
        # dark + fraction_power_raman * (max - dark).
        
        self.v_pd_dds0_balanced_max = 5.9085 # 2026-11-17 (0.95 x 6.2195)
        self.v_pd_dds1_balanced_max = 7.2665 # 2026-11-17 (0.95 x 7.6489)
        self.v_pd_dds0_dark = 0.0017 # 2026-11-17
        self.v_pd_dds1_dark = 0.0184 # 2026-11-17
        self.n_raman_sweep_steps = 100

        # self.frequency_raman_transition = 41.25e6 # 57 G 1,-1 to 1,0

        self.frequency_raman_transition_1m1_2m2 = 147.2593e6 #76037 2026-8-20
        # self.frequency_raman_transition = 119.4636e6 #89435
        # self.frequency_raman_transition = 119.46388e6 #89768, 2026-10-29  # Ramsey 13 x 5, +/- 73 Hz, Raman lock 43.17 GHz
        # self.frequency_raman_transition = 119.463528e6 #89967, 2026-10-29  # Ramsey 13 x 5, +/- 130 Hz (-347 Hz vs #89934 at 20:33), Raman lock 45.98 GHz
        # self.frequency_raman_transition = 119.463801e6 #90200, 2026-10-30  # Ramsey 13 x 5, +/- 46 Hz, Raman lock 45.95 GHz
        # self.frequency_raman_transition = 119.463504e6 #90240, 2026-10-30  # Ramsey 13 x 5, +/- 68 Hz (-297 Hz vs #90200), Raman lock 45.95 GHz
        self.frequency_raman_transition = 119.4636494e6 #96757+#96758, 2026-11-23  # Ramsey at the 400 ms hold after the Raman relock (49.8739 GHz), +/- 118.2 Hz (organizer P0 pin, written back 11-23 on the user's word)
        # self.frequency_raman_transition = 119.4638257e6 #96087, 2026-11-21  # Ramsey 17 x 5 (10-500 us), +250 +/- 42 Hz (scaled) vs #92596+#92600; per-t centres spread ~150 Hz; Raman lock 49.10 GHz
        # self.frequency_raman_transition = 119.4635753e6 #92596+#92600, 2026-11-05  # Ramsey coarse (17 x 5) + fine (500 us, 15 x 12) inverse-variance mean, +/- 35 Hz, Raman lock 47.19-47.21 GHz; branch: sign-constrained profile, post hoc, next branch at delta-chi2 >= 13.8

        self.frequency_raman_transition_nf_1m1_20 = 460.7e6 # 1.5 G 1,-1 to 2,0
        self.frequency_raman_transition_nf_1m1_2m2 = 458.4e6 # 1.5 G 1,-1 to 2,-2
        self.frequency_raman_transition_nf_10_21 = 462.85e6 # 1.5 G 1,-1 to 2,0
        self.frequency_raman_transition_nf_1m1_20 = 459.87e6 # 9 V X shim (v_x_shim_pol_contrast)

        # raman laser frequency, read per shot from the Bristol wavemeter
        # server into data.frequency_detuned_raman (= mean - reference)
        self.frequency_raman_wavemeter_reference = 389.28617e12 # K-39 D1 line (Bristol GUI f0)
        self.N_raman_wavemeter_avg = 20 # readings averaged (~0.2 s apart)
        self.t_raman_wavemeter_max_age = 10. # readings older than this are not used

        # earth shim values to cancel earths field
        self.v_xcancel = 0.
        self.v_ycancel = 2.
        self.v_zcancel = .86

        self.t_xshim_rampdown = 10.e-3

        # X shim voltage to set quantization axis at no field (corresponds to 2.73 G)
        self.v_x_shim_pol_contrast = 9.

        # low field evap old
        # self.i_evap1_current = 9.5
        # self.i_evap2_current = 31.3
        # self.i_evap3_current = 25.
        # self.i_evap3_current = 16.4

        # low field evap NEW
        self.i_lf_lightsheet_evap1_current = 14.0

        # self.i_lf_tweezer_load_current = 15.3
        self.i_lf_tweezer_load_current = 14.0
        self.i_lf_tweezer_evap1_current = 12.44
        self.i_lf_tweezer_evap2_current = 12.63

        self.i_spin_mixture = 19.48

        # high field evap
        # self.i_hf_lightsheet_evap1_current = 192.7
        self.i_hf_lightsheet_evap1_current = 192.3 # 192.7 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        self.i_hf_lightsheet_evap2_current = 193.3

        # self.i_hf_tweezer_load_current = 192.7 # 193.4
        self.i_hf_tweezer_load_current = 193.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle (193.0 equal in D2 91430), user OK
        # self.i_hf_tweezer_evap1_current = 193.75
        self.i_hf_tweezer_evap1_current = 193.0 #87461, 2026-10-20
        self.i_hf_tweezer_evap2_current = 194.14 # 193.

        self.i_non_inter = 176.

        self.i_hf_raman = 182.
        # self.i_hf_raman = 176.5

        # self.i_evap2_current = 198.45
        # self.i_evap3_current = 198.7

        # forced evap
        self.i_forced_evap_ramp_init = 0.
        # self.n_forced_evap_ramp_steps = 1000
        self.i_forced_evap_ramp_end = 40.

        #
        self.v_integrated_apd_adc_background = -2.1
        # integrator readout window (waxx Integrator; old timing was 0 / 0 / 1 us)
        # light reaches the integrator ~1 us after its command (83668); output rings ~3-4 us after
        # the gate closes (83673/83674); checked through the production path in 83675
        # self.t_integrator_gate_delay = 0.
        self.t_integrator_gate_delay = 0.7e-6 #83675, 2026-09-29
        # self.t_integrator_gate_extra = 0.
        self.t_integrator_gate_extra = 1.0e-6 #83675, 2026-09-29
        # self.t_integrator_settle = 1.e-6
        self.t_integrator_settle = 4.0e-6 #83674, 2026-09-29

        ### OPX+ (quantum machines) handshake -- timing diagram on
        ### Control.handoff_to_quantum_machines; the OPX half is framed by
        ### kexp.control.opx.builder from kexp_channel_map, which reads the
        ### same parameters. These are CONFIG-TIME: never scan or live-adjust
        ### them (kexp.control.opx.opx_config.CONFIG_TIME_PARAMS; refused).
        # Handoff, after the ARTIQ trigger edge:
        #   artiq_side: ARTIQ turns its steady-state RF on (imaging and raman
        #     switch AOMs) and raises the handoff TTL, all at one timestamp.
        #     ASSUMPTION, NOT MEASURED (milestone M1): the OPX has seen the
        #     trigger and its RF-block switches are fully off by then
        #     (trigger latency + 16 ns block play + switch turn-off). QM
        #     publishes no trigger latency; if it is longer than this, both
        #     beams leak for the difference on every shot.
        #   artiq_side + opx_side: ARTIQ returns to the caller; the OPX body
        #     may start (the builder waits the SUM after its block plays:
        #     ChannelMap.t_handoff_settle_s). 1.35 us is 337.5 OPX clock
        #     cycles -- the builder rounds to the 4 ns grid (units.s_to_cc).
        self.t_opx_handoff_artiq_side = 350e-9 # time for OPX to see trigger and react, +time for opx ttl (to rf switches) to ready
        self.t_opx_handoff_opx_side = 1e-6 # slow rf switch turnoff time w MOSFET NOT + ARTIQ DDS rf switch fall time

        # OPX APD integration window (within the acquire window, which is
        # t_imaging_pulse_apd_abs long). Placeholder values, 2026-09-23 --
        # to be calibrated against the ARTIQ sampler path in OPX milestone M3.
        self.t_opx_integration_start = 0.
        self.t_opx_integration_len = 5.e-6

        # Handback, after the OPX hand-back trigger's rising edge (also
        # config-time; timing diagram on handoff_to_quantum_machines):
        #   trigger_receive_latency: until ARTIQ's ttl41 timestamps the edge.
        #   artiq_rtio_delay: ARTIQ switches both RF off and drops the
        #     handoff TTL this long after that timestamp, at one timestamp
        #     (switch-only take-back). It is the kernel CPU's slack to learn
        #     of the edge and submit those three events -- unmeasured on this
        #     machine, printed at VERBOSE by wait_for_quantum_machines_handback;
        #     too short and every shot underflows there.
        #   switch_fall_delay: those switches have fallen; ARTIQ resumes.
        # The OPX holds its RF blocks high and its analog drives untouched
        # for the SUM of the three from its edge (ChannelMap.t_handback_hold_s),
        # then releases the blocks and may ramp the drives.
        self.t_opx_handback_artiq_trigger_receive_latency = 1.e-6
        self.t_opx_handback_artiq_rtio_delay = 3.e-6 # 2026-09-24, switch-only take-back
        self.t_opx_handback_switch_fall_delay = 2.e-6

        self.frequency_target_405_lock = 741.0928e12
        self.frequency_target_980_lock = 306.681900e12 + 60e6 # n = 45

        self.t_ffu_dds_pipeline_latency = int64(79)
        self.t_io_update_pretrigger_mu = int64(32)
        self.t_ffu_pipeline_latency_fudge_mu = int64(0)

        # imaging light shift <-> integrated APD voltage
        # # APD run    75914  (imaging_apd_v_per_t_vs_amp, t_img_pulse = 100.0 us)
        # # Ramsey run 75913  (check_lightshift, t_ramsey = 5.00 us)
        # # valid over f_lightshift = 1.85 .. 74.22 kHz
        # self.slope_imaging_lightshift_per_v_per_t = 2.993175961841646  # Hz per (V/s)
        # # APD runs   96788 / 96790 (before / after, t_img_pulse = 100 us line, mean with half-difference drift term)
        # # Ramsey run 96789  (Ramsey light shift at amps 0.1/0.2/0.4, t_ramsey = 5.00 us, on/off reference)
        # # fit through the origin, +/- 0.235 (12 %), chi2/dof 0.94/2; measured f_lightshift = 9.5 .. 58.4 kHz
        # # 5 us pulse: a finite-pulse-length (edge area) offset is NOT corrected for
        # self.slope_imaging_lightshift_per_v_per_t = 1.898  # Hz per (V/s) #96789, 2026-11-23
        # APD runs   96798 / 96800 (before / after, 100 us line, mean with half-difference drift term; drift +5 %)
        # Ramsey run 96799  (multi-pulse: 30 us gap, 1 x 5 us, 1 x 20 us, 8 x 2.5 us; amps 0.1/0.2/0.4)
        # f from phi = 2 pi f (T_on + K delta), one delta for all amps (delta = -118 +/- 251 ns, not resolved);
        # fit through the origin, +/- 0.129 (6.4 %), chi2/dof 1.54/2; f = 10.1 .. 52.0 kHz
        # (kexp.analysis.calibrations.lightshift_apd.multipulse; 1.898 #96789 agrees, +0.4 SE)
        self.slope_imaging_lightshift_per_v_per_t = 2.000  # Hz per (V/s) +/- 0.129 #96799, 2026-11-23
        # The slope above holds for the SLM FLAT (mask dimension 0, phase 0: what setup_slm writes for absorption
        # imaging; 96798/96800 left the SLM as the absorption run before them set it). With the DISPERSIVE phase spot
        # (16 um, 0.37 pi, at SLM px (1128, 827): dimension_slm_mask 16e-6, phase_slm_mask 0.37 pi #96096) the slope
        # is multiplied by this factor (Base applies it in DISPERSIVE runs). From #96802 (Ramsey, 5 us pulse, APD
        # midpoint read 1, servo at 30 kHz with the spot): measured 39.55 +/- 2.10 kHz / servo APD read-back
        # 29.88 kHz = 1.324 +/- 0.070. Attributed to the spot by decision (user 11-23); the APD side alone is tested
        # by the flat-vs-spot APD run. Recalibrate if the spot settings change.
        self.factor_imaging_lightshift_dispersive_spot = 1.324  # +/- 0.070 #96802, 2026-11-23

        self.compute_derived()

    def compute_gmramp_params(self):
        self.pfrac_c_gmramp_start = self.pfrac_d1_c_gm
        self.pfrac_r_gmramp_start = self.pfrac_d1_r_gm

        self.pfrac_c_gmramp_list = np.linspace(self.pfrac_c_gmramp_start, self.pfrac_c_gmramp_end, self.n_gmramp_steps).transpose()
        self.pfrac_r_gmramp_list = np.linspace(self.pfrac_r_gmramp_start, self.pfrac_r_gmramp_end, self.n_gmramp_steps).transpose()

        cal = DDS_VVA_Calibration()
        self.v_pd_c_gmramp_list = cal.power_fraction_to_vva(self.pfrac_c_gmramp_list).transpose()
        self.v_pd_r_gmramp_list = cal.power_fraction_to_vva(self.pfrac_r_gmramp_list).transpose()

        self.dt_gmramp = self.t_gmramp / self.n_gmramp_steps

    def compute_d1_vvas(self):
        cal = DDS_VVA_Calibration()
        self.v_pd_d1_c_d1cmot = cal.power_fraction_to_vva(self.pfrac_d1_c_d1cmot)
        self.v_pd_d1_c_gm = cal.power_fraction_to_vva(self.pfrac_d1_c_gm)
        self.v_pd_d1_r_gm = cal.power_fraction_to_vva(self.pfrac_d1_r_gm)

    # def compute_tweezer_1064_freqs(self):
    #     if self.frequency_tweezer_auto_compute:
    #         self.frequency_tweezer_list = np.linspace(self.frequency_cat_eye_tweezer,80.e6,self.n_tweezers)
            # self.frequency_tweezer_list = self.frequency_aod_center + (self.n_tweezers-1)/2*self.frequency_tweezer_spacing*np.linspace(-1.,1.,self.n_tweezers)
            # self.frequency_tweezer_list.astype(dtype=float)
            # aprint(self.frequency_tweezer_list.dtype)
            # aprint(type(self.frequency_tweezer_list.dtype))
            # self.frequency_tweezer_list = list(self.frequency_tweezer_list)
        # else:
            # self.frequency_tweezer_list = [self.frequency_aod_center] * self.n_tweezers

    # def compute_tweezer_1064_amps(self):
        # if not self.frequency_tweezer_auto_compute:
        #     if isinstance(self.frequency_tweezer_list,float):
        #         self.n_tweezers = 1
        #     else:
        #         self.n_tweezers = len(self.frequency_tweezer_list)
        # if self.amp_tweezer_auto_compute:
        #     self.amp_tweezer_list = np.ones(self.n_tweezers) / self.n_tweezers
        # else:
        #     self.amp_tweezer_list = self.amp_tweezer_list

    def compute_tweezer_1064_phases(self):
        self.phase_tweezer_array = np.zeros([len(self.amp_tweezer_list)])
        for tweezer_idx in range(len(self.amp_tweezer_list)):
            if tweezer_idx == 0:
                self.phase_tweezer_array[0] =  360.
            else:
                phase_ij = 0
                for j in range(1,tweezer_idx):
                    phase_ij = phase_ij + 2*np.pi*(tweezer_idx - j)*self.amp_tweezer_list[tweezer_idx]
                phase_i = (phase_ij % 2*np.pi) * 360
                self.phase_tweezer_array[tweezer_idx] = phase_i