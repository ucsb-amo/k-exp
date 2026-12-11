"""Organizer 2026-12-03 14:2x: 2 x 2 (x 980 power) test at FIXED 980 EO 402 MHz (the minimum of the wide test 102545-48, on/off 0.34),
repeating the EO 418 test there (physicist 15:2x: the interaction at 418 was -2.8 SE only). Physicist gate: decide "980 light alone" vs "needs the 405" before the wide EO scan.
xvar do_405_pulse {0,1} x do_980_pulse {0,1} x v_pd_ry_980 {1.4, 2.8} V, N_repeats 5 (40 shots, shuffled); EO swept to
402 MHz on every shot; 405 amp 0.10, 500 ms; otherwise the switch template kernel. Labelled: chosen after seeing the effect.
PRE-REGISTERED (before data), A13 count, each shot / median of the run's (405 off, 980 off) shots:
- 980-alone effect: (980 on, 405 off) / (none) differs from 1 at >= 3 SE (SE from shot scatter), per power and pooled.
- Interaction: (405+980)/(405 only) vs (980 only)/(none); the difference at >= 3 SE = the loss needs both beams.
- Power: ratios at 1.4 vs 2.8 V reported; a heating/light-shift effect scales with power.
Only a lock-verified run is used; no shot excluded.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = 0.1
        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.xvar('do_405_pulse', [0, 1])
        self.xvar('do_980_pulse', [0, 1])

        self.p.frequency_eo_980 = 402.e6

        self.p.t_tweezer_hold = 500e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8
        self.xvar('v_pd_ry_980', [1.4, 2.8])

        self.p.N_repeats = 5
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(squeeze=False, do_tweezer_evap_2=True)

        if self.p.do_405_pulse == 1:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if self.p.do_980_pulse == 1:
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
