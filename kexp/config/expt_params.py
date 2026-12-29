import numpy as np
from numpy import int64
from waxx.config.expt_params import ExptParams as ExptParamsWaxx
from kexp.config.dds_calibration import DDS_VVA_Calibration

class ExptParams(ExptParamsWaxx):
    def __init__(self):
        super().__init__()

        # Standard BEC: 1.52 s/shot (#105242+105246+105264, 2026-12-24). The 2.9 s one of 2026-12-23 (#105056) needs its own
        # sequence code too: git tag bec-2.9s-105061. Its values are the commented lines marked "2.9 s BEC".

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
        # abs_image() with the outer coil PID on: 1 = the coil goes down between the pictures (shot 1.285 s instead of
        # 1.520 s, atoms -0.2 +/- 0.6 %, #105317+105318, 2026-12-24), 0 = after the last one, as before
        self.fast_shot_end = 1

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
        # self.t_d1cmot = 10.e-3
        # self.t_d1cmot = 15.e-3 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        self.t_d1cmot = 0.012633 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        
        self.t_magnet_off_pretrigger = 220.e-6
        self.t_shim_change_pretrigger = 0.e-3
       
        # self.t_gm = 3.e-3
        self.t_gm = 0.0012 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.t_gmramp = 6.e-3 #CC changed from 6.5e-3
        self.t_gmramp = 0.0060737 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK

        # Diagnostic reference images (Base.__init__(diagnostic_images=True)):
        # the 2D-MOT-only window (push off) at the start of mot(). Where each
        # frame sits is on its DiagnosticImage in kexp.config.camera_id
        # (the t_diag_* params until 2026-10-19).
        # self.t_2dmot_prephase = 150.e-3  # 2.9 s BEC
        self.t_2dmot_prephase = 2.e-3 #105242+105246, 2026-12-24  # 1.52 s BEC, user OK  # no push-off window, so no 2D MOT picture; 150.e-3 brings it back (+.15 s)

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
        # self.t_mot_load_total = 1.0 #90212+90213, 2026-10-30  # four-knob bundle: N x1.53/1.50, width same, period 4.62 -> 4.47 s (mot_preload runs only)
        # self.t_mot_load_total = 0.7 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        # self.t_mot_load_total = 0.58669 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.t_mot_load_total = 0.48 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # 2.9 s BEC
        # self.t_mot_load_total = 0.35 #105242+105246, 2026-12-24  # 1.52 s BEC, user OK
        # self.t_mot_load_total = 0.33 #105366, 2026-12-24  # 20 ms moved from the MOT load to the sheet evap, +2.1 +- 0.7 % atoms, user OK
        self.t_mot_load_total = 0.303 #105435, 2026-12-25  # 1.197 s BEC, user OK
        # self.t_mot_load_min = 0.1  # 2.9 s BEC
        # self.t_mot_load_min = 0.08 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.t_mot_load_min = 0.2 #105446, 2026-12-27  # .08 s underflowed there: after a long pre-load the MOT camera's trigger (75 ms before the end of the load) came too late; user OK
        
        # self.t_pump_to_F1 = 200.e-6
        self.t_pump_to_F1 = 0.00017744 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.t_optical_pumping = 200.e-6
        self.t_optical_pumping_bias_rampup = 2.e-3
        
        # self.t_lightsheet_rampup = 75.e-3
        # self.t_lightsheet_rampup = 0.04 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK  # 2.9 s BEC
        self.t_lightsheet_rampup = 0.06 #105242+105246, 2026-12-24  # 1.52 s BEC, user OK
        self.t_lf_lightsheet_rampdown = 1.13
        # self.t_hf_lightsheet_rampdown = 1.1
        # self.t_hf_lightsheet_rampdown = 0.3
        # self.t_hf_lightsheet_rampdown = 0.45 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        # self.t_hf_lightsheet_rampdown = .27 #91427+91428+91434, 2026-11-02  # six-knob evap bundle (+0.8 s/shot), user OK
        # self.t_hf_lightsheet_rampdown = 0.5 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        # self.t_hf_lightsheet_rampdown = 0.35 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        # self.t_hf_lightsheet_rampdown = 0.46785 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK  # 2.9 s BEC
        # self.t_hf_lightsheet_rampdown = 0.14 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        # self.t_hf_lightsheet_rampdown = 0.16 #105366, 2026-12-24  # 20 ms moved from the MOT load to the sheet evap, +2.1 +- 0.7 % atoms, user OK
        # self.t_hf_lightsheet_rampdown = 0.15 #105435, 2026-12-25  # 1.197 s BEC, user OK
        self.t_hf_lightsheet_rampdown = 0.2 #105472+105475+105476, 2026-12-25  # cold cloud: wide part 7.4 -> 2.5 % of the atoms, about 10 % fewer atoms, +0.1 s with the other two (see t_hf_tweezer_1064_rampdown2, v_pd_hf_tweezer_1064_rampdown2_end), user OK
        self.t_hf_lightsheet_rampdown2 = .74
        self.t_lf_lightsheet_rampdown2 = .02
        # self.t_lightsheet_rampdown3 = 200.e-3
        # self.t_lightsheet_rampdown3 = 0.1 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        self.t_lightsheet_rampdown3 = 0.063829 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.t_lightsheet_load = 10.e-3
        self.t_lightsheet_hold = 200.e-3
        
        self.t_tweezer_ramp = .56
        # self.t_tweezer_hold = 10.e-3
        self.t_tweezer_hold = 2.e-3 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK
        self.t_lf_tweezer_1064_ramp = .18
        self.t_lf_tweezer_1064_rampdown = 140.e-3 
        self.t_lf_tweezer_1064_rampdown2 = 450.e-3   
        self.t_lf_tweezer_1064_rampdown3 = .5
        # self.t_hf_tweezer_1064_ramp = 0.19 # 0.16 # .285
        self.t_hf_tweezer_1064_ramp = 0.10 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        # self.t_hf_tweezer_1064_rampdown = 550.e-3 # 200.e-3
        # self.t_hf_tweezer_1064_rampdown = 0.2 #87461, 2026-10-20
        # self.t_hf_tweezer_1064_rampdown = 0.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        # self.t_hf_tweezer_1064_rampdown = 0.6 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        # self.t_hf_tweezer_1064_rampdown = 0.45 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        # self.t_hf_tweezer_1064_rampdown = 0.30 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # 2.9 s BEC
        # self.t_hf_tweezer_1064_rampdown = 0.25 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.t_hf_tweezer_1064_rampdown = 0.23 #105435, 2026-12-25  # 1.197 s BEC, user OK
        # self.fraction_tau_hf_tweezer_evap1 = 0.17 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # evap 1 time constant / ramp time; 1/3 = the ramp before
        self.fraction_tau_hf_tweezer_evap1 = 0.1770833 #105435, 2026-12-25  # 1.197 s BEC, user OK  # 40.7 ms of 230 ms
        self.t_hf_tweezer_sheet_overlap = 0.1 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # tweezer load starts this long before the sheet evap ends (whole ms); 0 = one after the other, as before
        self.t_hf_tweezer_field_ramp = 2.e-3 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # the two small field steps in prepare_hf_tweezers (were t_feshbach_field_ramp, _ramp2 = 12.e-3)
        self.t_hf_raman_field_ramp = 10.e-3 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # ramp to i_hf_raman; 20.e-3 before
        # self.t_hf_raman_field_settle = 2.e-3 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK  # wait after the coil PID starts; 30.e-3 before (field settling NOT measured)  # 2.9 s BEC
        self.t_hf_raman_field_settle = 10.e-3 #2026-12-24  # 1.52 s BEC, user OK  # not from an optimization (0 there): the set point is at i_hf_raman for 40 ms before prepare_hf_tweezers returns
        # the next three are used by prepare_hf_tweezers only; 0, 30.e-3 and 0 give the sequence before 2026-12-25
        self.t_hf_cmot_lead = 7.e-3 #105435, 2026-12-25  # 1.197 s BEC, user OK  # the magtrap supply command comes this long before the end of the MOT; taken out of t_d1cmot
        self.t_hf_field_step_wait = 10.e-3 #105435, 2026-12-25  # 1.197 s BEC, user OK  # wait after the field step to i_hf_tweezer_load_current (T_ANALOG_DELAY before)
        self.t_hf_tweezer_evap1_overlap = 8.e-3 #105435, 2026-12-25  # 1.197 s BEC, user OK  # tweezer evap 1 starts this long before the lightsheet is off
        self.t_hf_sheet_hold = 0.06             # sheet-to-tweezer hand-over lasts this + t_lightsheet_rampdown3
        self.t_hf_sheet_handover_knee = 0.084   # its first part: sheet lowered exponentially to the knee
        self.v_pd_hf_sheet_handover_knee = 0.5  # then linearly to 0
        self.t_hf_servo_before_evap2_end = 0.06 # coil PID on this long before evap 2 ends
        self.t_hf_servo_walk = 0.03             # its walk to i_hf_raman; an 80 ms walk overshoots to 196.7 A (105135)
        # self.t_hf_tweezer_1064_rampdown2 = 300.e-3
        # self.t_hf_tweezer_1064_rampdown2 = 0.1 #87461, 2026-10-20
        # self.t_hf_tweezer_1064_rampdown2 = 0.2 #90212+90213, 2026-10-30  # four-knob bundle, see t_mot_load_total
        # self.t_hf_tweezer_1064_rampdown2 = 0.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        # self.t_hf_tweezer_1064_rampdown2 = 0.15 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        # self.t_hf_tweezer_1064_rampdown2 = 0.11471 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK  # 2.9 s BEC
        # self.t_hf_tweezer_1064_rampdown2 = 0.06 #105242+105246, 2026-12-24  # 1.52 s BEC, user OK  # below t_hf_servo_before_evap2_end the field walk comes after evap 2
        self.t_hf_tweezer_1064_rampdown2 = 0.11 #105472+105475+105476, 2026-12-25  # cold cloud: wide part 7.4 -> 2.5 % of the atoms, about 10 % fewer atoms, +0.1 s with the other two (see t_hf_lightsheet_rampdown, v_pd_hf_tweezer_1064_rampdown2_end), user OK  # below t_hf_servo_before_evap2_end the field walk comes after evap 2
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
        # self.t_magtrap_delay = 1.e-3
        self.t_magtrap_delay = 0.02e-3 #105435, 2026-12-25  # 1.197 s BEC, user OK
        self.t_pre_lightsheet_rampup_delay = 0.e-3
        # self.t_magtrap = 1.2
        # self.t_magtrap = 0.8 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        # self.t_magtrap = 0.71916 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK  # 2.9 s BEC
        self.t_magtrap = 0. #105242+105246, 2026-12-24  # 1.52 s BEC, user OK  # no hold; the trap is on for the lightsheet ramp-up and its own ramp-down
        self.t_magtrap_ramp = .4
        # self.t_magtrap_ramp = 4.4
        # self.t_magtrap_rampdown = .05  # 2.9 s BEC
        self.t_magtrap_rampdown = 0.03 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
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
        # self.t_raman_pi_pulse = 9.294e-06 #98070+#98071, 2026-11-27  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5): 9.139 +/- 0.129 us (98070, chi2/dof 0.87) and 9.553 +/- 0.167 us (98071, chi2r 1.49, errors scaled); pair D +1.96 combined SE (< 2: inverse-variance mean, Rev 19) -> 9.2937 +/- 0.1021 us; +5.8 % (+4.6 SE) vs 8.780 (#97704+#97705, ~12 h earlier, same lock point); contrast 0.244 / 0.198 (morning 0.300 / 0.271). Locks PASS vs 49.6265 GHz (-10.6 / -4.5 MHz). Organizer-2 write-back (user rule: Rabi refit always written back)
        # NOTE, run 101351+101352, 2026-12-01: measured December 1 on the old sequence, before the new BEC; check before relying on it.
        self.t_raman_pi_pulse = 8.820e-06 #101351+#101352, 2026-12-01  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), first Rabi pair of lock epoch E6 (reference 51.6474 GHz, relock 13:31 flipped gain; run-mean locks 51.6392 / 51.5893 GHz, -8 / -58 MHz, PASS; 101351 lock unsettled SD 15.7 MHz): 8.795 +/- 0.086 us (101351, chi2/dof 1.15, errors scaled) and 8.838 +/- 0.076 us (101352, chi2/dof 1.17, decay exp); age-weighted pair rule 7 (rabi_pair_r7): D 0.37 -> 8.8198 +/- 0.0585 us; -2.3 % vs 9.028 (#101250+#101251, ~4 h earlier, E5; 1/Delta predicts ~-0.1 %, residual ~-2.2 % > the 2 % report line); contrast 0.265 / 0.274. Organizer-2 write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 9.028e-06 #101250+#101251, 2026-12-01  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), first Rabi pair of lock epoch E5 (reference 51.4895 GHz, relock 04:26; run-mean locks 51.5395 / 51.5520 GHz, +50 / +63 MHz, PASS): 9.000 +/- 0.101 us (101250, chi2/dof 1.09, errors scaled) and 9.058 +/- 0.107 us (101251, chi2/dof 0.81, decay exp); age-weighted pair rule 7 (rabi_pair_r7): D 0.38 -> 9.0278 +/- 0.0752 us; -2.2 % vs 9.230 (#100923+#100924, ~9 h earlier, E4); contrast 0.243 / 0.264. Write-back by the spin-state imaging session (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 9.230e-06 #100923+#100924, 2026-12-01  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), B7 closing pair (paper datasets, after B7 run A 100922), E4 lock epoch (reference 51.3601 GHz; run-mean locks 51.3388 / 51.3461 GHz, PASS): 9.194 +/- 0.103 us (100923, chi2/dof 1.16, errors scaled) and 9.258 +/- 0.091 us (100924, chi2/dof 0.96); age-weighted pair rule 7 (rabi_pair_r7): D 0.45 -> 9.2302 +/- 0.0699 us; +1.7 % vs 9.072 (#100918+#100919, ~55 min earlier, same epoch; 1.7 combined SE, below the 2.5 'area drift in block' label); contrast 0.24 / 0.259. Paper-dataset run manager write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 9.072e-06 #100918+#100919, 2026-11-30  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), B7 opening pair (paper datasets, after B3 run 100916 and B7.0 run 100917), E4 lock epoch (reference 51.3601 GHz; run-mean locks 51.3121 / 51.3131 GHz, PASS): 9.024 +/- 0.068 us (100918, chi2/dof 0.46) and 9.195 +/- 0.116 us (100919, chi2/dof 1.56, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 1.24 -> 9.0718 +/- 0.0618 us; -1.6 % vs 9.223 (#100907+#100908, ~45 min earlier, same epoch); contrast 0.242 / 0.242. Paper-dataset run manager write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 9.223e-06 #100907+#100908, 2026-11-30  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), B3 opening pair (paper datasets, after B2 run 100906), E4 lock epoch (reference 51.3601 GHz; run-mean locks 51.3476 / 51.3362 GHz, PASS): 9.206 +/- 0.103 us (100907, chi2/dof 0.81) and 9.239 +/- 0.104 us (100908, chi2/dof 1.03, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 0.22 -> 9.2225 +/- 0.0747 us; +0.6 % vs 9.169 (#100894+#100895, ~50 min earlier, same epoch); contrast 0.249 / 0.244. Paper-dataset run manager write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 9.169e-06 #100894+#100895, 2026-11-30  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), post-relock pair (FP relock 21:59, flipped gain), E4 lock epoch (reference 51.3601 GHz declared 22:05; run-mean locks 51.3617 / 51.3618 GHz, PASS): 9.246 +/- 0.118 us (100894, chi2/dof 1.08, errors scaled) and 9.067 +/- 0.139 us (100895, chi2/dof 1.48, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 0.97 -> 9.1689 +/- 0.0914 us; +4.9 % (+3.9 combined SE) vs 8.742 (#100706+#100707, ~9 h earlier, E3) where 1/Delta for +573 MHz predicts about -1.1 %: REPORTED (policy rule 6); Raman intensity PID log flat all day (meas/set 1.83/1.47, out within 0.5 %), no power cause found; area drift accepted per user 11-24 (cf. +5.8 % in 12 h on 11-27); contrast 0.229 / 0.260. Lock-fault runs 100883/100884 (8190/8191) not used. Organizer-2 write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 8.742e-06 #100706+#100707, 2026-11-30  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), user's Rabi check before the high-res interaction-twist runs, E3 lock epoch (reference 50.7872 GHz; run-mean locks 50.7939 / 50.7952 GHz, PASS): 8.723 +/- 0.071 us (100706, chi2/dof 1.53, errors scaled) and 8.769 +/- 0.087 us (100707, chi2/dof 1.52, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 0.39 -> 8.7424 +/- 0.0576 us; -2.3 % (-2.5 combined SE) vs 8.947 (#99410+#99411, ~32 h earlier, same epoch, lock +7 MHz); contrast 0.282 / 0.275. Organizer-2 write-back (user rule: Rabi refit always written back)
        # self.t_raman_pi_pulse = 8.947e-06 #99410+#99411, 2026-11-29  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), SB3R CLOSING RABI PAIR, E3 lock epoch after the 11-29 03:54 relock (reference 50.7872 GHz; run-mean locks 50.7737 / 50.8059 GHz): 8.927 +/- 0.080 us (99410, chi2/dof 0.64) and 8.968 +/- 0.084 us (99411, chi2/dof 1.57, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 0.34 -> 8.9469 +/- 0.0599 us; -0.2 % vs 8.968 (#99385+#99386, E2); vs the SB3R opening anchor 8.912 (#99369+#99370): +0.4 combined SE (Rabi area alarm NOT raised); 1/Delta for +336 MHz predicted about +0.7 %; contrast 0.245 / 0.285. Organizer-2 write-back
        # self.t_raman_pi_pulse = 8.968e-06 #99385+#99386, 2026-11-28  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), E2 lock epoch (reference 50.4517 GHz; run-mean locks 50.4788 / 50.4882 GHz), SB3R rule 7 pair called by monitor f06 (#99383 t_pi_eff 9.108 us, +2.2 % vs the 8.912 anchor): 9.035 +/- 0.098 us (99385, chi2/dof 0.78) and 8.919 +/- 0.085 us (99386, chi2/dof 1.61, errors scaled); age-weighted pair rule 7 (rabi_pair_r7): D 0.87 -> 8.9679 +/- 0.0654 us; +0.6 % (+0.056 +/- 0.094 us) vs 8.912 (#99369+#99370, ~4.4 h earlier, same epoch): the pair does NOT confirm the monitor's +2.2 % area move; contrast 0.236 / 0.242. SB3R pins unchanged (frozen). Organizer-2 write-back
        # self.t_raman_pi_pulse = 8.912e-06 #99369+#99370, 2026-11-28  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), NEW LOCK EPOCH E2 after the 11-28 17:17 relock (reference 50.4517 GHz, declared 18:4x from 99364-99366; run-mean locks 50.4493 / 50.4498 GHz): 8.952 +/- 0.098 us (99369, chi2/dof 1.51, errors scaled) and 8.879 +/- 0.091 us (99370, chi2/dof 0.91); age-weighted pair rule 7 (rabi_pair_r7): D 0.53 -> 8.9123 +/- 0.0681 us; -1.2 % (-0.106 +/- 0.088 us) vs 9.0181 (#99155+#99156, ended R8 epoch); 1/Delta for +368 MHz predicts about +0.7 % (9.08 us): inside the registered 8.90-9.26 us window, at its low edge; contrast 0.300 / 0.241. Organizer-2 write-back
        # self.t_raman_pi_pulse = 9.018e-06 #99155+#99156, 2026-11-28  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), same lock epoch (reference 50.0836 GHz; run-mean locks 50.1227 / 50.1257 GHz, +39 / +42 MHz), check pair after the R8 n1 fit run (GATE_R8_N1 Q3): 8.888 +/- 0.081 us (99155, chi2/dof 0.96) and 9.119 +/- 0.074 us (99156, chi2/dof 1.03, errors scaled); age-weighted pair rule 7 (rabi_pair_r7 8f39c551813f77b1): D 2.04 -> 9.0181 +/- 0.0564 us; -2.8 % (-0.258 +/- 0.098 us, 2.6 SE) vs 9.2758 (#98872+#98873, ~8 h earlier, same epoch; 1/Delta for +40 MHz predicts ~0.1 %): Rabi rate UP, as the R8 fit-run areas (+2.3 % n0, +3.9 % n1 vs the anchor); AMEND_5 area alarm NOT raised (|diff| 0.258 < 0.339 us); contrast 0.265 / 0.290. Organizer-2 write-back
        # self.t_raman_pi_pulse = 9.276e-06 #98872+#98873, 2026-11-28  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), NEW LOCK EPOCH after the 11-28 03:31 relock (gain sign flipped; reference 50.0836 GHz, declared 04:3x from 98867-98869; run-mean locks 50.0834 / 50.0887 GHz): 9.312 +/- 0.109 us (98872, chi2/dof 0.96) and 9.238 +/- 0.114 us (98873, chi2/dof 0.88); age-weighted pair rule 7 (rabi_pair_r7 8f39c551813f77b1): D 0.46 -> 9.2758 +/- 0.0804 us; +0.6 +/- 1.2 % vs 9.2235 (#98604+#98605, previous epoch 49.35 GHz, lock moved about +0.73 GHz); AMEND_5 area alarm NOT raised (|diff| 0.077 < 0.380 us); contrast 0.267 / 0.270. Organizer-2 write-back
        # self.t_raman_pi_pulse = 9.223e-06 #98604+#98605, 2026-11-27  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), SB2 CLOSING pair (same lock epoch, run-mean locks 49.3498 / 49.3540 GHz, +18.8 / +23.0 MHz vs reference 49.3310): 9.308 +/- 0.111 us (98604, chi2/dof 1.77, errors scaled) and 9.166 +/- 0.093 us (98605, chi2/dof 1.21); age-weighted pair rule 7 (rabi_pair_r7 8f39c551813f77b1): D 0.96 -> 9.2235 +/- 0.0723 us; -1.4 % vs 9.353 (#98375+#98376, ~11 h earlier); AMEND_5 area alarm NOT raised (|diff| 0.130 < 3 x 0.122 us); contrast 0.264 / 0.274. Organizer-2 write-back
        # self.t_raman_pi_pulse = 9.353e-06 #98375+#98376, 2026-11-27  # rate 1/(2f), 300 ms hold (block300 rabi_hold300_b1123_w5), NEW LOCK EPOCH after the 11-27 relock (reference 49.3310 GHz, declared 10:36): 9.437 +/- 0.102 us (98375, chi2/dof 1.21) and 9.291 +/- 0.090 us (98376, chi2/dof 1.22); age-weighted pair rule 7 (q 0.0035 us^2/h, rabi_pair_r7 8f39c551813f77b1): D 1.04 -> 9.3531 +/- 0.0689 us; +0.6 % vs 9.294 (previous epoch, 49.6265 GHz) where 1/Delta predicts -0.6 % for -296 MHz (+1.2 +/- 1.3 % beyond, < 2 %); contrast 0.284 / 0.283. Organizer-2 write-back
        # self.t_raman_pi_pulse = 8.780e-06 #97704+#97705, 2026-11-26  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; recal after the 11-26 11:17 person relock of the Raman FP lock and two PD-2 failures (97224, 97229); pair AGREES: 8.738 +/- 0.068 (#97704, gauss decay) and 8.819 +/- 0.065 us (#97705, decay none), +0.85 combined SE -> inverse-variance mean 8.7805 +/- 0.0470 us; -0.9 % vs 8.862. Lock point moved -245..-255 MHz with the relock (stable: SD 0.8-4.1 MHz); new lock reference 49.6265 GHz declared 2026-11-26 12:01 from 97704, 97705, 97713 (user 11-10 rule); the pair was taken before that declaration. Organizer-2 write-back (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 8.862e-06 #97108+#97109, 2026-11-25  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; recal before the remesh jitter / wide grid-shift tests; pair AGREES: 8.861 +/- 0.081 (#97108, gauss decay) and 8.863 +/- 0.089 us (#97109, decay none, chi2r 1.39 scaled), +0.01 combined SE -> inverse-variance mean 8.8619 +/- 0.0599 us; -4.05 % vs 9.236 (#96967+#96968, -3.5 combined SE). Organizer 4 write-back (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 9.236e-06 #96967+#96968, 2026-11-25  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; closing Rabi pair of the twist block; pair DISAGREE +2.05 combined SE (8.981 +/- 0.087 us #96967, decay none; 9.236 +/- 0.089 us #96968, gauss decay); rabi_pair Rev 19 takes the later run -> 9.2358 +/- 0.0891 us; the two fits chose different decay models (noise/model systematic ~0.1 us); +3.1 % vs 8.961 (#96960+#96961). Organizer 4 decision 03:3x, written by the calibration reader (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 8.961e-06 #96960+#96961, 2026-11-25  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; opening Rabi pair of the twist block; pair AGREES: 8.933 +/- 0.094 (#96960) and 8.983 +/- 0.085 us (#96961), +0.40 combined SE -> inverse-variance mean 8.9610 +/- 0.0630 us; -0.08 % vs 8.968 (#96936+#96937, -0.08 combined SE). Organizer 4 write-back (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 8.968e-06 #96936+#96937, 2026-11-24  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; evening recal (user 19:3x) after three PD-2 failures; pair AGREES: 9.020 +/- 0.099 (#96936) and 8.926 +/- 0.090 us (#96937), -0.71 combined SE -> inverse-variance mean 8.9684 +/- 0.0666 us; -0.66 % vs 9.028 (#96890+#96891, -0.66 combined SE); Raman pulse area drifts +-1-2 %/h today (organizer3 area_stability). Organizer 4 write-back (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 9.028e-06 #96890+#96891, 2026-11-24  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, servo era; pair AGREES: 9.119 +/- 0.085 (#96890) and 8.931 +/- 0.087 us (#96891), -1.54 combined SE -> inverse-variance mean 9.0276 +/- 0.0607 us; -3.7 % vs 9.371 (#96854); recal after the 12:29 pulse-area alarm (#96887 8.849 +/- 0.082, #96888 chain-step t0 -77.6 ns); 300 ms Rabis today 9.025 / 9.371 / 9.225 / 8.849 / 9.119 / 8.931 us scatter beyond their errors, cause unknown. Organizer 4 write-back (user 11-23: always write back a Rabi refit)
        # self.t_raman_pi_pulse = 9.371e-06 #96853+#96854, 2026-11-24  # rate 1/(2f), 300 ms hold (45 ms ramp incl.), Andor absorption, imaging servo era; the pair DISAGREES: 9.025 +/- 0.106 (#96853) vs 9.371 +/- 0.122 us (#96854), +2.13 combined SE, 27 min apart -> the later one by the registered pair rule (REINIT_TOMO Rev 19), +/- 0.122 us; +3.7 % vs #96814+#96815 (9.038, same hold, ~4 h earlier); Rabi rate unstable at the few-% level, cause unknown. Organizer 4 write-back (user 11-23: always write back a Rabi refit; user 11-24 04:4x: make reasonable choices)
        # self.t_raman_pi_pulse = 9.947e-06 #96378, 2026-11-21  # Rabi WITH the 45 ms painting ramp-off, rate 1/(2f), +/- 0.110 us (chi2/dof 1.39); +3.6 % (~2.5 SE) vs 9.600 (no ramp). One set with read_alpha_lightshift / read_twist_per_sz #96383 (expt_params_feedback.py). One run; the Rabi rate has been unstable: a later ramp Rabi > 2 SE away reopens it
         
        # DAC controlled AO amplitudes
        self.amp_d1_3d_c = 0.3
        self.amp_d1_3d_r = 0.3

        # push beam
        self.detune_push = -3.
        self.amp_push = 0.188

        #2D MOT
        # self.detune_d2v_c_2dmot = -2.9  # 2.9 s BEC
        self.detune_d2v_c_2dmot = -2.15 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.amp_d2v_c_2dmot = 0.188

        # self.detune_d2h_c_2dmot = -2.29  # 2.9 s BEC
        self.detune_d2h_c_2dmot = -1.54 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.amp_d2h_c_2dmot = 0.188

        # self.detune_d2v_r_2dmot = -3.85  # 2.9 s BEC
        self.detune_d2v_r_2dmot = -3.1 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.amp_d2v_r_2dmot = 0.188

        # self.detune_d2h_r_2dmot = -6.73  # 2.9 s BEC
        self.detune_d2h_r_2dmot = -5.98 #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.amp_d2h_r_2dmot = 0.188

        self.v_2d_mot_current = 2.42

        #MOT
        self.detune_d2_c_mot = -5.8
        self.amp_d2_c_mot = 0.188

        # self.detune_d2_r_mot = -3.5
        self.detune_d2_r_mot = -2.8 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        self.amp_d2_r_mot = 0.188

        self.detune_d2_c_hmot = -1.7
        self.detune_d2_r_hmot = -3.2

        self.detune_d1_c_mot = 11.
        self.v_pd_d1_c_mot = 5.0

        self.detune_d1_r_mot = 7.5
        self.v_pd_d1_r_mot = 5.0

        self.i_mot = 23.

        self.v_zshim_current = .25
        self.v_xshim_current = 1.4
        self.v_yshim_current = 1.3

        #D2 CMOT
        self.detune_d2_c_d2cmot = -0.9
        self.amp_d2_c_d2cmot = 0.14

        self.detune_d2_r_d2cmot = -1.5
        self.amp_d2_r_d2cmot = 0.188

        self.v_d2cmot_current = .98


        #D1 CMOT
        # self.detune_d1_c_d1cmot = 7. # 12.1
        self.detune_d1_c_d1cmot = 7.8838 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.pfrac_d1_c_d1cmot =  0.99 # .57

        # self.detune_d2_r_d1cmot = -5.3
        # self.detune_d2_r_d1cmot = -4.3 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        self.detune_d2_r_d1cmot = -3.6023 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.amp_d2_r_d1cmot =  0.05 # 0.047
        # self.amp_d2_r_d1cmot = 0.07 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        self.amp_d2_r_d1cmot = 0.067726 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK

        self.detune_d1_c_sweep_d1cmot_start = 9.
        self.detune_d1_c_sweep_d1cmot_end = 7.
        self.detune_d2_r_sweep_d1cmot_start = -3.
        self.detune_d2_r_sweep_d1cmot_end = -5.
        self.n_d1cmot_detuning_sweep_steps = 100

        self.i_cmot = self.i_mot
        
        #GM
        # self.pfrac_d1_c_gm = .75
        self.pfrac_d1_c_gm = 0.85556 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.pfrac_d1_r_gm = .89
        self.pfrac_d1_r_gm = 0.98 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK

        # self.pfrac_c_gmramp_end = 0.05
        self.pfrac_c_gmramp_end = 0.048576 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.pfrac_r_gmramp_end = 0.8
        self.pfrac_r_gmramp_end = 0.63763 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK

        # self.v_xshim_current_gm = 0.20
        self.v_xshim_current_gm = 0.055649 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.v_yshim_current_gm = 2.4 # 22 Dec 2026
        self.v_yshim_current_gm = 2.2184 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.v_zshim_current_gm = 0.8
        # self.v_zshim_current_gm = 0.9161 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.v_zshim_current_gm = 0.8861 #105399, 2026-12-24  # best z shim moved after 105387, about +10 % atoms, user OK

        # self.detune_d1_c_gm = 7.5 # 7.37F
        self.detune_d1_c_gm = 8.0068 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.pfrac_d1_c_gm = .736 # there is an ND on this photodiode -- much higher power/volt than the repump
        # self.detune_d1_r_gm = 7.5
        self.detune_d1_r_gm = 8.0068 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        # self.pfrac_d1_r_gm = .99

        # Discrete GM ramp
        #v_pd values for start and end of ramp
        # self.pfrac_c_gmramp_end = .04 #0.01
        # self.pfrac_r_gmramp_end = .63# 0.729
        self.n_gmramp_steps = 100

        # mag trap
        # self.i_magtrap_init = 97.
        # self.i_magtrap_init = 92.004 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK  # 2.9 s BEC
        self.i_magtrap_init = 103. #105151+105153, 2026-12-24  # 1.52 s BEC, user OK
        self.i_magtrap_ramp_end = 85.

        self.v_xshim_current_magtrap = 1.3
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
        # self.v_pd_lightsheet_rampup_end = 6.8
        self.v_pd_lightsheet_rampup_end = 6.4703 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.v_pd_lf_lightsheet_rampdown_end = 1.0 #4.16
        # self.v_pd_hf_lightsheet_rampdown_end = 0.65 # 0.85 #4.16
        self.v_pd_hf_lightsheet_rampdown_end = 0.83853 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.v_pd_hf_lightsheet_rampdown2_end = 0.0
        self.v_pd_lightsheet_rampdown3_end = .0
        self.n_lightsheet_ramp_steps = 200
        self.n_lightsheet_evap1_decay_coeff = 1.5

        #1064 tweezer
        self.amp_tweezer_pid1 = .45
        self.amp_tweezer_pid2 = .45 # brimrose AO
        # 1: AO2 gets back the RF that PID2 takes away in a shot, while the tweezer is off, at most .625
        # (kexp/control/ao2_drive.py; atoms +7.6 +/- 2.0 %, trap frequency +5.7 +/- 1.4 % in 25 min runs,
        # #105635-105642, 2026-12-28). 0: always amp_tweezer_pid2
        self.ao2_self_correct = 1
        self.v_pd_tweezer_1064 = 5.

        self.v_pd_lf_tweezer_1064_ramp_end = 8.8
        self.v_pd_lf_tweezer_1064_rampdown_end = 1.25
        self.v_pd_lf_tweezer_1064_rampdown2_end = .18
        self.v_pd_lf_tweezer_1064_rampdown3_end = 2.

        # self.v_pd_hf_tweezer_1064_ramp_end = 8.4
        # self.v_pd_hf_tweezer_1064_ramp_end = 3.5 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        # self.v_pd_hf_tweezer_1064_ramp_end = 6.0 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
        self.v_pd_hf_tweezer_1064_ramp_end = 5.9882 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.v_pd_hf_tweezer_1064_rampdown_end = 0.16 #87461, 2026-10-20
        # self.v_pd_hf_tweezer_1064_rampdown2_end = 0.5
        # self.v_pd_hf_tweezer_1064_rampdown2_end = 0.85 # taken at the new PID2 map (#96059), 2026-11-20
        # self.v_pd_hf_tweezer_1064_rampdown2_end = 3.0 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        # self.v_pd_hf_tweezer_1064_rampdown2_end = 4.5 #104985, 2026-12-23  # x1.55 over 3.5 V, user OK
        self.v_pd_hf_tweezer_1064_rampdown2_end = 3.5 #105472+105475+105476, 2026-12-25  # cold cloud: wide part 7.4 -> 2.5 % of the atoms, about 10 % fewer atoms, +0.1 s with the other two (see t_hf_lightsheet_rampdown, t_hf_tweezer_1064_rampdown2), user OK
        self.n_tweezer_ramp_steps = 200
        # HF tweezer evap 1 painting law: paint_frac = (P/P_max)**e (0.3333 = constant trap frequency)
        # self.paint_amp_exponent_hf_tweezer = 1.0 #87461 (e 0.85-1 best), 2026-10-20
        # self.paint_amp_exponent_hf_tweezer = 1.25 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        # self.paint_amp_exponent_hf_tweezer = 1.4 #104764+104768, 2026-12-19  # after the tweezer realignment, user OK
        self.paint_amp_exponent_hf_tweezer = 1.6 #104938, 2026-12-23  # faster, larger BEC (3x at 3.8 s/shot), user OK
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

        # self.frequency_raman_transition_1m1_2m2 = 147.2593e6 #76037 2026-8-20
        self.frequency_raman_transition_1m1_2m2 = 147.277083e6 #97890+#97891, 2026-11-26  # Ramsey pair (300 ms hold prep, 17 x 7 gaps 20-250 us, t_pi 8.229 us), pair rule PASS (chi2 8.26/6, worst 1.63 SE; D +2.76 SE, lock shift +24.7 MHz < 30): 147277083.3 +/- 84.6 Hz; +163 Hz vs #97036 (agrees). Locks PASS vs 49.6265 GHz. Unmeasured: density shift, 60 Hz field at the fixed line-trigger phase. Contrast-decay sigma_f 1.10 +/- 0.15 kHz (label). Organizer-2 write-back (measured + trusted rule).
        # self.frequency_raman_transition_1m1_2m2 = 147.27692e6 #97036, 2026-11-25  # dark (Ramsey) line, 182 A: F_C + 17.62 +/- 0.37 kHz from 147.2593 MHz, physics-gated (GATE_F2M2_STEP2_READ); sign confirmed by the pre-registered test in #97047. Unmeasured: density shift (model -0.5 to -1.3 kHz, so the zero-density line is likely 0.5-1.3 kHz higher), 60 Hz field at the fixed line-trigger phase. The pulsed (light-on) line sat ~3.2 kHz higher (#97029). Written back on the user's rule 11-25 (measured + trusted values)
        self.t_raman_pi_pulse_1m1_2m2 = 8.229e-06 #97047, 2026-11-25  # |1,-1> -> |2,-2> Raman pi time at fraction_power_raman 0.25, driven at the line above: rate 1/(2f), f 60.76 +/- 1.21 kHz, +/- 0.164 us (SEs x1.13 synthetic-coverage scale), chi2r 1.68; physics-gated (GATE_F2M2_STEP3_READ). New key: nothing reads it yet (the f2m2_* experiments pin their own values). Programmed pulse = this + t_raman_pulse_offset
        # self.frequency_raman_transition = 119.4636e6 #89435
        # self.frequency_raman_transition = 119.46388e6 #89768, 2026-10-29  # Ramsey 13 x 5, +/- 73 Hz, Raman lock 43.17 GHz
        # self.frequency_raman_transition = 119.463528e6 #89967, 2026-10-29  # Ramsey 13 x 5, +/- 130 Hz (-347 Hz vs #89934 at 20:33), Raman lock 45.98 GHz
        # self.frequency_raman_transition = 119.463801e6 #90200, 2026-10-30  # Ramsey 13 x 5, +/- 46 Hz, Raman lock 45.95 GHz
        # self.frequency_raman_transition = 119.463504e6 #90240, 2026-10-30  # Ramsey 13 x 5, +/- 68 Hz (-297 Hz vs #90200), Raman lock 45.95 GHz
        # self.frequency_raman_transition = 119.4632722e6 #98073+#98074, 2026-11-27  # short-T Ramsey pair at the 300 ms hold (block300 ramsey_shortT_hold300_w5_tpi9294), pair rule PASS (D -1.00 SE, chi2 4.76/4, lock shift -16 MHz), 119463272.2 +/- 109.4 Hz; locks PASS vs 49.6265 GHz (11-26 relock point). Organizer-2 write-back (user rule 11-25: measured + trusted)
        # self.frequency_raman_transition = 119.4634079e6 #99407+#99408, 2026-11-29  # SB3R CLOSING PAIR (record for SB3R; E3 lock epoch after the 11-29 03:54 relock; reference 50.7872 GHz; run means 50.7710 / 50.7572 GHz, shift -13.8 MHz): short-T Ramsey pair at the 300 ms hold (block300 ramsey_shortT_hold300_w5_tpi9294), J 119463280.8 +/- 163.1 / 119463537.3 +/- 164.6 Hz, D +256.5 +/- 231.7 Hz (+1.11 SE); pair rule CASE PASS (chi2 3.37/4, worst 1.26 s_T): pin = J 119463407.9 +/- 115.8 Hz (fit SE); -38.1 Hz vs 119463446.0 (#99371+#99372, E2). Organizer-2 write-back (user rule 11-25: measured + trusted)
        # NOTE, run 100983+100984, 2026-12-01: measured December 1 on the old sequence, before the new BEC; check before relying on it.
        self.frequency_raman_transition = 119.4634859e6 #100983+#100984, 2026-12-01  # short-T Ramsey pair at the 300 ms hold (b1b4 fixes ramsey_shortT_hold300_w5_tpi9230, T_PI 9.230 us = library t_pi), J 119463502.7 +/- 169.8 / 119463474.2 +/- 141.0 Hz, D -28.5 +/- 220.8 Hz; pair rule CASE PASS (chi2 2.37/4): pin = J 119463485.9 +/- 108.5 Hz (fit SE); +78.0 Hz vs 119463407.9 (#99407+#99408, E3); locks 51.3479 / 51.3478 GHz vs E4 51.3601 (shift -0.1 MHz), rule 1 PASS. B1 opening pair (paper datasets, run manager 2)
        # self.frequency_raman_transition = 119.4634460e6 #99371+#99372, 2026-11-28  # SB3R OPENING PAIR, E2 LOCK EPOCH after the 11-28 17:17 relock (policy rule 9; REGISTRATION_SB3R 19fd39bf0dadab73 section 3 + AMEND_E2_RELOCK1717 335a8d675de2ab34, B2; reference 50.4517 GHz; run means 50.4518 / 50.4537 GHz, shift +1.9 MHz): short-T Ramsey pair at the 300 ms hold (block300 ramsey_shortT_hold300_w5_tpi9294), J 119463399.1 +/- 138.4 / 119463505.9 +/- 156.3 Hz, D +106.8 +/- 208.8 Hz (+0.51 SE); pair rule CASE PASS (chi2 2.30/4, worst 1.25 s_T): pin = J 119463446.0 +/- 103.6 Hz (fit SE); -131.8 Hz vs 119463577.8 (#99310+#99311, ended R8 epoch). Organizer-2 write-back (user rule 11-25: measured + trusted)
        # self.frequency_raman_transition = 119.4635778e6 #99310+#99311, 2026-11-28  # SB3R OPENING PAIR (policy rule 9; REGISTRATION_SB3R 19fd39bf0dadab73 section 3, B2), same lock epoch (reference 50.0836 GHz; run means 50.1093 / 50.1166 GHz, shift +7.3 MHz): short-T Ramsey pair at the 300 ms hold (block300 ramsey_shortT_hold300_w5_tpi9294), J 119463528.7 +/- 147.0 / 119463652.1 +/- 180.9 Hz, D +123.4 +/- 233.1 Hz (+0.53 SE); pair rule CASE PASS (chi2 5.01/4, worst 1.50 s_T): pin = J 119463577.8 +/- 114.1 Hz (fit SE); +82.1 Hz vs 119463495.7 (#99127+#99128, ~5.6 h earlier). Organizer-2 write-back (user rule 11-25: measured + trusted)
        # self.frequency_raman_transition = 119.4634957e6 #99127+#99128, 2026-11-28  # NEW LOCK EPOCH after the 11-28 03:31 relock (reference 50.0836 GHz, declared 04:3x): short-T Ramsey pair at the 300 ms hold (block300 ramsey_shortT_hold300_w5_tpi9294; T_PI 9.294 hard-coded, 0.2 % from the 9.276 library value), J 119463494.3 +/- 122.2 / 119463497.3 +/- 135.7 Hz, D +0.02 SE; pair rule (ramsey_pair_rule.py, lock means 50.0746 -> 50.0698 GHz, shift -4.8 MHz) CASE REPEATS (chi2 9.06/4, chi2_rep 7.13/5): pin = J 119463495.7 Hz, uncertainty = per-gap SPREAD 267 Hz (not an SE); +153 Hz vs 119463342.2 (11-27 epoch). Organizer-2 write-back (user rule 11-25: measured + trusted)
        # self.frequency_raman_transition = 119.4633422e6 #98379+#98381, 2026-11-27  # NEW LOCK EPOCH (49.3310 GHz, 11-27 10:36) opening |1,0> pair of the interleave bracket (il_ramsey_shortT_hold300_w5_R10, t_pi 9.353 us); registered fit + pair rule (Rev 16): J 119463480.4 +/- 141.6 / 119463166.6 +/- 159.6, D -1.47 SE, test 2 failed on worst gap 2.13 s_T (chi2 6.30/4) -> CASE REPEATS (chi2_rep 1.39): pin = J = 119463342.2 Hz, uncertainty = per-gap SPREAD 266 Hz (not an SE); locks 49.3293 / 49.3306 GHz (+1.3 MHz). +70 Hz vs 119463272.2 (previous epoch). Organizer-2 write-back
        # self.frequency_raman_transition = 119.4636494e6 #96757+#96758, 2026-11-23  # Ramsey at the 400 ms hold after the Raman relock (49.8739 GHz), +/- 118.2 Hz (organizer P0 pin, written back 11-23 on the user's word)
        # self.frequency_raman_transition = 119.4638257e6 #96087, 2026-11-21  # Ramsey 17 x 5 (10-500 us), +250 +/- 42 Hz (scaled) vs #92596+#92600; per-t centres spread ~150 Hz; Raman lock 49.10 GHz
        # self.frequency_raman_transition = 119.4635753e6 #92596+#92600, 2026-11-05  # Ramsey coarse (17 x 5) + fine (500 us, 15 x 12) inverse-variance mean, +/- 35 Hz, Raman lock 47.19-47.21 GHz; branch: sign-constrained profile, post hoc, next branch at delta-chi2 >= 13.8

        # self.frequency_raman_transition_nf_1m1_20 = 460.7e6 # 1.5 G 1,-1 to 2,0 # not in use: set again below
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
        # self.i_hf_lightsheet_evap1_current = 192.3 # 192.7 #91427+91428+91434, 2026-11-02  # six-knob evap bundle, user OK
        self.i_hf_lightsheet_evap1_current = 192.29 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.i_hf_lightsheet_evap2_current = 193.3

        # self.i_hf_tweezer_load_current = 192.7 # 193.4
        # self.i_hf_tweezer_load_current = 193.3 #91427+91428+91434, 2026-11-02  # six-knob evap bundle (193.0 equal in D2 91430), user OK
        # self.i_hf_tweezer_load_current = 193.21 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.i_hf_tweezer_load_current = 193.04 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK
        # self.i_hf_tweezer_evap1_current = 193.75
        # self.i_hf_tweezer_evap1_current = 193.0 #87461, 2026-10-20
        # self.i_hf_tweezer_evap1_current = 193.02 #104985, 2026-12-23  # search result, x1.2 atoms (also 104999), user OK
        self.i_hf_tweezer_evap1_current = 193.04 #105056, 2026-12-23  # 3766 atoms at 2.91 s/shot (was 3085 at 3.34 s), user OK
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

        # self.frequency_target_405_lock = 741.0928e12
        self.frequency_target_405_lock = 741.092350e12 + 458.8e6 # user 2026-12-02 12:1x after relock: wavemeter 741.092350 THz at 405 EO 458.8 MHz
        # self.frequency_target_980_lock = 306.681900e12 + 60e6 # n = 45
        self.frequency_target_980_lock = 306.681575e12 + 429.3e6 # user 2026-12-02 12:1x after relock: wavemeter 306.681575 THz at 980 EO 429.3 MHz (n = 45)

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
        self.slope_imaging_lightshift_per_v_per_t_1m1_2m2 = 2.5846  # Hz per (V/s) +/- 0.1173 #97925+#97929+#97927, 2026-11-26: |1,-1>-|2,-2> pair (f2m2 track B2; NOTHING READS THIS KEY yet). Fitted s = LS / R INCLUDING the 1.324 dispersive-spot factor (plan C8: not s / 1.324); fit through the origin over 3 servo labels 30/37/45 kHz (LS +29.20 / +36.06 / +43.67 kHz), chi2 0.01/2, p 0.997; imaging detuning -644.6 MHz, SLM phase-dot mask 0.37 pi. Organizer-2 write-back (measured + trusted rule)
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