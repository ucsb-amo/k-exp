# Light shift <-> integrated APD calibration, step 2 (wiki: Calibrations).
# Ramsey light shift on the HF BEC: a 5 us imaging pulse in the 5 us gap, imaging amps 0.1/0.2/0.4,
# second-pulse phase 0 -> 2.5 pi (21), light on/off reference in the same run; 252 shots, ~20 min.
# Uses t_raman_pi_pulse and frequency_raman_transition from ExptParams: update them first.
# From the session copy runs\lightshift_vs_amp_1123.py (run 96789, 2026-11-23).
from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base, img_types, cameras
import numpy as np
from artiq.language import now_mu
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams


class lightshift_vs_amp(EnvExperiment, Base):

    def prepare(self):
        p = ExptParams()
        Base.__init__(self,setup_camera=True,
                      camera_select=cameras.andor,
                      save_data=True,
                      imaging_type=img_types.ABSORPTION,
                      expt_params=p,
                      warmup_shots=3)

        self.p.with_imaging = 1
        self.xvar('amp_imaging', np.array([0.1, 0.2, 0.4]))
        self.xvar('relative_phase', np.linspace(0., 2.5*np.pi, 21))
        self.xvar('with_imaging', np.array([0, 1]))  # measured no-light reference in the same run (inner axis)

        self.p.t_ramsey = 5.e-6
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
    def scan_kernel(self):

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()
        delay(2.e-3)                   # the adopted 45 ms painting ramp-off (user 11-21)
        self.ramp_down_painting()
        delay(0.355)                   # plain hold, total post-evap hold 0.400 s (as the organizer's hold400 copies)
        self.prep_raman()

        self.raman.set(t_phase_origin_mu=now_mu())

        self.raman.pulse(self.p.t_raman_pulse)

        if self.p.with_imaging:
            self.imaging.on()
            delay(self.p.t_ramsey)
            self.imaging.off()
        else:
            delay(self.p.t_ramsey)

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
