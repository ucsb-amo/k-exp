"""Organizer 2026-12-02 14:2x: HYPOTHESIS SEARCH chosen after the locked 415-425 nulls. 980 EO 438-458 MHz in 0.2 MHz steps,
500 ms pulse, 405 amp 0.095 (101654), 980 2.8 V; otherwise identical to ry_abs_scan_500_a095.py.
PREDICTION WRITTEN BEFORE DATA (carrier_sum.py): August 73863-73887 vs tonight 101656-101666 wavemeter readings:
405 carrier same (-0.5 MHz), 980 carrier at EO 422.775 MHz +23.0 MHz higher tonight; 980 slope -0.90 per MHz of EO.
If the field (both 182 A PID) and the wavemeter calibration are unchanged since August, the August 422.775 MHz line
sits at EO ~446-448 MHz tonight. Wavemeter absolute drift Aug->Dec is unknown (uncertainty at least +/- 20 MHz):
this is a hypothesis, not a result.
PRE-REGISTERED (before data): a null covers 438-458 MHz only, at the stated sensitivity (expected ~25-30 % of the N
left by the 405); lines narrower than ~0.4 MHz FWHM are not excluded (August lines 0.37-0.85 MHz). Neighbour rule at
0.2 MHz steps: the 4 nearest EO points are +-0.2 and +-0.4 MHz; the scatter excludes +-0.3 MHz. Looks after runs 6, 8,
10. Follow-up blocks if null, in order: 425-438 and 458-470, then 395-425. The window is not moved by what the data
show. First run alone: lock gate (both lasers, every shot) across the whole EO range before the other nine queue.
User 12-01 ~23:30: "find the loss signal first, try the andor camera first for some long pulse times, make sure 405
loss is around 60% survival at around 600ms, 980 max power, look for the loss signal".
Copy of ry_andor_405cal.py (itself hf_bec_rydberg_scan.py). Changes:
- xvar 'frequency_eo_980' = [-1 (no light), 0 (405 only)] + arange(438, 458, 0.2) MHz: 100 EO points + 2 controls.
- 405 amp AMP_405 (from the Andor 405 calibration, survival ~0.6 at 600 ms); 980 on at v_pd 2.8 V (max).
- N_repeats 1 per run, warmup_shots 1 (back-to-back runs).
PRE-REGISTERED: N per shot = binned clipped OD in the fixed box frozen by the calibration run (andor_n.py, BOX.json).
Dip flag: the EO point of lowest N sits >= 5 robust-scatter units (1.4826 MAD of the other EO points, excluding
+-0.3 MHz) below their median AND >= 2 of its 4 nearest neighbours are each >= 2 units below. Looks after each run
from run 3 on; a flag is a search result, confirmed on new runs (+-0.6 MHz, with controls).
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras

AMP_405 = 0.095  # 101654 (A14): 405-only survival ~0.5 at a 500 ms pulse, after the 12-02 relock


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = AMP_405

        self.p.frequency_eo_980 = 448.0e6
        self.xvar('frequency_eo_980', np.concatenate(([-1., 0.], np.arange(438., 458., 0.2)*1.e6)))

        self.p.t_tweezer_hold = 500.e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 1
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        do_405 = self.p.frequency_eo_980 > -0.5
        do_980 = self.p.frequency_eo_980 > 0.5

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        if do_980:
            self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(squeeze=False, do_tweezer_evap_2=True)

        if do_405:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if do_980:
            self.ry_980.on()

        delay(self.p.t_tweezer_hold)

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

        delay(40e-3)

        self.tweezer.off()

        delay(self.p.t_tof)
        self.abs_image()

        self.outer_coil.off()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
