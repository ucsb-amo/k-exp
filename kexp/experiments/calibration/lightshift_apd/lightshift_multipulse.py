# Multi-pulse Ramsey light shift (being tested 2026-11-23; wiki: Calibrations).
# Fixed 30 us Ramsey gap; pulse_config 0 no light, 1: 1 x 5 us, 2: 1 x 20 us, 3: 8 x 2.5 us.
# phi = 2 pi f (T_on + K delta): f and the per-pulse edge offset delta. 504 shots, ~46 min.
# Analysis: python -m kexp.analysis.calibrations.lightshift_apd.multipulse APD_BEFORE LS APD_AFTER
# Uses t_raman_pi_pulse and frequency_raman_transition from ExptParams: update them first.
# From the session copy runs\lightshift_multipulse_1123.py (2026-11-23).
from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base, img_types, cameras
import numpy as np
from artiq.language import now_mu
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams


T_GAP = 30.e-6
# pulse_config:   0     1       2        3        (user 19:4x: option B, the 4 x 5 us config dropped)
K_LIST =         [0,    1,      1,       8]
TAU_LIST =       [0.,   5.e-6,  20.e-6,  2.5e-6]
G_LIST = [T_GAP if k == 0 else (T_GAP - k * tau) / (k + 1) for k, tau in zip(K_LIST, TAU_LIST)]

class lightshift_multipulse(EnvExperiment, Base):

    def prepare(self):
        p = ExptParams()
        Base.__init__(self,setup_camera=True,
                      camera_select=cameras.andor,
                      save_data=True,
                      imaging_type=img_types.ABSORPTION,
                      expt_params=p,
                      warmup_shots=3)

        for g in G_LIST:
            assert g > 1.e-6, "pulse spacing below 1 us"
        self.k_list = K_LIST
        self.tau_list = TAU_LIST
        self.g_list = G_LIST

        self.p.pulse_config = 0
        # xvar order (user 19:3x, after 96796 was stopped): amp_imaging innermost, so the amps are interleaved in
        # random order instead of run in three ~20 min blocks (96796 took all of amp 0.1 first). pulse_config stays
        # inside relative_phase, so the no-light reference is taken within ~1 min of every lit config.
        # The analysis finds the axes by name, so the order does not change it.
        self.xvar('relative_phase', np.linspace(0., 2.5*np.pi, 21))
        self.xvar('pulse_config', np.arange(len(K_LIST)))  # 0 = no-light reference
        self.xvar('amp_imaging', np.array([0.1, 0.2, 0.4]))

        self.p.t_ramsey = T_GAP
        # pi time and Raman resonance come from ExptParams (kexp/config/expt_params.py):
        # update t_raman_pi_pulse and frequency_raman_transition there FIRST (wiki: Calibrations)
        self.p.t_raman_pulse = self.p.t_raman_pi_pulse / 2

        self.p.amp_imaging = .2
        self.p.t_tweezer_hold = 15.e-3
        self.p.t_tof = 2.e-3
        self.p.t_mot_load = 1.
        self.p.N_repeats = 2

        self.finish_prepare(shuffle=True)

    @kernel
    def ramsey_gap(self):
        i = int(self.p.pulse_config)
        k = self.k_list[i]
        g = self.g_list[i]
        if k == 0:
            delay(g)
        else:
            tau = self.tau_list[i]
            for j in range(k):
                delay(g)
                self.imaging.on()
                delay(tau)
                self.imaging.off()
            delay(g)

    @kernel
    def scan_kernel(self):

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()
        delay(2.e-3)                   # the adopted 45 ms painting ramp-off (user 11-21)
        self.ramp_down_painting()
        delay(0.355)                   # plain hold, total post-evap hold 0.400 s (as the organizer's hold400 copies)
        self.prep_raman()
        delay(200.e-6)                 # slack for the multi-pulse gap

        self.raman.set(t_phase_origin_mu=now_mu())

        self.raman.pulse(self.p.t_raman_pulse)

        self.ramsey_gap()

        self.raman.set(relative_phase=self.p.relative_phase)
        self.raman.pulse(self.p.t_raman_pulse)

        self.ttl.raman_shutter.off()

        self.set_imaging_detuning(frequency_detuned = self.p.frequency_detuned_hf_f1m1)
        self.imaging.set_power(.2)

        delay(self.p.t_tweezer_hold)
        self.tweezer.off()

        delay(self.p.t_tof)

        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel(setup_slm=True)
        self.load_2D_mot(self.p.t_2D_mot_load_delay)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)

        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
