# Rydberg line with the atoms loaded straight from the lightsheet into the 980 trap (2026-12-22 night). The tweezer is never on,
# so the atoms sit in the 980 by construction (tweezer and 980 are still ~16 um apart). Loading: trap 2 of
# MBL/hf_align_sheet_980_tweezer.py. 980 fiber EO 395-412 MHz every 0.5 MHz, one 3 ms 405 pulse, 980 at 2.0 V, 182 A, 0.2 ms TOF.
# Expected from run 104877 (12-21): the cloud in the 980 lost atoms at ~403.6 MHz, ~3 MHz wide.
# 405 set point 0.20 V: tonight its photodiode reaches only 0.28 V, so 0.40 V would not be held.
# Controls in the same shuffled run: 6 x 405 off. One arm = (EO Hz, 405 amplitude).
# Limits (user): 980 0.15-2.2 V, 405 set point <= 1.0 V, switch amplitude <= 0.145.
# End state: all light off before the TOF; any exception: 980 and 405 off, then re-raised.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np

V_405 = 0.20
AMP_405 = 0.145
V_980 = 2.0
T_PULSE = 3.e-3
EO = [395.e6 + 5.e5 * n for n in range(35)]     # 395.0 ... 412.0 MHz every 0.5 MHz
ARMS = [(f, AMP_405) for f in EO] + 6 * [(403.5e6, 0.)]


class ry_line_980trap_395_412(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=2,
                      mot_preload=True)

        assert 0. < V_405 <= 1.0 and 0.15 <= V_980 <= 2.2 and all(0. <= a <= 0.145 for f, a in ARMS)

        self.p.v_pd_ry_405 = V_405
        self.p.v_ry_980_hold = V_980
        self.p.t_405_pulse = T_PULSE
        self.p.frequency_eo_980 = 403.5e6
        self.p.amp_dds_405 = 0.
        self.p.n_ry_980_ramp_steps = 1000
        self.p.t_980_direct_ramp = 0.19
        self.p.t_980_direct_hold = 50.e-3

        self.p.conf_arm = 0.
        self.xvar('conf_arm', np.arange(len(ARMS), dtype=float))

        self.p.t_tof = 0.2e-3
        self.p.N_repeats = 3

        self.finish_prepare(shuffle=True)

    def compute_new_derived(self):
        i = np.atleast_1d(np.asarray(self.p.conf_arm)).astype(int)
        scalar = np.ndim(self.p.conf_arm) == 0
        for k, key in enumerate(('frequency_eo_980', 'amp_dds_405')):
            v = np.array([ARMS[n][k] for n in i])
            setattr(self.p, key, float(v[0]) if scalar else v)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        # prepare_hf_tweezers up to the end of the lightsheet evaporation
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
        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                             v_start=self.p.v_pd_lightsheet_rampup_end,
                             v_end=self.p.v_pd_hf_lightsheet_rampdown_end)
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_end=self.p.i_hf_tweezer_load_current)

        # 980 on at 0 V (integrator cleared just before), then ramped up over the lightsheet
        self.ry_980.set_power(0.)
        self.ry_980.on(v_pd=0.)
        self.ry_980.ramp(t=self.p.t_980_direct_ramp,
                         v_start=0.,
                         v_end=self.p.v_ry_980_hold,
                         n_steps=self.p.n_ry_980_ramp_steps,
                         cubic_ramp=True)
        self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                v_start=self.p.v_pd_hf_lightsheet_rampdown_end,
                                v_end=self.p.v_pd_lightsheet_rampdown3_end)
        self.lightsheet.off()
        self.dac.supply_current_2dmot.set(v=0.)
        self.outer_coil.ramp_supply(t=20.e-3,
                             i_end=self.p.i_hf_raman)
        self.outer_coil.start_pid()
        delay(self.p.t_980_direct_hold)

        if self.p.amp_dds_405 > 0.:
            self.ry_405.reboot()                # shutter open, 3 ms
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
            delay(self.p.t_405_pulse)
            self.ry_405.off()
            self.ry_405.ttl_shutter.off()
        else:
            delay(3.e-3)
            delay(self.p.t_405_pulse)

        self.ry_980.off()

        delay(self.p.t_tof)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.ry_405.off()
            self.ry_980.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
