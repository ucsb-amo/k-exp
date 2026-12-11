"""Organizer 2026-12-02 (USER 11:4x iteration): 405 power choice at a PINNED 1000 ms pulse: amps 0, 0.05-0.10, 8 reps; pick amp for 50 % survival on the A13 count (else identical to ry_abs_405cal_500.py).

User 12-01 ~23:30: "the priority is to find the loss signal first, try the andor camera first for some long pulse
times, make sure 405 loss is around 60% survival at around 600ms, 980 max power, look for the loss signal ... run asap".
Copy of HF_experiments/Rydberg/hf_bec_rydberg_scan.py (Andor absorption, f1m1 imaging detuning, t_tof 2.3 ms,
40 ms after the beams before the trap turns off). Changes:
- xvar 'amp_dds_405' = [0 (405 off), 0.06, 0.09, 0.12, 0.145]; 0 means the 405 is never switched on. 0.145 is the
  ry_405_sw DDS default amplitude (dds_id.py) and the highest value used in other Rydberg files (autler_townes_scan).
- 980 off in every shot (405-only survival). v_pd_ry_405 0.4 (user), v_pd_ry_980 2.8 (max per hole_burn.py).
- t_tweezer_hold 600 ms; N_repeats 5; warmup_shots 5. Standard prepare_hf_tweezers (182 A with PID).
PRE-REGISTERED (before data): atom number = waxa clipped OD summed over ONE fixed box, from 4x4-binned frames
(decider; per-pixel clipped sum printed beside). Box: 60 x 60 px centred on the peak of the smoothed shot-averaged OD
of this run (all arms pooled). Survival(amp) = mean N(amp) / mean N(amp 0), SE by error propagation over shots.
Choose the amp whose survival is closest to 0.60 (linear interpolation between bracketing amps, rounded to 0.005).
If survival at 0.145 is still > 0.75: report it, keep 0.145 and raise v_pd_ry_405 in a follow-up (ask the
physicist; the PID set point limit noted in hf_bec_rydberg_calibrate_absorption_405_loss.py is 2.6 V).
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = 0.06
        self.xvar('amp_dds_405', [0., 0.05, 0.06, 0.07, 0.08, 0.09, 0.10])

        self.p.frequency_eo_980 = 418.7e6

        self.p.t_tweezer_hold = 1000.e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 8
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        do_405 = self.p.amp_dds_405 > 0.001

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        self.prepare_hf_tweezers(squeeze=False, do_tweezer_evap_2=True)

        if do_405:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()

        delay(self.p.t_tweezer_hold)

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

        delay(40e-3)

        self.tweezer.off()

        delay(self.p.t_tof)
        self.abs_image()

        self.outer_coil.off()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
