"""Organizer 2026-12-03 ~17:2x: APD calibration 3 - HALF the imaging dose, so the readout loss is clearly the slowest
(USER 12-02 rule, restated 17:2x with the 73849/73850 screenshots: readout loss slowest, then 405, then Rydberg).
102557 (6 reads, 200 ms, 10 us): readout 0.84 +/- 0.13 /s, 405 adds 0.88 +/- 0.16 (equal within errors: the rule is not
clearly met). Same as ry_tr_sw_cal.py except t_imaging_pulse 5 us (half dose per read, same 6 reads every 200 ms, 0..1000 ms)
and EO {390, 399.75, 402.3, 404.7} (line C 404.7 exploratory, one Andor fine run). N_repeats 6 (96 shots), warmup 5.
PRE-REGISTERED (before data): rules of ry_tr_sw_cal.py; plus the USER hierarchy is "clearly met" if
gamma_405 - gamma_read >= 2 sigma (combined) AND each line's Ry extra rate > gamma_405 at >= 3 sigma. Per-read SNR
(first-read signal / per-shot scatter) reported against 102557 (10 us). If the hierarchy is clearly met, the EO scan uses
this read scheme; if not, report and propose (lower imaging power, or 405 amp 0.12 with an Andor recheck).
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
        self.xvar('frequency_eo_980', np.array([390., 399.75, 402.3, 404.7])*1.e6)
        self.xvar('do_405_pulse', [0, 1])
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1200.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 5.e-6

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
