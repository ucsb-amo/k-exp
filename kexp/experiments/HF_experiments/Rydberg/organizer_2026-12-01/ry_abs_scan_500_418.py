"""Organizer 2026-12-02 16:2x: HYPOTHESIS SEARCH, re-centred from the laser frequencies measured after the 15:5x relock.
980 EO 408-428 MHz in 0.2 MHz steps, 500 ms pulse, 405 amp 0.095 (101654), 980 2.8 V; code identical to
ry_abs_scan_500_448.py except the xvar and its default.
WHY RE-CENTRED (laser data only, no atom data used): after the relock the 980 locks 40 MHz below the lock target
(101739: SD 2 MHz, carrier follows the EO at -0.905 MHz/MHz), the 405 9.6 MHz above August. The 405 + 980 carrier sum
at EO 422.775 MHz is -4.0 MHz vs August's line (carrier_sum.py method) -> same-sum EO now 418.4 MHz. The 438-458 MHz
window (101739, 101740) covers sum offsets -18 to -36 MHz vs the August line and misses it.
PREDICTION WRITTEN BEFORE DATA: same field + same wavemeter calibration -> line near EO 418 MHz; wavemeter absolute
drift since August unknown (at least +/- 20 MHz). Hypothesis, not a result.
PRE-REGISTERED: a null covers 408-428 MHz (sum offsets about +9 to -9 MHz vs August's line) only, at the stated
sensitivity; lines narrower than the laser smearing are not excluded. PRIMARY AXIS (physicist gate 16:2x): the
per-shot carrier sum (405 + 980 wavemeter readings of that shot) minus August's line sum, in 0.5 MHz bins; the dip
rule (5 robust units, >= 2 of 4 nearest bins >= 2 units low) is applied on those bins; bins with < 3 shots are flagged
and cannot carry a flag; shots with a missing read or a read > 200 MHz from the run median are excluded and counted.
Pooling on the EO axis across runs only if their 980 offsets agree within 1 MHz. In 101739 the 980 drifted
-0.26 MHz/min (SD 2.0 MHz per run): features narrower than ~2-3 MHz are smeared and the null sensitivity is computed
from the binned data, not assumed. The 418.4 MHz prediction comes from one run (101739); the lock point itself is
uncertain by several MHz. Looks after runs 3 (labelled "run 3 look", not a null), 6, 8, 10. If null, next: 396-408 and
428-438 MHz (the rest of the unsearched sum range -18..+20 MHz).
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

        self.p.frequency_eo_980 = 418.0e6
        self.xvar('frequency_eo_980', np.concatenate(([-1., 0.], np.arange(408., 428., 0.2)*1.e6)))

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
