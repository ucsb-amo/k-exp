"""Organizer 2026-12-03 ~19:5x: FAR-RED APD calibration at the confirmed lines (USER original task: "then try the far-red
imaging detuning, recalibrating if needed"). = ry_tr_sw_cal.py (102557, midpoint) with the far-read imaging of
ry_tr_cal_far.py (12-01): set_power(amp_imaging_hf_far 2.0 V), step_detuning(frequency_detuned_imaging_hf_far
-2019.5 MHz, 1 ms) at the shot start, both checked in prepare. EO {390 (off-line), 399.7 (line A peak), 402.1 (line B
peak)} MHz (peaks from the midpoint APD scan, look 6) x 405 {0,1} x 980 {0,1}; 405 amp 0.10; reads 0..1000 ms (6 x 200 ms,
10 us); N_repeats 8 (96 shots); warmup 1 (back-to-back after the midpoint scan).
PRE-REGISTERED (before data): the rules of ry_tr_sw_cal.py (gamma_read, gamma_405, Ry extra per line >= 3 sigma and >
gamma_405; 1000 ms read diff reported); plus (12-01 far rule) none or 405-only at 1000 ms > 0.85 -> later far-red runs
read out to 2 s. COMPARISON with the midpoint (102557): per-read SNR (first-read signal / per-shot scatter), the baseline
and 405 rates, and the line contrast at 400 ms; the scheme with the larger line contrast/SNR at the USER ordering is
used for the full repeated scan. Exclusions only rail/NaN/unlock, counted.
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
                      warmup_shots=1)

        self.p.t_tof = 1700.e-6

        self.p.amp_dds_405 = 0.10
        self.p.compress = 0

        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.frequency_eo_980 = 399.75e6
        self.xvar('frequency_eo_980', np.array([390., 399.7, 402.1])*1.e6)
        self.xvar('do_405_pulse', [0, 1])
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1200.e-3

        for key, val, tol in [("frequency_detuned_imaging_hf_far", -2019.5e6, 1.), ("amp_imaging_hf_far", 2.0, 1.e-9)]:
            if abs(getattr(self.p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(self.p, key)} differs from the in-file {val}")
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 8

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

        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)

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
