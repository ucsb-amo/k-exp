# (1) Lines at lower 980 power. Run 104878: the lines move UP as the 980 power goes down (broad cloud 403.6 MHz at 2.0 V, ~408.2 at
# 1.5 V; compact cloud 406.75 at 2.0 V, >= 410 at 1.5 V), so 1.5 V is scanned 406-416 MHz (3 ms) and 1.1 V 408-424 MHz (5 ms).
# (2) 405 power scaling at 406.75 MHz, 2.0 V: 405 set point 0.20 / 0.40 / 0.80 V at the same switch amplitude, 0.5-4 ms.
# References: 980 only, same 980 on-time. 0.2 ms time of flight. All in one shuffled run. Sequence of ry_pulse_time_and_power.py.
# One arm = (EO Hz, 980 set point V, 405 switch amplitude or 0 = 405 off, pulse s, 405 set point V).
# Limits (user): 980 1.1-2.2 V, 405 set point <= 1.0 V, switch amplitude <= 0.145.
# End state: 980 and tweezer off before the TOF, 405 switch off, shutter closed, 405 set point 0.40 V; cleanup_scan_kernel
# resets the coils, lightsheet off. Any other exception: cleanup_abort_kernel (coils, 1064, MOT preload off); it does not
# switch the 980 off: an error inside the ramp or pulse leaves it on at <= 2.0 V until the next run's init.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np

AMP_405 = 0.145
ARMS = [(4060.e5 + 5.e5 * n, 1.5, AMP_405, 3.e-3, 0.40) for n in range(21)]
ARMS += [(4080.e5 + 5.e5 * n, 1.1, AMP_405, 5.e-3, 0.40) for n in range(33)]
ARMS += [(406.75e6, 2.0, AMP_405, t, v) for v in (0.20, 0.40, 0.80) for t in (0.5e-3, 1.e-3, 2.e-3, 4.e-3)]
ARMS += 3 * [(411.e6, 1.5, 0., 3.e-3, 0.40), (416.e6, 1.1, 0., 5.e-3, 0.40), (406.75e6, 2.0, 0., 2.e-3, 0.40)]


class ry_low_power_lines(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        for f, v, a, t, v405 in ARMS:
            assert 1.1 <= v <= 2.2 and 0. <= a <= 0.145 and v405 <= 1.0

        self.p.v_pd_ry_405 = 0.40
        self.p.frequency_eo_980 = 405.e6
        self.p.v_ry_980_ramp_end = 2.0
        self.p.amp_dds_405 = 0.
        self.p.t_405_pulse = 1.e-3
        self.p.t_ry_980_ramp = 50.e-3
        self.p.n_ry_980_ramp_steps = 1000

        self.p.conf_arm = 0.
        self.xvar('conf_arm', np.arange(len(ARMS), dtype=float))

        self.p.t_tof = 0.2e-3
        self.p.N_repeats = 3

        self.finish_prepare(shuffle=True)

    def compute_new_derived(self):
        i = np.atleast_1d(np.asarray(self.p.conf_arm)).astype(int)
        scalar = np.ndim(self.p.conf_arm) == 0
        for k, key in enumerate(('frequency_eo_980', 'v_ry_980_ramp_end', 'amp_dds_405', 't_405_pulse', 'v_pd_ry_405')):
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
        self.ry_405.set_power(0.40)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
