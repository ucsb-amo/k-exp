# Alternates shot by shot between two loads from the lightsheet, to see both trap positions while aligning the 980:
#   do_load_980 = 0: the normal tweezer BEC (prepare_hf_tweezers with evap 2), 980 off all shot;
#   do_load_980 = 1: lightsheet straight into the 980, tweezer off all shot (no evaporation in the 980).
# 405 never on. Both arms are imaged at i_hf_raman, t_tof after the trap is switched off.
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras, Adjust


class hf_load_980_or_tweezer(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True, # False: the 980 set point can be changed live in the Adjust panel
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=0,
                      mot_preload=True)

        self.p.t_tof = 0.2e-3

        # 980 intensity set point: only 0.15 to 2.2 V
        self.p.v_ry_980_load = 2.0
        self.p.t_ry_980_load_ramp = 0.19 # as t_hf_tweezer_1064_ramp
        self.p.n_ry_980_ramp_steps = 1000
        self.p.t_980_hold = 50.e-3 # after the lightsheet is off and the field is at i_hf_raman

        # number of tweezer / 980 pairs
        N_pairs = 5
        # N_pairs = 50
        self.p.do_load_980 = 0.
        self.xvar('do_load_980', np.tile([0., 1.], N_pairs))
        self.p.N_repeats = 1

        v = np.atleast_1d(self.p.v_ry_980_load)
        assert np.all((v >= 0.15) & (v <= 2.2)), "980 set point must be 0.15 to 2.2 V"
        self.adjust('v_ry_980_load', min_val=0.15, max_val=2.2, step=0.1)

        Adjust.__init__(self)
        self.p.t_magtrap = 0.71916  # hold in the trap; the 1.52 s BEC has none (2026-12-24)
        self.finish_prepare(shuffle=False) # keeps the arms alternating

    @kernel
    def prepare_hf_980(self):
        """prepare_hf_tweezers up to the end of the lightsheet evaporation, then the 980 in place of the tweezer."""
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)

        self.gm(self.p.t_gm * s)
        self.gm_ramp(self.p.t_gmramp)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)

        self.outer_coil.on()
        self.outer_coil.set_voltage()
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                             i_start=0.,
                             i_end=self.p.i_hf_lightsheet_evap1_current)

        self.set_shims(0.,0.,0.)

        # lightsheet evap 1
        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                             v_start=self.p.v_pd_lightsheet_rampup_end,
                             v_end=self.p.v_pd_hf_lightsheet_rampdown_end)

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_end=self.p.i_hf_tweezer_load_current)

        # 980 on at 0 V (integrator cleared just before), then ramped up over the lightsheet
        self.ry_980.set_power(0.)
        self.ry_980.on(v_pd=0.)
        self.ry_980.ramp(t=self.p.t_ry_980_load_ramp,
                         v_start=0.,
                         v_end=self.p.v_ry_980_load,
                         n_steps=self.p.n_ry_980_ramp_steps,
                         cubic_ramp=True)

        # lightsheet ramp down to off
        self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                v_start=self.p.v_pd_hf_lightsheet_rampdown_end,
                                v_end=self.p.v_pd_lightsheet_rampdown3_end)
        self.lightsheet.off()

        self.diag.img_tweezer_evap_x.trigger()      # one diagnostic frame per shot, as in prepare_hf_tweezers

        self.dac.supply_current_2dmot.set(v=0.)

        self.outer_coil.ramp_supply(t=20.e-3,
                             i_end=self.p.i_hf_raman)
        self.outer_coil.start_pid()
        delay(30.e-3)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        if self.p.do_load_980 > 0.5:
            self.prepare_hf_980()
            delay(self.p.t_980_hold)
            self.ry_980.off()
        else:
            self.prepare_hf_tweezers(do_tweezer_evap_2=True)
            delay(self.p.t_tweezer_hold)
            self.tweezer.off()

        delay(self.p.t_tof)

        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
