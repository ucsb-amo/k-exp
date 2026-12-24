"""Organizer 2026-12-03 ~20:2x: 176.4 A Rydberg absorption spectrum (USER 20:1x: "if the APD signal does fall and not recover,
start taking 176.4A absorption data as has been done before, though check the APD every hour and restart this run if it
has recovered"). Sequence and settings = JK/Rydberg/hf_tweezer_rydberg_spectrum.py (the Nov 176.4 A protocol, runs 94151+):
176.4 A with the outer-coil PID, imaging detuning -544.01 MHz, 405 amp 0.06 / PD 0.45 V, 980 PD 1.0 V, 300 ms hold,
t_tof 1.325 ms, Andor absorption, warmup 3. Changes: EO chunk 434-440 MHz at 0.1 MHz as the OUTER xvar with the
980 switch INNER (on/off adjacent); N_repeats 1. USER 12-04 11:2x: the ~20 MHz shift is gone (182 A monomer ~419.6 MHz again); chunks 428-434 and 434-440 cover the Nov 176.4 A monomer (431.94, now ~432.2) and the +2.5/+5 MHz lines (~434.7, ~437.2). Earlier windows: Nov 176.4 A monomer 431.94 MHz, and
431.94 - 19.6 = 412.3 MHz if the -19.6 MHz shift seen at 182 A today (399.69 vs Nov 419.32) applies here too.
PRE-REGISTERED (before data): A13 count (28 px box minus local floor, BOX.json; the box is checked on this run's mean OD
first, since the field and imaging changed), each shot / median of the run's 980-off shots; per EO 980-on/off mean over
runs; line rule = the switch-scan rule (5 robust units, 2 of 4 neighbours at 2 units); looks after each full pass of the
4 chunks. Lock-gated; exclusions only unlock / non-finite, counted.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
from kexp.calibrations.imaging import high_field_imaging_detuning
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2, tweezer_vpd2_to_vpd1, tweezer_vpd2_to_vpd1_squeezer


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=3)

        self.p.i_hf_raman = 176.4
        self.p.frequency_detuned_hf_f1m1 = -544010000.0

        self.p.t_tof = 0.001325
        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.amp_dds_405 = 0.06
        self.p.compress = 0
        # self.p.frequency_eo_980 = 437100000.0
        self.p.t_tweezer_hold = 0.3
        self.p.hf_imaging_detuning = -568.e6
        self.p.v_pd_ry_405 = 0.45
        self.p.v_pd_ry_980 = 1.0

        # self.xvar('frequency_eo_980', np.round(np.arange(423.5, 450.75, 0.1), 1) * 1.e6)
        self.p.frequency_eo_980 = 437e6
        # EO OUTER, 980 switch INNER: each EO point's on/off pair is adjacent in time
        self.xvar('frequency_eo_980', np.round(np.arange(434, 440, 0.1), 1) * 1.e6)
        self.xvar('do_980_pulse', [0, 1])

        self.p.N_repeats = 1
        self.finish_prepare(shuffle='axis')

    @kernel
    def scan_kernel(self):
        
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        if self.p.compress:
            self.p.t_tof = 450.e-6
        # if self.p.do_980_pulse == 1:
        self.ry_980.sweep_to(self.p.frequency_eo_980)

        # self.ry_980.set_power(9.9)

        # if self.p.compress:
        #     self.prepare_hf_tweezers(squeeze=True)
        # else:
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
