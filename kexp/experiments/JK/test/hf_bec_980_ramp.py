# HF tweezer BEC, then the 980 ramped 0 -> 2.5 V (intensity-PID setpoint) over 100 ms while the BEC is held,
# then the 980 and the tweezer switched off on the same timestamp, TOF, Andor absorption image.
# (Claude, 2026-12-10, user request.)
#
# BEC: Cooling.prepare_hf_tweezers(do_tweezer_evap_2=True), as in default_experiments/hf_tweezer_bec.py (there is no
# hf_tweezer_evap() in the code). The field ends at i_hf_raman (182 A) with the magnet PID on; image on |1,-1> at HF.
# 980: the setpoint is set to 0 V (with the shared PID-integrator clear, which also clears the 405 PID; the 405 is not
# used here) right before the switch goes on, so the beam comes on at zero setpoint and the ramp is the only way up.
# The 980 EO frequency is not set here: it stays where the RF source was left.
# End state: 980 switched off with the tweezer, setpoint back to 0 V (ry_980.off); cleanup_scan_kernel resets the
# coils and turns the lightsheet off. After any other exception no cleanup runs: the outer coil can be left at
# 182 A, the 980 on at up to 2.5 V setpoint -- the next run's init resets both.
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
import numpy as np


class hf_bec_980_ramp(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1,
                      mot_preload=True)

        self.p.do_980=1
        # self.xvar('do_980',[0,1])

        self.xvar('do_405_pulse',[0,1])
        self.p.do_405_pulse = 1
        self.p.v_pd_ry_405 = 0.40
        self.p.amp_dds_405 = 0.07
        self.p.frequency_eo_980 = 413.35e6
        # self.xvar('frequency_eo_980', 410.65e6 + 1e6*np.linspace(-7,7,30))
        self.p.t_405_pulse = 3.e-3
        # self.xvar('t_405_pulse', np.geomspace(0.2, 50., 8) * 1.e-3)


        self.p.v_ry_980_ramp_start = 0.
        self.p.v_ry_980_ramp_end = 2.0
        # self.xvar('v_ry_980_ramp_end', np.linspace(0., 2.5, 10))  
        self.p.t_ry_980_ramp = 50.e-3
        # self.xvar('t_ry_980_ramp', np.linspace(50., 1000., 5) * 1.e-3)
        self.p.n_ry_980_ramp_steps = 1000     # 100 us per step

        self.p.t_tof = 200.e-6                  # hf_tweezer_bec default

        self.p.beans = 5
        # self.xvar('beans', [0] * 5)
        # control: same timeline with the 980 at 0 V setpoint, interleaved
        # self.xvar('v_ry_980_ramp_end', [0., 2.5])
        # self.xvar('t_tof', np.linspace(0., 3000., 7) * 1.e-6)
        self.p.N_repeats = 5

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.sweep_to(self.p.frequency_eo_980)


        self.prepare_hf_tweezers(do_tweezer_evap_2=True, squeeze=False, do_paint_squeeze=True)
        
        # 980 on at the start setpoint (integrator cleared just before), then ramp while holding the BEC
        if self.p.do_980:
            self.ry_980.set_power(self.p.v_ry_980_ramp_start)
            self.ry_980.on(v_pd=self.p.v_ry_980_ramp_start)
            self.ry_980.ramp(t=self.p.t_ry_980_ramp,
                             v_start=self.p.v_ry_980_ramp_start,
                             v_end=self.p.v_ry_980_ramp_end,
                             n_steps=self.p.n_ry_980_ramp_steps,cubic_ramp=True)
        else:
            delay(self.p.t_ry_980_ramp)  # same timeline with the 980 off

        if self.p.do_405_pulse:          
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
            delay(self.p.t_405_pulse)
            self.ry_405.off()
        else:
            delay(self.p.t_405_pulse)  # same timeline with the 405 off

        # both off on the same timestamp: the 980 TTL does not advance the timeline, and tweezer.off()
        # cuts the light (AO1) as its first event
        
        self.tweezer.off()
        self.ry_980.off()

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
        self.end(expt_filepath, restart_monitor=False)
