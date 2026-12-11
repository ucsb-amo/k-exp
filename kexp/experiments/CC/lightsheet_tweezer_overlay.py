from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base, img_types, cameras
import numpy as np

# Where do the tweezers pick atoms out of the light sheet?
#
# One run, three kinds of shot, all imaged on the z Basler (looks along z:
# horizontal = x, the tweezer axis; vertical = y):
#   trap_mode 0: the light-sheet cloud at the tweezer-load field, no tweezer
#   trap_mode 1: loaded from the light sheet into the 1064 tweezer
#   trap_mode 2: loaded from the light sheet into the 980 trap
# Overlay the three with overlay_traps.py (same folder).

class lightsheet_tweezer_overlay(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.z_basler,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=5,
                      diagnostic_images=True,
                      mot_preload=True)

        # The z Basler is triggered 17 us before its exposure starts
        # (exposure_delay). t_tof must be longer than that plus the 2 us
        # trigger pulse, or the trigger lands before the trap-off writes and
        # the hardware drops it (sequence error, runs 104495-104499).
        self.p.t_tof = 25.e-6

        # 980 loading settings, as in hf_tweezer_vs_980.py
        self.p.v_pd_ry_980_trap = 2.6
        self.p.t_ry_980_trap_ramp = self.p.t_hf_tweezer_1064_ramp

        self.p.t_tweezer_hold = 1.e-3
        self.p.imaging_state = 2.

        self.p.trap_mode = 0
        self.xvar('trap_mode', [0, 1, 2])
        self.p.N_repeats = 3

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.set_high_field_imaging(i_outer=self.p.i_hf_tweezer_load_current)
        self.imaging.set_power(self.camera_params.amp_imaging)

        self.ry_980.set_power(0.)

        # cooling and light-sheet loading
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot)
        self.gm(self.p.t_gm)
        self.gm_ramp(self.p.t_gmramp)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)

        self.dac.yshim_current_control.linear_ramp(self.p.t_yshim_rampdown,
                                                   self.p.v_yshim_current_magtrap, 0., n=500)

        # high field, light-sheet evaporation
        self.outer_coil.on()
        self.outer_coil.set_voltage()
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                                    i_start=0.,
                                    i_end=self.p.i_hf_lightsheet_evap1_current)

        self.set_shims(0., 0., 0.)

        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                                         v_start=self.p.v_pd_lightsheet_rampup_end,
                                         v_end=self.p.v_pd_hf_lightsheet_rampdown_end)

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                                    i_start=self.p.i_hf_lightsheet_evap1_current,
                                    i_end=self.p.i_hf_tweezer_load_current)

        # load (or not)
        if self.p.trap_mode == 0:
            # light sheet only: wait as long as a tweezer ramp takes, light sheet left on
            delay(self.p.t_hf_tweezer_1064_ramp)
        elif self.p.trap_mode == 1:
            self.tweezer.on()
            self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_ramp,
                                          v_start=0.,
                                          v_end=self.p.v_pd_hf_tweezer_1064_ramp_end,
                                          paint=True, keep_trap_frequency_constant=False,
                                          tau=-self.p.t_hf_tweezer_1064_ramp/3)
        else:
            self.ry_980.on()
            self.ry_980.dac_pid.linear_ramp(t=self.p.t_ry_980_trap_ramp,
                                            v_start=0.,
                                            v_end=self.p.v_pd_ry_980_trap,
                                            n=200)
            self.ry_980.dac_pid.set(self.p.v_pd_ry_980_trap)

        # tweezer shots: ramp the light sheet down so only trapped atoms remain
        if (self.p.trap_mode != 0) and (self.p.t_lightsheet_rampdown3 > 10.e-3):
            self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                             v_end=self.p.v_pd_hf_lightsheet_rampdown2_end)

        delay(self.p.t_tweezer_hold)
        self.lightsheet.off()

        if self.p.trap_mode == 1:
            self.tweezer.off()
        elif self.p.trap_mode == 2:
            self.ry_980.off()

        delay(self.p.t_tof)

        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel(setup_slm=False)
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()
        self.mot_observe()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
