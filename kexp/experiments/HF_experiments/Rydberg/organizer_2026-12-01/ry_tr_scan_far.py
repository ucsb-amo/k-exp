"""Organizer 2026-12-01 night: FAR-RED imaging version of ry_tr_scan_mid.py (user: "try it again using the imaging
detuning in operation far red"). Only change from ry_tr_scan_mid.py: at the shot start the imaging goes to the far-read
point exactly as insitu_line_loss_far_F1M1_CONFIRM.py's to_far(1 ms): set_power(amp_imaging_hf_far = 2.0 V), then
step_detuning(frequency_detuned_imaging_hf_far = -2019.5 MHz, 1 ms margin); both pinned in prepare. One 10 us read
per time point and the no-atom read, all at the far point. gamma = decay of the far-read signal (nonlinear proxy).
PLAN_NOW.md amendments A1/A2 apply. The rest of this header is ry_tr_scan_mid.py's:

Copy of ry_tr_cal_mid.py (itself the user's hf_bec_rydberg_scan_apd_time_resolved.py, ran as 101554). Changes from it:
- xvar 'frequency_eo_980' = [-1, 0] + arange(415, 425, 0.075) MHz: 134 EO points (same step and count as 73863-73887)
  plus one no-light (-1) and one 405-only (0) control shot per run, interleaved by the shuffle.
- N_repeats 1 per run (as 73863-73887: one repeat per run, many runs); warmup_shots 1 (back-to-back runs).
- reads at 0, 200, ..., 1000 ms (t_tweezer_hold 1.2 s, N_pulses 6).
Unchanged (user 12-01): 405 switch DDS amp 0.06 at 130 MHz, 405 EO 458.8 MHz, v_pd_ry_405 0.4, v_pd_ry_980 2.8,
standard prepare_hf_tweezers (evap end 182 A with PID), midpoint imaging 0.25, 10 us.

PRE-REGISTERED (written before data). Analysis = ry_gamma.py, the notebook method (primary, as the user asked):
0 = mean no-atom read and 1 = mean first read over ALL shots of the runs analysed together, repeat-averaged traces
per EO value, A exp(-gamma t) unweighted fit, 1-sigma fit errors. Secondary: the same with each run normalised alone.
- "loss peak found": the EO point of largest gamma has gamma - (median gamma of the scan) >= 4 x its fit error,
  AND >= 2 of its 4 nearest EO neighbours (+-0.15 MHz) are each >= 2 x their own error above the median.
  Checked cumulatively after each run from the 4th run on; every look is reported.
- No peak after 6 runs (~1.4 h): extend the search to 425-431 MHz, then 409-415 MHz (user: 1-2 h on this).
- Lock: the Rydberg wavemeters were not read in 101554; shots are reported as "lock not recorded" when 0.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel, now_mu
from kexp import Base, img_types, cameras

class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,save_data=True,
                      camera_select=cameras.apd,
                      imaging_type=img_types.DISPERSIVE,
                      warmup_shots=1)

        self.p.t_tof = 1700.e-6

        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.amp_dds_405 = .06

        self.p.compress = 0

        # arm selector: -1 no light, 0 405 only, >0 405 + 980 at this EO frequency
        self.xvar('frequency_eo_980', np.concatenate(([-1., 0.], np.arange(415., 425., 0.075)*1.e6)))

        self.p.t_tweezer_hold = 1200.e-3

        for key, val, tol in [("frequency_detuned_imaging_hf_far", -2019.5e6, 1.), ("amp_imaging_hf_far", 2.0, 1.e-9)]:
            if abs(getattr(self.p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(self.p, key)} differs from the in-file {val}")
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 1

        self.data.apd = self.data.add_data_container(self.p.N_pulses, float)
        self.data.t_pulse = self.data.add_data_container(self.p.N_pulses, float)
        self.data.apd_no_atoms = self.data.add_data_container(1, float)

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        do_405 = self.p.frequency_eo_980 > -0.5
        do_980 = self.p.frequency_eo_980 > 0.5

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)

        if do_980:
            self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)

        self.prepare_hf_tweezers()

        if do_405:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if do_980:
            self.ry_980.on()

        T = self.p.t_tweezer_hold
        dt = T / self.p.N_pulses

        self.ttl.pd_scope_trig3.pulse(1.e-6)

        t = 0.
        t0 = now_mu()

        for i in range(self.p.N_pulses):
            t = (now_mu() - t0)*1.e-9
            self.integrated_imaging_pulse(self.data.apd, t=self.p.t_imaging_pulse, idx=i)
            delay(4e-6)
            self.data.t_pulse.put_data(t, i=i)
            delay(dt)

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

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
