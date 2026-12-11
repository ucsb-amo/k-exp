"""Organizer 2026-12-04 ~14:1x: APD SIGNAL vs ATOM NUMBER, part 1 (APD). USER: "run a sequence to check the signal as a function
of atom number by holding the atoms for a long enough time to look for losses piling up. do that scan also on the andor and
look at how the apd signal depends on the atom number. ultimately we need to know the apd sees atoms go away."
Sequence = the Rydberg APD runs (ry_tr_sw_cal.py: prepare_hf_tweezers() defaults, 182 A with the field PID, midpoint
dispersive imaging amp 0.25, 10 us read) with NO 405 and NO 980, and ONE read per shot at the END of the hold, so the drop
with hold is trap loss only (no read-induced loss). xvar t_tweezer_hold {0.02, 0.25, 0.5, 1, 2, 3, 4, 6} s, N_repeats 6
(48 shots), warmup 5. After the read: tweezer off, coil off, 10 ms, no-atom read (zero). Part 2 = ry_abs_vs_hold.py
(identical sequence and holds, Andor absorption at the end).
PRE-REGISTERED (before data): signal per shot = read - no-atom read; mean per hold +/- SEM. Compared with the Andor count at
the same holds: PASS ("the APD sees atoms go away") if the APD signal falls with the Andor count, a straight line through
the hold means S = a + b*N has b > 0 at >= 3 sigma and the intercept a is within 2 sigma of 0 (or reported if not), and the
two 1/e hold times agree within 2 sigma. All shots used; exclusions only for a rail (|V| >= 10.2) or a NaN read, counted.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras

class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,save_data=True,
                      camera_select=cameras.apd,
                      imaging_type=img_types.DISPERSIVE,
                      warmup_shots=5)

        self.p.t_tof = 1700.e-6

        self.p.t_tweezer_hold = 0.5
        self.xvar('t_tweezer_hold', np.array([0.02, 0.25, 0.5, 1., 2., 3., 4., 6.]))

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 10.e-6

        self.p.N_repeats = 6

        self.data.apd = self.data.add_data_container(1, float)
        self.data.apd_no_atoms = self.data.add_data_container(1, float)

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()

        delay(self.p.t_tweezer_hold)

        self.integrated_imaging_pulse(self.data.apd, t=self.p.t_imaging_pulse, idx=0)
        # 10 ms slack after the read (12-04 15:4x: 103039 underflowed, slack -1499 mu, with only 4 us here; the
        # Rydberg files have the next 200 ms wait after every read)
        delay(10.e-3)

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
