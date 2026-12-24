"""Andor 4x4 binning: how short can the gaps between the three frames be?

Scans the atoms -> light and light -> dark gaps together, interleaved with the
standard 30 ms as the control. The camera needs 8.94 ms from one trigger to the
next at 4x4 (SDK cycle time, run 104958); an earlier trigger is ignored, and
every frame after a lost one then belongs to the wrong shot.

What to compare with the 30 ms shots: frames all there, atom signal, leftover
atoms in the light frame at the cloud's position, dark-frame level.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class binning_gap_scan(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=0,
                      mot_preload=True)
        self.camera_params.gain = 100.      # 300 would saturate 4x4 (16x the counts)
        self.camera_params.set_binning(4)
        self.p.t_tof = 500.e-6
        self.p.t_frame_gap = 30.e-3
        self.xvar('t_frame_gap', np.array([10., 12., 15., 20., 30.])*1.e-3)
        self.p.N_repeats = 6
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.camera_params.t_light_only_image_delay = self.p.t_frame_gap
        self.camera_params.t_dark_image_delay = self.p.t_frame_gap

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
