# 980-alone heating: ramp, time on, or three-body loss? (user question 2026-12-21 21:36). 405 never on.
# Arm = (980 set point V or 0 = off, ramp time s, hold s, wait before the 980 s, TOF s).
#  - ramp test: at 1.1 V the total 980 time is 500 ms in every arm, only the ramp length changes (10-499 ms; the BEC trap's axial
#    period is ~55 ms). Colder with a longer ramp = the ramp heats; the same = it does not.
#  - three-body test: every condition also after a 1 s wait in the trap, which burns the atom number down first (about 0.3-0.4 left in
#    run 104871). Heating by three-body loss must be much weaker at the lower number.
#  - TOF 0.2 ms shows whether the cloud splits, 2 ms how hot it is.
# Sequence from ry_line_406_418.py. Limits (user): 980 1.1-2.2 V.
# End state: 980 and tweezer off before the TOF; cleanup_scan_kernel resets the coils, lightsheet off. Any other exception:
# cleanup_abort_kernel; the 980 can stay on at <= 2.0 V until the next run's init.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np

COND = [(1.1, 10.e-3, 490.e-3), (1.1, 50.e-3, 450.e-3), (1.1, 200.e-3, 300.e-3), (1.1, 499.e-3, 1.e-3), (1.1, 50.e-3, 1.e-3),
        (2.0, 50.e-3, 1.e-3), (2.0, 499.e-3, 1.e-3), (0., 50.e-3, 1.e-3), (0., 50.e-3, 450.e-3)]
ARMS = [(v, r, h, w, t) for v, r, h in COND for w in (1.e-3, 1.) for t in (0.2e-3, 2.e-3)]


class ry980_heating(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        for v, r, h, w, t in ARMS:
            assert v == 0. or 1.1 <= v <= 2.2

        self.p.frequency_eo_980 = 412.e6
        self.p.v_ry_980_ramp_end = 2.0
        self.p.t_980_hold = 1.e-3
        self.p.t_wait_before_980 = 1.e-3
        self.p.do_980_ramp_down = 0.
        self.p.t_ry_980_ramp = 50.e-3
        self.p.n_ry_980_ramp_steps = 1000

        self.p.conf_arm = 0.
        self.xvar('conf_arm', np.arange(len(ARMS), dtype=float))

        self.p.t_tof = 2.e-3
        self.p.N_repeats = 4

        self.finish_prepare(shuffle=True)

    def compute_new_derived(self):
        i = np.atleast_1d(np.asarray(self.p.conf_arm)).astype(int)
        scalar = np.ndim(self.p.conf_arm) == 0
        for k, key in enumerate(('v_ry_980_ramp_end', 't_ry_980_ramp', 't_980_hold', 't_wait_before_980', 't_tof')):
            v = np.array([ARMS[n][k] for n in i])
            setattr(self.p, key, float(v[0]) if scalar else v)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True, squeeze=False, do_paint_squeeze=True)

        delay(self.p.t_wait_before_980)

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

        delay(self.p.t_980_hold)

        if self.p.v_ry_980_ramp_end > 0. and self.p.do_980_ramp_down > 0.5:
            self.ry_980.ramp(t=self.p.t_ry_980_ramp,
                             v_start=self.p.v_ry_980_ramp_end,
                             v_end=0.,
                             n_steps=self.p.n_ry_980_ramp_steps, cubic_ramp=True)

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
