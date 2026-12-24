"""Organizer 2026-12-03 ~17:1x: APD calibration 2 - faster reads for the time-resolved EO scan (USER plan, 16:5x).
Same as ry_tr_sw_cal.py (102557: gamma_read 0.84 +/- 0.13, 405 adds 0.88 +/- 0.16, line A Ry adds 6.0 +/- 1.1 /s, line B
2.2 +/- 0.3 /s; line A reaches the floor by 400 ms) except: N_pulses 11 with t_tweezer_hold 1.1 s -> reads every 100 ms
(0..1000 ms), and t_imaging_pulse 5 us (half) so the read dose per unit time is unchanged; EO {390, 399.75, 402.3, 404.7}
(adds line C, Andor fine 102552: 404.6-404.8); N_repeats 6 (96 shots; errors ~15 % larger than at 8). Warmup 5 (camera/stage change after Andor runs). Line C exploratory (one Andor run).
PRE-REGISTERED (before data): same rules as ry_tr_sw_cal.py, plus ACCEPT this read scheme for the scan if (a) the user's
condition gamma_405 >= gamma_read still holds and (b) the per-shot scatter of the normalized first read (all arms) is
<= 0.20. Otherwise the scan uses the 102557 scheme (6 reads, 200 ms, 10 us).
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

        self.p.t_tweezer_hold = 1100.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 5.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 11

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
