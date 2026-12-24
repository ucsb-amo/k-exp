# THIRD SCAN, 395-407 MHz: in run 104875 the 5 ms loss kept growing down to the 406 MHz edge. Pulses 1.5 and 5 ms.
# Header of the parent file ry_line_406_418_tof02.py:
# Rydberg line search 406-418 MHz (980 fiber EO), 980 at 2.0 V, 182 A (user plan 2026-12-21, small 980 beam: a pulse
# shorter than 5 ms is added so a strong line is not hidden by complete loss). Sequence from
# ../overnight_2026-12-10/ry980_wide_even.py; new: arms list with controls in the same shuffled run,
# 405 shutter closed after the pulse. SECOND VERSION: 0.2 ms time of flight. At 4 ms (run 104873) the 980 alone emptied the
# counting box; run 104874 showed it heats the cloud but keeps the atoms, and the heated cloud is not saturated at 0.2 ms.
# Controls are 980 only, 5 per pulse length.
# One arm = (EO Hz, 980 set point V or 0 = 980 off, 405 switch amplitude or 0 = 405 off, pulse s).
# Limits (user): 980 1.1-2.2 V, 405 set point <= 1.0 V, switch amplitude <= 0.145.
# End state: 980 and tweezer off before the TOF, 405 switch off, shutter closed, 405 set point 0.40 V; cleanup_scan_kernel
# resets the coils, lightsheet off. Any other exception: cleanup_abort_kernel (coils, 1064, MOT preload off); it does not
# switch the 980 off: an error inside the ramp or pulse leaves it on at <= 2.0 V until the next run's init.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np

V_405 = 0.40
AMP_405 = 0.145
V_980 = 2.0
PULSES = [1.5e-3, 5.e-3]
EO = [3950.e5 + 2.5e5 * n for n in range(49)]     # 395.00 ... 407.00 MHz every 0.25 MHz
F_CTRL = 401.e6
ARMS = [(f, V_980, AMP_405, t) for t in PULSES for f in EO]
ARMS += 5 * [(F_CTRL, V_980, 0., t) for t in PULSES]


class ry_line_395_407(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        assert V_405 <= 1.0
        for f, v, a, t in ARMS:
            assert (v == 0. or 1.1 <= v <= 2.2) and 0. <= a <= 0.145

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
