# 405-only calibration, second try: find the 405 switch amplitude (amp_dds_405) at which the in-trap dispersive cloud
# signal with the 405 on is HALF the signal without it, 980 off in every shot. For dispersive time-resolved Rydberg
# spectroscopy.
# User 2026-12-04 ~17:4x: the 405 photodiode is BEFORE the switch AOM; photodiode set point max 0.6 V now; DDS amp max
# 0.145; scan amp 0.04-0.09 at PD 0.6 V (see the user's absorption scan 103091: the cloud falls over 0.06-0.09).
# First try (dispersive_405_cal.py, run 103082) used PD 0.65 V and amps up to 0.17 - both beyond those limits; its
# ratio was flat (~0.6) above amp 0.08 and gave no usable calibration.
#
# Same sequence as dispersive_405_cal.py / 103076: BEC prep -> 3 ms -> t0 -> 405 on at t0 (amp > 0) -> dispersive images
# at t0 + 100 ... 500 ms -> 405 off, shutter closed -> tweezer off -> light-only frame 30 ms later, dark frame.
# amp 0 = no 405 (shutter stays closed, plain 3 ms wait). 7 settings x 12 repeats, shuffled.
# 980 power set point and EO (419.65 MHz) written every shot; the 980 is never switched on.
# Analysis rules (fixed before the run) are in cal405_figs.py in the session outputs folder (same rules as 103082).
#
# End state: in-sequence the 405 goes off and its shutter closes before the tweezer goes off; cleanup_scan_kernel
# repeats that (and the 980 off) after every shot, including after a caught RTIOUnderflow; run()'s except block does it
# on any other exception, with coils reset, tweezer and imaging off.
from artiq.experiment import *
from artiq.language import delay, now_mu, at_mu
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

N_IMAGES = 5              # dispersive images per shot, at 1..5 x T_IMAGE_SPACING after t0
T_IMAGE_SPACING = 100.e-3 # s
AMP_PCI = 0.21            # V, imaging PID set point
T_IMG = 5.e-6             # s, imaging pulse = Andor dispersive exposure
N_REPEATS = 12
AMPS_405 = [0., 0.04, 0.05, 0.06, 0.07, 0.08, 0.09]   # 0 = no 405

F_EO_980 = 419.65e6       # Hz
V_PD_RY_405 = 0.6         # V, the maximum now (user 2026-12-04)
V_PD_RY_980 = 2.8         # V

AMP_405_MAX = 0.145       # user 2026-12-04
V_PD_405_MAX = 0.6        # user 2026-12-04


class dispersive_405_cal2(EnvExperiment, Base):

    def prepare(self):
        if max(AMPS_405) > AMP_405_MAX or V_PD_RY_405 > V_PD_405_MAX:
            raise ValueError("405 setting above its limit (amp 0.145, PD 0.6 V)")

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
        self.p.v_pd_ry_405 = V_PD_RY_405
        self.p.v_pd_ry_980 = V_PD_RY_980

        self.p.amp_dds_405 = 0.
        self.xvar('amp_dds_405', AMPS_405)
        self.p.N_repeats = N_REPEATS

        self.data.t_image_after_bec = self.data.add_data_container(N_IMAGES)

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        do_405 = self.p.amp_dds_405 > 0.001

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.imaging.set_power(self.p.amp_pci)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers()

        if do_405:
            self.ry_405.reboot()           # 405 shutter open + 3 ms
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
        else:
            delay(3.e-3)
        t0 = now_mu()                      # reference: 405 on (or would be)
        if do_405:
            self.ry_405.on()

        for i in range(self.p.N_pwa_per_shot):
            at_mu(t0 + self.core.seconds_to_mu((i + 1) * self.p.t_image_spacing))
            self.data.t_image_after_bec.put_data(self.core.mu_to_seconds(now_mu() - t0), i)
            self.light_image()             # exposure + imaging pulse begin at this cursor

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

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
