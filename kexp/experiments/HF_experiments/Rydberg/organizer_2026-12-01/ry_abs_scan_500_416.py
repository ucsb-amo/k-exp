"""Organizer 2026-12-03 (USER ~10:2x, after the 980 relock): short dense Andor scan for the Rydberg line.
USER: "I believe 980 EO from august will actually be wrong now, and the line should be around 419 MHz ... short dense
scan around 416-420 should reveal it." 980 EO 416-420 MHz in 0.1 MHz steps (40 points + no light + 405 only), 500 ms,
405 amp 0.095 (101654), 980 2.8 V; code identical to ry_abs_scan_500_418.py except the xvar and its default.
PRE-REGISTERED (before data): primary axis = EO setting (USER 12-02: wavemeter unreliable to ~50 MHz; it is used only
as the unlock detector, every run gated). A13 count (28 px box minus local floor), each shot / its run's EO median,
mean per EO over runs (SEM over runs). Dip flag: lowest EO point >= 5 robust units (1.4826 MAD of EO points outside
+-0.3 MHz) below their median AND >= 2 of its 4 nearest EO points (+-0.1, +-0.2 MHz) >= 2 units low. Looks after
runs 4, 8, 12. A flag is a search result, confirmed on new runs. Per-run results reported with the pool. Lines narrower
than the (unmeasured) laser scatter are not excluded.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras

AMP_405 = 0.095  # 101654 (A14): 405-only survival ~0.5 at a 500 ms pulse, after the 12-02 relock


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = AMP_405

        self.p.frequency_eo_980 = 418.0e6
        self.xvar('frequency_eo_980', np.concatenate(([-1., 0.], np.arange(416., 420., 0.1)*1.e6)))

        self.p.t_tweezer_hold = 500.e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 1
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        do_405 = self.p.frequency_eo_980 > -0.5
        do_980 = self.p.frequency_eo_980 > 0.5

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        if do_980:
            self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(squeeze=False, do_tweezer_evap_2=True)

        if do_405:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if do_980:
            self.ry_980.on()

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
