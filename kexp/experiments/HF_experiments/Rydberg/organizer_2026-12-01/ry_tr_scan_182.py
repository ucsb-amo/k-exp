"""Organizer 2026-12-04: APD TIME-RESOLVED EO SCAN over the known 182 A lines, UNSHIFTED (= ry_tr_sw_scan.py, 102571-80,
reviewed, with every EO + 19.9 MHz: 0.1 MHz over A 419.1-420.2, B 421.7-422.7, C 424.1-425.1 + off-line points).
Rules as ry_tr_sw_scan.py (PLAN A24); off-line points inside the broad tail are not null controls (physicist 20:0x 12-03).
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
        self.xvar('frequency_eo_980', np.array([415.9, 417.9, 419.1, 419.2, 419.3, 419.4, 419.5, 419.6, 419.7, 419.8, 419.9, 420.0, 420.1, 420.2, 420.9, 421.7, 421.8, 421.9, 422.0, 422.1, 422.2, 422.3, 422.4, 422.5, 422.6, 422.7, 423.4, 424.1, 424.2, 424.3, 424.4, 424.5, 424.6, 424.7, 424.8, 424.9, 425.0, 425.1, 425.9])*1.e6)
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1200.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 1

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
