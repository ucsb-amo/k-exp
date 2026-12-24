# Pulse time on the loss lines at three 980 powers (lines from runs 104877-104879). Compact cloud: 406.75 MHz at 2.0 V, 410.5 at 1.5 V,
# 413.2 at 1.1 V. Broad cloud: 408.5 MHz at 1.5 V, 411.0 at 1.1 V. 405 at 0.40 V. References: 980 only at the same 980 set point and
# three on-times. 0.2 ms time of flight. All in one shuffled run. Sequence of ry_low_power_lines.py.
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
T_PULSE = [0.3e-3, 0.6e-3, 1.e-3, 1.5e-3, 2.5e-3, 4.e-3, 7.e-3, 12.e-3]
LINES = [(406.75e6, 2.0), (410.5e6, 1.5), (413.2e6, 1.1), (408.5e6, 1.5), (411.e6, 1.1)]
ARMS = [(f, v, AMP_405, t, 0.40) for f, v in LINES for t in T_PULSE]
ARMS += [(410.e6, v, 0., t, 0.40) for v in (2.0, 1.5, 1.1) for t in (0.3e-3, 2.5e-3, 12.e-3)]


class ry_pulse_time_3_powers(EnvExperiment, Base):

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
        self.p.N_repeats = 4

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
