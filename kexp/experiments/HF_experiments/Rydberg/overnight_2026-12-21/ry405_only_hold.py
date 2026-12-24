# 405-only loss vs hold time at 182 A (user request 2026-12-21): the BEC is held in the tweezer with the 405 on,
# 980 never switched on; TOF, Andor absorption image. From JK/test/hf_bec_980_ramp.py (runs 104504-104535).
#
# amp_dds_405 = 0 is the no-405 reference: same timeline, shutter stays closed, switch AO stays off (it gives the
# trap's own loss, which the 405 rate must be corrected for).
# Limits (user 2026-12-04): v_pd_ry_405 <= 0.6 V, amp_dds_405 <= 0.145.
# End state: 405 switch off and shutter closed after the hold; tweezer off before TOF; cleanup_scan_kernel resets the
# coils and turns the lightsheet off. Any other exception: cleanup_abort_kernel (coils, 1064, MOT preload off).
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np


class ry405_only_hold(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        self.p.v_pd_ry_405 = 0.40               # as in 104526-104576
        self.p.amp_dds_405 = 0.07
        self.xvar('amp_dds_405', [0., 0.07, 0.145])

        self.p.t_405_pulse = 1.
        self.xvar('t_405_pulse', [5.e-3, 0.1, 0.25, 0.5, 1.0, 1.5])

        self.p.t_tof = 200.e-6
        self.p.N_repeats = 3

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_405.set_power(self.p.v_pd_ry_405)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True, squeeze=False, do_paint_squeeze=True)

        if self.p.amp_dds_405 > 0.:
            self.ry_405.reboot()                # shutter open, 3 ms
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
            delay(self.p.t_405_pulse)
            self.ry_405.off()
            self.ry_405.ttl_shutter.off()
        else:
            delay(3.e-3)
            delay(self.p.t_405_pulse)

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
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
