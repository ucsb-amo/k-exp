# Rydberg line after the user's 980 realignment (2026-12-22): is the 980 on the tweezer atoms well enough? 980 fiber EO
# 386-412 MHz every 0.5 MHz, one 1.5 ms pulse, 980 at 2.0 V, 405 set 0.40 V amp 0.145, 182 A, 0.2 ms TOF: the settings of
# the 1.5 ms arm of ry_line_395_407.py (run 104877, misaligned 980: deepest 0.45-0.6 of the 980-only signal at ~404 MHz).
# Range goes lower: more 980 light on the atoms shifts the line to smaller EO.
# Controls in the same shuffled run: 6 x 980 only, 2 x no Rydberg light. One arm = (EO Hz, 980 V, 405 amplitude, pulse s).
# Limits (user): 980 0.15-2.2 V, 405 set point <= 1.0 V, switch amplitude <= 0.145. End state as ry_line_395_407.py:
# all Rydberg light off before the TOF; an exception inside the ramp or pulse can leave the 980 on at <= 2.0 V until the next init.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np

V_405 = 0.40
AMP_405 = 0.145
V_980 = 2.0
PULSES = [1.5e-3]
EO = [386.e6 + 5.e5 * n for n in range(53)]     # 386.0 ... 412.0 MHz every 0.5 MHz
F_CTRL = 401.e6
ARMS = [(f, V_980, AMP_405, t) for t in PULSES for f in EO]
ARMS += 6 * [(F_CTRL, V_980, 0., t) for t in PULSES]
ARMS += 2 * [(F_CTRL, 0., 0., t) for t in PULSES]


class ry_line_386_412_aligned(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        assert V_405 <= 1.0
        for f, v, a, t in ARMS:
            assert (v == 0. or 0.15 <= v <= 2.2) and 0. <= a <= 0.145

        self.p.v_pd_ry_405 = V_405
        self.p.frequency_eo_980 = 412.e6
        self.p.v_ry_980_ramp_end = 2.0
        self.p.amp_dds_405 = 0.
        self.p.t_405_pulse = 1.e-3
        self.p.t_ry_980_ramp = 50.e-3
        self.p.n_ry_980_ramp_steps = 1000

        self.p.conf_arm = 0.
        self.xvar('conf_arm', np.arange(len(ARMS), dtype=float))

        self.p.t_tof = 0.2e-3
        self.p.N_repeats = 2

        self.finish_prepare(shuffle=True)

    def compute_new_derived(self):
        i = np.atleast_1d(np.asarray(self.p.conf_arm)).astype(int)
        scalar = np.ndim(self.p.conf_arm) == 0
        for k, key in enumerate(('frequency_eo_980', 'v_ry_980_ramp_end', 'amp_dds_405', 't_405_pulse')):
            v = np.array([ARMS[n][k] for n in i])
            setattr(self.p, key, float(v[0]) if scalar else v)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True, squeeze=False, do_paint_squeeze=True)

        # 980 on at 0 V (integrator cleared just before), then ramped while the BEC is held
        if self.p.v_ry_980_ramp_end > 0.:
            self.ry_980.set_power(0.)
            self.ry_980.on(v_pd=0.)
            self.ry_980.ramp(t=self.p.t_ry_980_ramp,
                             v_start=0.,
                             v_end=self.p.v_ry_980_ramp_end,
                             n_steps=self.p.n_ry_980_ramp_steps, cubic_ramp=True)
        else:
            delay(self.p.t_ry_980_ramp)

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

        self.tweezer.off()
        self.ry_980.off()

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
