"""Organizer 2026-12-03 ~20:0x: FAR-RED imaging (as ry_tr_sw_cal_far.py). FULL REPEATED SCAN (USER original task: "full scan with double time resolution and all peaks, averaged the same way,
repeated until a human intervenes"). Continuous 980 EO 399.0-406.0 MHz at 0.1 MHz (lines A ~399.7, B ~402.1, C ~404.7
and the gaps) + off-line 390, 396 (73 EO, OUTER) x do_980 {0,1} (inner, adjacent); 405 on every shot, amp 0.10;
reads every 100 ms (11 reads, 0..1000 ms, hold 1.1 s, 10 us). 146 shots/run (~15 min), N_repeats 1, warmup 1.
Rules, looks and STOP rules: PLAN_NOW A25 (written before data).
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
        self.xvar('frequency_eo_980', np.array([390.0, 396.0, np.float64(399.0), np.float64(399.1), np.float64(399.2), np.float64(399.3), np.float64(399.4), np.float64(399.5), np.float64(399.6), np.float64(399.7), np.float64(399.8), np.float64(399.9), np.float64(400.0), np.float64(400.1), np.float64(400.2), np.float64(400.3), np.float64(400.4), np.float64(400.5), np.float64(400.6), np.float64(400.7), np.float64(400.8), np.float64(400.9), np.float64(401.0), np.float64(401.1), np.float64(401.2), np.float64(401.3), np.float64(401.4), np.float64(401.5), np.float64(401.6), np.float64(401.7), np.float64(401.8), np.float64(401.9), np.float64(402.0), np.float64(402.1), np.float64(402.2), np.float64(402.3), np.float64(402.4), np.float64(402.5), np.float64(402.6), np.float64(402.7), np.float64(402.8), np.float64(402.9), np.float64(403.0), np.float64(403.1), np.float64(403.2), np.float64(403.3), np.float64(403.4), np.float64(403.5), np.float64(403.6), np.float64(403.7), np.float64(403.8), np.float64(403.9), np.float64(404.0), np.float64(404.1), np.float64(404.2), np.float64(404.3), np.float64(404.4), np.float64(404.5), np.float64(404.6), np.float64(404.7), np.float64(404.8), np.float64(404.9), np.float64(405.0), np.float64(405.1), np.float64(405.2), np.float64(405.3), np.float64(405.4), np.float64(405.5), np.float64(405.6), np.float64(405.7), np.float64(405.8), np.float64(405.9), np.float64(406.0)])*1.e6)
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1100.e-3

        for key, val, tol in [("frequency_detuned_imaging_hf_far", -2019.5e6, 1.), ("amp_imaging_hf_far", 2.0, 1.e-9)]:
            if abs(getattr(self.p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(self.p, key)} differs from the in-file {val}")
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 11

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
