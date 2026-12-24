"""EM gain test, EM gain 0 (EM register off), binning 4x4: the standard high-field BEC at one time of flight.

One of four files (em_gain_test_*.py), the same but for the EM gain and the
on-chip binning. Run in the order A B C D D C B A so slow drifts average out.
Compare per 4x4 pixel block: the OD noise where there are no atoms, and the
shot-to-shot scatter of the atom signal.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class em_gain_test_E_g0_4x4(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)
        self.camera_params.gain = 0.
        self.camera_params.set_binning(4)
        self.p.t_tof = 4.e-3
        self.p.dummy = 0
        self.xvar('dummy', np.arange(8))
        self.finish_prepare(shuffle=False)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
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
        self.end(os.path.abspath(__file__), restart_monitor=False)
