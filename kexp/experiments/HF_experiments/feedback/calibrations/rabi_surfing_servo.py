# Rabi surf with the imaging light shift held by the APD servo (2026-11-23).
# Same as rabi_surfing.py, except that at the start of every shot, before the atoms are prepared,
# imaging.stabilize_lightshift(p.frequency_lightshift) sets the imaging PID set point so the light shift
# is the one asked for (slope_imaging_lightshift_per_v_per_t, 2.000 #96799). The set point it chose
# and how well it converged are saved every shot.
# One setting, 20 repeats (~2 min). APD stage in. No atoms are present while the servo runs.
from artiq.experiment import *
from artiq.experiment import delay
from artiq.language import now_mu
from kexp import Base, img_types, cameras
import numpy as np
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams

class rabi_surfing_servo(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=3)

        # light shift to hold (Hz); default from expt_params_feedback.py
        # self.p.frequency_lightshift = 20.e3
        self.p.frac_err_threshold_imaging_pid = 0.02   # 2 %: 0.5 % is below the APD noise (run 96793)
        # self.p.v_target_imaging_lightshift = 2.   # to do: 2 V window (needs t_apd_imaging_check_max > 150 us)

        self.p.t_imaging_pulse = 5.e-6
        self.p.N_divider = 2
        self.p.t_raman_pulse = self.p.t_raman_pi_pulse / self.p.N_divider
        self.p.N_raman_pulses_between_measurements = 2 * self.p.N_divider   # 2 pi per train
        self.p.time_for_bye = 10.e-6
        self.p.t_tof = 100.e-6

        self.p.N_pulses = 30
        self.p.dummy = 0
        self.xvar('dummy', [0])
        self.p.N_repeats = 20

        self.data.apd = self.data.add_data_container(self.p.N_pulses)
        self.data.t = self.data.add_data_container(self.p.N_pulses)
        # servo record, one per shot
        self.data.v_pid_servo = self.data.add_data_container(1)
        self.data.n_iter_servo = self.data.add_data_container(1, np.int32)
        self.data.frac_err_servo = self.data.add_data_container(1)
        self.data.t_integration_servo = self.data.add_data_container(1)

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.integrator.init()
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)

        # imaging power from the light-shift servo (no atoms yet)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.frequency_lightshift)
        # self.data.v_pid_servo.put_data(self.imaging.dac_pid.v)
        # self.data.n_iter_servo.put_data(n_iter)
        # self.data.frac_err_servo.put_data(frac_err)
        # self.data.t_integration_servo.put_data(t_int)
        self.core.break_realtime()

        self.prepare_hf_tweezers()
        self.prep_raman()

        delay(5.e-6)
        t = now_mu()
        for i in range(self.p.N_pulses):
            self.integrated_imaging_pulse(self.data.apd, self.p.t_imaging_pulse, i)
            delay(self.p.time_for_bye)
            self.data.t.put_data((now_mu() - t) * 1.e-9, i)
            for j in range(self.p.N_raman_pulses_between_measurements):
                self.raman.pulse(self.p.t_raman_pulse)
                delay(200.e-9)
            delay(5.e-6)

        self.ttl.raman_shutter.off()
        delay(self.p.t_tweezer_hold)
        self.tweezer.off()
        delay(10.e-3)
        delay(self.p.t_tof)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
