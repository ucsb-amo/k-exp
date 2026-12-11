# In-trap dispersive images during Rydberg light on the 182 A monomer, vs no Rydberg light.
# User request 2026-12-04 ~17:0x: "fires Rydberg light on the monomer resonance (about 419.6 MHz) and takes dispersive
# images, out to 500 ms; one with Rydberg light and one set with no Rydberg light."
#
# Built from:
#  - dispersive_multi_image_test.py (run 103057): BEC prep, dispersive imaging (feedback ExptParams, PCI detuning
#    frequency_detuned_hf_midpoint, SLM mask, imaging set point 0.21, 5 us pulse = exposure), in-trap images placed with
#    at_mu, t_image_after_bec container;
#  - the user's hf_bec_rydberg_scan.py as run in 102957 (monomer found at 182 A): 980 EO 419.65 MHz, 405 amp 0.07,
#    405 PD 0.65 V, 980 PD 2.8 V, 405 EO at its default (458.8 MHz in 102957), 405 shutter opened by ry_405.reboot()
#    (3 ms) only in shots with the 405 on, both beams switched on right after prepare_hf_tweezers.
#
# Per shot: BEC prep -> 3 ms (405 shutter opens in the Rydberg arm; plain wait in the other) -> t0 -> Rydberg light on
# at t0 (do_ry = 1 only) -> dispersive images at t0 + 100, 200, 300, 400, 500 ms with the Rydberg light still on ->
# Rydberg light off -> tweezer off -> light-only frame 30 ms later, dark frame. 7 Andor frames per shot.
# do_ry = 0 / 1 alternate in shuffled order within the run (5 repeats each), so drifts hit both arms alike.
#
# Container t_image_after_bec (s): RTIO timeline position of each image's exposure start relative to t0 (the moment the
# Rydberg light switches on, or would), read from now_mu().
#
# Known limitation, checked in the analysis: the atom frames of the Rydberg arm are exposed with the Rydberg beams on, the
# light-only frame is not. Light from them reaching the camera would raise I/I0 everywhere in those frames; the
# analysis compares the background (away from the cloud) between arms before reading any cloud signal.
#
# End state: in-sequence the Rydberg beams go off and the 405 shutter closes before the tweezer goes off;
# cleanup_scan_kernel (below) repeats that after every shot, including after a caught RTIOUnderflow; run()'s except
# block does it on any other exception, with coils reset, tweezer and imaging off.
from artiq.experiment import *
from artiq.language import delay, now_mu, at_mu
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

N_IMAGES = 5              # dispersive images per shot, at 1..5 x T_IMAGE_SPACING after t0
T_IMAGE_SPACING = 100.e-3 # s
AMP_PCI = 0.21            # V, imaging PID set point, as 101305 / 103057
T_IMG = 5.e-6             # s, imaging pulse = Andor dispersive exposure

# Rydberg settings of the user's run 102957 (182 A monomer)
F_EO_980 = 419.65e6       # Hz
AMP_DDS_405 = 0.07
V_PD_RY_405 = 0.65        # V
V_PD_RY_980 = 2.8         # V


class dispersive_ry_monomer_test(EnvExperiment, Base):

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

        self.p.frequency_eo_980 = F_EO_980
        self.p.amp_dds_405 = AMP_DDS_405
        self.p.v_pd_ry_405 = V_PD_RY_405
        self.p.v_pd_ry_980 = V_PD_RY_980

        self.p.do_ry = 0
        self.xvar('do_ry', [0, 1])
        self.p.N_repeats = 5

        self.data.t_image_after_bec = self.data.add_data_container(N_IMAGES)

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.imaging.set_power(self.p.amp_pci)

        # Rydberg power set points and 980 EO, as 102957 (every shot, both arms)
        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers()

        if self.p.do_ry == 1:
            self.ry_405.reboot()           # 405 shutter open + 3 ms
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
        else:
            delay(3.e-3)
        t0 = now_mu()                      # reference: Rydberg light on (or would be)
        if self.p.do_ry == 1:
            self.ry_405.on()
            self.ry_980.on()

        for i in range(self.p.N_pwa_per_shot):
            at_mu(t0 + self.core.seconds_to_mu((i + 1) * self.p.t_image_spacing))
            self.data.t_image_after_bec.put_data(self.core.mu_to_seconds(now_mu() - t0), i)
            self.light_image()             # exposure + imaging pulse begin at this cursor

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

        # atoms released, then light-only (30 ms later) and dark frames
        self.tweezer.off()
        self.pwoa_and_dark_img()

    @kernel
    def cleanup_scan_kernel(self):
        Base.cleanup_scan_kernel(self)
        self.core.break_realtime()
        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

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
            self.ry_405.off()
            self.ry_980.off()
            self.ry_405.ttl_shutter.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
