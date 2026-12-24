"""Andor unbinned reference: 4 shots of the standard high-field BEC at one time of flight.

Compare the pair binning_test_4x4.py / binning_test_ref.py: image shape, count
levels (below 65535), atom number and cloud size.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class binning_test_ref(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=0,
                      mot_preload=True)
        self.camera_params.gain = 100.      # 300 would saturate 4x4 (16x the counts)
        # full sensor, bin 1 (the default)
        self.p.t_tof = 1500.e-6
        self.p.dummy = 0
        self.xvar('dummy', np.arange(4))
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
