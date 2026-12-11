"""Organizer 2026-12-04 ~16:0x: KERNEL TEST (A: Rydberg-beam lines kept, beams off). TOF loop 103038 (182 A, -568 MHz, same prep) peak OD 0.73 vs my Andor
hold scan 103040 0.03 two minutes later: field and imaging identical, so the difference is in the Rydberg-sequence kernel.
= ry_abs_vs_hold.py at one hold (0.1 s, as the TOF loop), 10 shots, no Rydberg light. Compared with auto_tof.py and the
other variant, back to back. Peak OD of the mean image reported for each.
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
        self.xvar('t_tweezer_hold', np.array([0.1]))

        self.p.frequency_eo_980 = 418.7e6

        self.p.t_tweezer_hold = 0.5

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 10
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
