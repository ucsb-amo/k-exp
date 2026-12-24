"""Organizer 2026-12-03 ~18:1x: APD TIME-RESOLVED EO SCAN over the confirmed loss lines (USER 16:5x plan, adapted 12-01 plan;
the 73863-73887 analogue). Read scheme = 102557 (6 reads every 200 ms, 10 us, midpoint 0.25), 405 amp 0.10, 405 EO 458.8,
182 A with PID, 980 PD 2.8 V. xvar frequency_eo_980 (39 values, OUTER: 0.1 MHz over line A 399.2-400.3, B 401.8-402.8,
C 404.2-405.2 (C exploratory), off-line 396, 398, 401, 403.5, 406) x xvar do_980_pulse {0,1} (inner: on/off adjacent);
405 on in every shot. 78 shots/run (~10 min), N_repeats 1, warmup 5. Repeated runs (like Aug 73863-73887).
Calibrations behind it: 102557, 102560, 102561 (readout baseline ~0.8/s, mostly trap/background, not read dose; 405 adds
~0.7-0.9/s, NOT clearly faster than the baseline: USER asked whether the 405 amp may be raised; this scan runs at 0.10).
PRE-REGISTERED (before data; ry_gamma.py: 0 = mean no-atom read, 1 = mean first read over all shots of the runs pooled):
per EO, repeat-averaged trace over runs; gamma(on @ EO) - gamma(off, pooled over all EO) = Ry extra rate.
A LINE at an EO point: Ry extra >= 3 sigma AND the 400 ms read (off minus on) >= 3 x combined SEM (400 ms, not 1000 ms:
the 1000 ms test of the cal rule was hit by the floor). Looks after runs 3, 6, 10. Only lock-verified runs pooled;
exclusions only for a rail (|V| >= 10.2), a NaN read or an unlock print, counted. Rates are APD-signal decay rates.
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
        self.xvar('frequency_eo_980', np.array([396.0, 398.0, 399.2, 399.3, 399.4, 399.5, 399.6, 399.7, 399.8, 399.9, 400.0, 400.1, 400.2, 400.3, 401.0, 401.8, 401.9, 402.0, 402.1, 402.2, 402.3, 402.4, 402.5, 402.6, 402.7, 402.8, 403.5, 404.2, 404.3, 404.4, 404.5, 404.6, 404.7, 404.8, 404.9, 405.0, 405.1, 405.2, 406.0])*1.e6)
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
