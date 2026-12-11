"""Organizer 2026-12-04 ~14:1x: APD SIGNAL vs ATOM NUMBER, part 2 (Andor). Identical sequence and holds to ry_apd_vs_hold.py
(prepare_hf_tweezers defaults, 182 A with PID, NO 405 / NO 980, xvar t_tweezer_hold {0.02, 0.25, 0.5, 1, 2, 3, 4, 6} s,
N_repeats 6, warmup 5), with the Andor absorption image at the end of the hold instead of the APD read (the existing Andor
Rydberg kernel: 40 ms, tweezer off, t_tof, abs_image at frequency_detuned_hf_f1m1). Count = A13 (4x4-binned clipped OD,
28 px box at BOX.json minus 49 x annulus floor), also the 60 px box; mean OD with the box shown. Rule: ry_apd_vs_hold.py.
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
                      warmup_shots=5)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = 0.
        self.xvar('t_tweezer_hold', np.array([0.02, 0.25, 0.5, 1., 2., 3., 4., 6.]))

        self.p.frequency_eo_980 = 418.7e6

        self.p.t_tweezer_hold = 0.5

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 6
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
