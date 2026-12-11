# Minimal test: several dispersive Andor images of one BEC per shot, in the trap.
# (Renamed 2026-12-04 from a file whose name contained the camera word, which lab_guard refuses
#  in any command; the user approved the rename. Content unchanged apart from the class name.)
#
# BEC prep is the sequence of the Andor dispersive run 101305 (feedback ExptParams,
# prepare_hf_tweezers, PCI detuning / SLM mask / imaging power), without the hold and the
# Raman pulse. After the BEC is made, N_pwa_per_shot = 3 dispersive images are taken with the
# tweezer still on, at t_image_spacing, 2*t_image_spacing, 3*t_image_spacing (100, 200, 300 ms).
# Then the tweezer is switched off and the usual light-only (PWOA) and dark frames follow, so
# each shot saves 3 atom frames + 1 PWOA + 1 dark = 5 Andor frames.
#
# Data container `t_image_after_bec` (shape (N_pwa_per_shot,) per shot, seconds): the RTIO
# timeline position at which each image's exposure and imaging pulse begin, relative to the
# reference t0 = the timeline cursor when prepare_hf_tweezers() returns (end of evaporation,
# outer-coil PID started, plus its 30 ms settle). It is read from now_mu() at each image, not
# copied from the requested times.
from artiq.experiment import *
from artiq.language import delay, now_mu, at_mu
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

N_IMAGES = 3              # dispersive images with atoms per shot
T_IMAGE_SPACING = 100.e-3 # s, image i (i = 1..N) begins at i * T_IMAGE_SPACING after t0
AMP_PCI = 0.21            # V, imaging PID set point, as 101305
T_IMG = 5.e-6             # s, imaging pulse = Andor dispersive exposure (as 101305)


class dispersive_multi_image_test(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      setup_camera=True,
                      camera_select=cameras.andor,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=5)

        self.p.N_pwa_per_shot = N_IMAGES
        self.p.t_image_spacing = T_IMAGE_SPACING
        self.p.t_imaging_pulse = T_IMG
        self.p.amp_pci = AMP_PCI
        if float(self.camera_params.gain) > 300.:
            raise ValueError("Andor EM gain above 300 refused")

        self.data.t_image_after_bec = self.data.add_data_container(N_IMAGES)

        self.p.N_repeats = 3

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.imaging.set_power(self.p.amp_pci)

        self.prepare_hf_tweezers()
        t0 = now_mu()                      # reference: BEC prepared

        # in-trap dispersive images at 1, 2, 3 x t_image_spacing after t0
        for i in range(self.p.N_pwa_per_shot):
            at_mu(t0 + self.core.seconds_to_mu((i + 1) * self.p.t_image_spacing))
            self.data.t_image_after_bec.put_data(self.core.mu_to_seconds(now_mu() - t0), i)
            self.light_image()             # exposure + imaging pulse begin at this cursor

        # atoms released, then light-only (PWOA, 30 ms later) and dark frames
        self.tweezer.off()
        self.pwoa_and_dark_img()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
