# 405 intensity-PID set point stepped 0 -> 1.0 V and back to 0.40 V, no atoms, no camera (user 2026-12-21: 1 V is OK,
# check whether it rails). The 405 PD sits before the switch AOM, so the switch stays off and the shutter stays closed.
# Read the PD on the Siglent scope 192.168.1.113 (C2 = 405 PD, C4 = 405 set point) while this runs. No data saved.
# End state: 405 set point 0.40 V, switch off, shutter closed. Coils, tweezer, lightsheet never used.
from artiq.experiment import *
from artiq.language.core import delay, kernel, rpc
from kexp import Base, img_types
import time


class ry405_setpoint_steps(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      setup_camera=False,
                      save_data=False,
                      imaging_type=img_types.ABSORPTION)
        self.v_steps = [0., 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 0.7, 0.4]
        self.t_step = 8.
        self.finish_prepare(shuffle=False)

    @rpc
    def mark(self, v):
        print(f"[step] {time.strftime('%H:%M:%S')} {time.time():.2f} v_pd_ry_405 {v:.2f}", flush=True)

    @kernel
    def run(self):
        self.init_kernel(setup_awg=False,
                         setup_slm=False,
                         init_lightsheet=False,
                         init_shuttler=False)
        self.core.break_realtime()
        self.ry_405.off()
        self.ry_405.ttl_shutter.off()
        for v in self.v_steps:
            self.core.break_realtime()
            self.ry_405.set_power(v)
            self.core.wait_until_mu(now_mu())
            self.mark(v)
            self.core.break_realtime()
            delay(self.t_step)
            self.core.wait_until_mu(now_mu())

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
