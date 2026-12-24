"""Organizer 2026-12-04 ~11:3x: APD time-resolved calibration at the KNOWN 182 A lines, unshifted (USER 12-04: the ~20 MHz
shift is gone, monomer ~419.6 MHz; "use the previous features to plan the future science"). = ry_tr_sw_cal.py (102557,
reviewed) with EO {410.0 (off-line), 419.6 (monomer A), 422.0 (B), 424.6 (C)} MHz = the 12-03 shifted positions
(390 / 399.7 / 402.1 / 404.7) + 19.9 MHz; 405 amp 0.10, 6 reads @200 ms, 10 us, midpoint; N_repeats 6 (96 shots), warmup 5.
PRE-REGISTERED: the rules of ry_tr_sw_cal.py (readout, 405, Ry rates; Ry per line >= 3 sigma and > gamma_405; 1000 ms
and 400 ms reads reported); the signal (first read - no-atom read) is reported first, and the run is read only if it is
>= 0.07 V (the 12-03 APD atom-signal drop).
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel, now_mu
from kexp import Base, img_types, cameras

class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,save_data=True,
                      camera_select=cameras.apd,
                      imaging_type=img_types.DISPERSIVE,
                      warmup_shots=5)

        self.p.t_tof = 1700.e-6

        self.p.amp_dds_405 = 0.10
        self.p.compress = 0

        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.frequency_eo_980 = 399.75e6
        self.xvar('frequency_eo_980', np.array([410.0, 419.6, 422.0, 424.6])*1.e6)
        self.xvar('do_405_pulse', [0, 1])
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1200.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 6

        self.data.apd = self.data.add_data_container(self.p.N_pulses, float)
        self.data.t_pulse = self.data.add_data_container(self.p.N_pulses, float)
        self.data.apd_no_atoms = self.data.add_data_container(1, float)

        self.finish_prepare(shuffle='axis')

    @kernel
    def scan_kernel(self):

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()

        if self.p.do_405_pulse == 1:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if self.p.do_980_pulse == 1:
            self.ry_980.on()

        T = self.p.t_tweezer_hold
        dt = T / self.p.N_pulses

        self.ttl.pd_scope_trig3.pulse(1.e-6)

        t = 0.
        t0 = now_mu()

        for i in range(self.p.N_pulses):
            t = (now_mu() - t0)*1.e-9
            self.integrated_imaging_pulse(self.data.apd, t=self.p.t_imaging_pulse, idx=i)
            delay(4e-6)
            self.data.t_pulse.put_data(t, i=i)
            delay(dt)

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

        self.tweezer.off()
        self.outer_coil.off()

        delay(10.e-3)
        self.integrated_imaging_pulse(self.data.apd_no_atoms, t=self.p.t_imaging_pulse)

        delay(10.e-3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
