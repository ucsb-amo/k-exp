"""Organizer 2026-12-03 ~16:5x (USER: "use your knowledge of where the resonances are to now try the time dependent loss with
repeated apd readout, doing the appropriate calibrations to check loss rate due to readout, 405 loss on top of readout,
then the 980+405 induced ry loss on top of that. stick to an adaptation of the plan you had before").

Adaptation of ry_tr_cal_mid.py (12-01, itself the user's hf_bec_rydberg_scan_apd_time_resolved.py) with the user's on/off
switches (12-03) and real EO values on every shot:
- xvar frequency_eo_980 in {390 (off any line), 399.75 (line A), 402.3 (line B)} MHz  (OUTER: carries the repeats, shuffled)
  x xvar do_405_pulse {0, 1} x xvar do_980_pulse {0, 1}  (inner: the 4 arms of one EO are taken back to back).
  Arms: none (readout + trap loss only), 405 only (405 on top of readout), 980 only (check), 405 + 980.
  The lines come from the Andor fine scans (102552-54, 0.05 MHz): A 399.7-399.8, B 402.2-402.4 MHz (980 on/off ~0 and ~0.2
  at 500 ms). 390 MHz: on/off 0.94-0.98 in the wide test (102545-48).
- t_tweezer_hold 1.2 s, N_pulses 6: APD reads at 0, 200, ..., 1000 ms; midpoint dispersive imaging 0.25, 10 us (as 12-01).
- 405 amp 0.10 (Andor recal 102535: 0.50 survival at 500 ms without reads), PD 0.4 V; 980 PD 2.8 V; 405 EO 458.8 MHz and
  182 A with the field PID unchanged (USER). N_repeats 8 (96 shots, ~12 min), warmup_shots 5 (first APD run today).
PRE-REGISTERED (written before data; analysis ry_gamma.py, the 73863-73887 notebook method: 0 = mean no-atom read,
1 = mean first read over all shots of the run, repeat-averaged trace per arm, A exp(-gamma t) unweighted fit; secondary
fit with a free offset):
- gamma_read = gamma(none). gamma_405 = gamma(405 only) - gamma(none).
- USER condition "405 loss faster than the readout loss": gamma_405 >= gamma_read (1 sigma errors stated). If not met,
  the next calibration raises the 405 amp (0.12, then 0.145 max) or lowers the read rate; the scan waits for it.
- Rydberg loss on top of the 405, per line: gamma(405+980 @ line) - gamma(405 only @ same EO) >= 3 sigma AND larger than
  gamma_405; and the 1000 ms read difference (405 only - 405+980) >= 3 x combined SEM. Off-line control at 390 MHz:
  expected no extra loss; reported either way. 980 only vs none: reported (Andor 2 x 2 at 418: 0.97 +/- 0.03).
- Lock gate on every shot (unlock detector; a missing read is fine).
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

        self.p.amp_dds_405 = 0.10
        self.p.compress = 0

        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1
        self.p.frequency_eo_980 = 399.75e6
        self.xvar('frequency_eo_980', np.array([390., 399.75, 402.3])*1.e6)
        self.xvar('do_405_pulse', [0, 1])
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 1200.e-3

        self.p.amp_imaging = 0.25
        self.p.t_imaging_pulse = 10.e-6

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_pulses = 6

        self.p.N_repeats = 8

        self.data.apd = self.data.add_data_container(self.p.N_pulses, float)
        self.data.t_pulse = self.data.add_data_container(self.p.N_pulses, float)
        self.data.apd_no_atoms = self.data.add_data_container(1, float)

        self.finish_prepare(shuffle='axis')

    @kernel
    def scan_kernel(self):

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()

        if self.p.do_405_pulse == 1:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if self.p.do_980_pulse == 1:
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
