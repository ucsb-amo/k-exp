"""Organizer 2026-12-02: DOES THE 980 DO ANYTHING? Controls-heavy absorption test (else identical to ry_abs_scan_a145.py). Rule (set before data): pooled 405+980 shots (4 EO values) vs 405-only, 8 shots per arm; a difference >= 3 SE = "980 effect seen"; else "not resolved". No light reported too.

User 12-01 ~23:30: "find the loss signal first, try the andor camera first for some long pulse times, make sure 405
loss is around 60% survival at around 600ms, 980 max power, look for the loss signal".
Copy of ry_andor_405cal.py (itself hf_bec_rydberg_scan.py). Changes:
- xvar 'frequency_eo_980' = [-1 (no light), 0 (405 only)] + arange(415, 425, 0.1) MHz: 100 EO points + 2 controls.
- 405 amp AMP_405 (from the Andor 405 calibration, survival ~0.6 at 600 ms); 980 on at v_pd 2.8 V (max).
- N_repeats 1 per run, warmup_shots 1 (back-to-back runs).
PRE-REGISTERED: N per shot = binned clipped OD in the fixed box frozen by the calibration run (andor_n.py, BOX.json).
Dip flag: the EO point of lowest N sits >= 5 robust-scatter units (1.4826 MAD of the other EO points, excluding
+-0.3 MHz) below their median AND >= 2 of its 4 nearest neighbours are each >= 2 units below. Looks after each run
from run 3 on; a flag is a search result, confirmed on new runs (+-0.6 MHz, with controls).
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras

AMP_405 = 0.145  # 101572: highest allowed amp; survival 0.73 (60 px box), not 0.6 (not bracketed; user asked)


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = AMP_405

        self.p.frequency_eo_980 = 418.7e6
        self.xvar('frequency_eo_980', [-1., 0., 418.0e6, 422.7e6, 428.1e6, 440.0e6])

        self.p.t_tweezer_hold = 600.e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 8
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
