# Overnight wide 980 EO spectrum, EVEN grid: 395.0, 395.2, ..., 433.0 MHz (191 points), absorption on the Andor.
# Copy of JK/test/hf_bec_980_ramp.py (user's tight-980 sequence, 2026-12-10) with the user's overnight settings
# (Claude, 2026-12-10 19:0x, user request): 405 switch DDS 130 MHz (dds_id default), amp 0.07, 405 PID setpoint 0.40 V,
# 980 ramp 0 -> 2.0 V (cubic, 50 ms) after the BEC, 405 pulse 5 ms (user changed 3 -> 5 ms at 19:0x), 182 A with
# the magnet PID on (prepare_hf_tweezers ends at i_hf_raman). The odd grid (395.1 ... 432.9) is the sister file
# ry980_wide_odd.py; the two alternate all night. EO frequencies are built from integers (units of 100 kHz) so every
# point sits exactly on the 0.1 MHz grid.
# End state: as hf_bec_980_ramp -- 980 and tweezer switched off on the same timestamp before TOF; cleanup_scan_kernel
# resets the coils, lightsheet off; post_scan sweeps the 980 EO back to its default (417 MHz). Any other exception:
# cleanup_abort_kernel (coils, 1064, MOT preload off) -- it does not switch the 980 TTL off: an error inside the
# ramp/pulse leaves the 980 on at <= 2.0 V setpoint until the next run's init.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np


class ry980_wide_even(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        self.p.do_980 = 1
        self.p.do_405_pulse = 1
        self.p.v_pd_ry_405 = 0.40
        self.p.amp_dds_405 = 0.07
        self.p.frequency_eo_980 = 410.e6
        # EVEN grid: 3950, 3952, ..., 4330 x 100 kHz = 395.0 ... 433.0 MHz
        self.xvar('frequency_eo_980', np.arange(3950, 4331, 2) * 1.e5)
        self.p.t_405_pulse = 5.e-3

        self.p.v_ry_980_ramp_start = 0.
        self.p.v_ry_980_ramp_end = 2.0
        self.p.t_ry_980_ramp = 50.e-3
        self.p.n_ry_980_ramp_steps = 1000     # 50 us per step

        self.p.t_tof = 200.e-6                  # hf_tweezer_bec default

        self.p.N_repeats = 1

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True, squeeze=False, do_paint_squeeze=True)

        # 980 on at the start setpoint (integrator cleared just before), then ramp while holding the BEC
        if self.p.do_980:
            self.ry_980.set_power(self.p.v_ry_980_ramp_start)
            self.ry_980.on(v_pd=self.p.v_ry_980_ramp_start)
            self.ry_980.ramp(t=self.p.t_ry_980_ramp,
                             v_start=self.p.v_ry_980_ramp_start,
                             v_end=self.p.v_ry_980_ramp_end,
                             n_steps=self.p.n_ry_980_ramp_steps, cubic_ramp=True)
        else:
            delay(self.p.t_ry_980_ramp)

        if self.p.do_405_pulse:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
            delay(self.p.t_405_pulse)
            self.ry_405.off()
        else:
            delay(self.p.t_405_pulse)

        # both off on the same timestamp
        self.tweezer.off()
        self.ry_980.off()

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
