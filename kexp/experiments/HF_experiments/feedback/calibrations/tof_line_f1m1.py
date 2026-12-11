"""PARKED, NEVER RUN (user 2026-11-27: no read at a varied frequency -- lensing makes the centre hard to determine; use a
loss metric with a fixed read instead: insitu_line_loss_far_F1M1_RR_CONTROL.py and its line run). Do not queue.

Free-space |1,-1> imaging line centre at 182 A: the TOF-loop shot with only the imaging detuning scanned (2026-11-27).

Purpose: calibrate ExptParams.frequency_detuned_hf_f1m1 (-568 MHz, no run id on the line) in the condition where it is
used: absorption imaging on the Andor after a 2.5 ms time of flight. The in-trap far-read centres (98083 -581.9 +/- 5.1,
a label; 98349 deepest cell -574) are a different quantity (tweezer light on) and are not this calibration.

Per shot (identical to tools/auto_tof.py except the read detuning and the warm-ups):
  set_imaging_detuning(frequency_detuned_probe_tof); prepare_hf_tweezers(); 100 ms hold; tweezer off; 2.5 ms TOF;
  abs_image() (atoms, light-only, dark). No Raman, no in-situ light, no SLM, no field change, normal Andor settings
  (camera_id defaults; this file sets no camera parameter).
Scan: frequency_detuned_probe_tof = -604 .. -532 MHz in 2 MHz steps (37 values) x 3 repeats, shuffled; 5 warm-ups.
Reader: analysis/imaging_lines/read_tof_line.py (pre-registered in DESIGN.md amendment F3). No calibrates() declaration:
the run file is read once, in an organizer-named window, never at end(); a write-back is done by hand after the reader
accepts and the physics gate passes.
"""

import numpy as np
from artiq.experiment import *
from kexp import Base, img_types, cameras

RUN_NAME = "TOF_LINE_F1M1"
GRID_MHZ = np.arange(-604., -532. + 1.e-9, 2.)      # 37 read detunings, imaging set-point axis
N_REPEATS = 3
WARMUPS = 5
T_TOF = 2.5e-3                                       # as the TOF loop
T_HOLD = 100.e-3                                     # as the TOF loop
T_MOT_LOAD = 1.0                                     # as the TOF loop


class tof_line_f1m1(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=WARMUPS)

        self.p.t_mot_load = T_MOT_LOAD
        self.p.t_tweezer_hold = T_HOLD
        self.p.t_tof = T_TOF

        self.p.frequency_detuned_probe_tof = float(self.p.frequency_detuned_hf_f1m1)
        self.xvar('frequency_detuned_probe_tof', GRID_MHZ * 1.e6)
        self.p.N_repeats = N_REPEATS

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_probe_tof)

        self.prepare_hf_tweezers()
        delay(self.p.t_tweezer_hold)
        self.tweezer.off()

        delay(self.p.t_tof)

        self.ttl.pd_scope_trig3.pulse(1.e-6)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
