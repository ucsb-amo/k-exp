# Light shift <-> integrated APD calibration, steps 1 and 3 (wiki: Calibrations).
# Integrated APD signal rate (v_light - v_dark)/t vs imaging amp, no atoms, APD stage in.
# amps 0.1/0.2/0.4 (the light-shift amps) x windows 50/100/150 us x 40 = 360 shots, ~4 min.
# From the session copy runs\apd_bracket_mp_1123.py (2026-11-23; runs 96795 ...).
from artiq.experiment import *
from artiq.experiment import delay
from artiq.language import TFloat
from kexp import Base, cameras, img_types
import numpy as np
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams

class apd_v_per_t_vs_amp(EnvExperiment, Base):

    def prepare(self):
        p = ExptParams()
        Base.__init__(self,camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=p,
                      warmup_shots=3)

        # (v_light - v_dark) / t_img_pulse vs the imaging PID set point; no atoms.
        self.xvar('amp_imaging',np.array([0.1, 0.2, 0.4]))  # the light-shift amps
        self.p.amp_imaging = 0.25

        self.xvar('t_img_pulse',np.array([50.e-6,100.e-6,150.e-6]))
        self.p.t_img_pulse = 100.e-6

        # amp_imaging steps between shots are large (and shuffled), so the PID
        # integrator is cleared on each set_power and given room to re-acquire.
        self.p.t_pid_settle = 20.e-3

        self.p.N_repeats = 40

        self.data.v_light = self.data.add_data_container(1)
        self.data.v_dark = self.data.add_data_container(1)
        self.data.v_signal = self.data.add_data_container(1)
        self.data.v_per_t = self.data.add_data_container(1)

        self.finish_prepare(shuffle=True)

    @kernel
    def measure_v_signal(self, t) -> TFloat:
        """One light/dark pair at imaging pulse length t. Returns v_light - v_dark."""
        v_light = self.imaging.measure_integrated_v(t)
        v_dark = self.imaging.measure_integrated_v(t, dark=True)

        self.data.v_light.put_data(v_light)
        self.data.v_dark.put_data(v_dark)

        return v_light - v_dark

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging, reset_pid=True)
        delay(self.p.t_pid_settle)

        t = self.p.t_img_pulse
        v_signal = self.measure_v_signal(t)

        self.data.v_signal.put_data(v_signal)
        self.data.v_per_t.put_data(v_signal / t)

    @kernel
    def run(self):
        self.init_kernel(setup_awg=False, setup_slm=False)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
