"""Organizer 2026-12-01 night: calibration before the time-resolved Rydberg loss scan (like 73849/73850).

Copy of HF_experiments/Rydberg/hf_bec_rydberg_scan_apd_time_resolved.py (user's template, ran as 101554). Changes:
- one interleaved xvar 'frequency_eo_980' that also selects the arm (no 2-xvar grid):
    -1   : no 405, no 980 (background decay: trap + read loss)
     0   : 405 only (the 980-off reference of 73849)
    >0   : 405 + 980 with the EO at that frequency (422.695 MHz = Aug excitation, 421.75 MHz = Aug "nothing")
- t_tweezer_hold 1.2 s with N_pulses 6: reads at 0, 200, ..., 1000 ms (user: "going out to a hold of 1000 ms").
- N_repeats 10, warmup_shots 5 (first run after idle).
Unchanged (user 12-01): 405 switch DDS amp 0.06 at its 130 MHz default, 405 EO 458.8 MHz (RF default, not set here),
v_pd_ry_405 0.4, v_pd_ry_980 2.8, standard prepare_hf_tweezers (evap end 182 A with PID), midpoint imaging 0.25, 10 us.

PRE-REGISTERED (written before data; analysis = ry_gamma.py, the 73863-73887 notebook method: 0 = mean no-atom read,
1 = mean first read over all shots of the run, repeat-averaged traces, A exp(-gamma t) unweighted fit):
- "visible Rydberg loss" at an EO arm: proxy at the 1000 ms read, (405-only) - (arm) >= 3 x combined SEM.
  gamma difference is reported as secondary (fit 1-sigma).
- 405-only arm proxy at 1000 ms: < 0.15 -> 405 alone too fast (consider a lower amp); > 0.9 with no arm showing loss
  -> reported, scan proceeds (the line may have moved: field 0.5565 Aug vs 0.5273 now, 405 EO 453.5 vs 458.8 MHz).
- A null at 422.695 MHz is expected to be possible for that reason; it sends us to the 415-425 MHz scan, not to a stop.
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
                      warmup_shots=5)

        self.p.t_tof = 1700.e-6

        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.amp_dds_405 = .06

        self.p.compress = 0

        # arm selector: -1 no light, 0 405 only, >0 405 + 980 at this EO frequency
        self.xvar('frequency_eo_980', [-1., 0., 421.75e6, 422.695e6])

        self.p.t_tweezer_hold = 1200.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 10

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

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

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
