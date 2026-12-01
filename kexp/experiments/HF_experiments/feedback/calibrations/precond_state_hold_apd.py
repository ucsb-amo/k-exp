from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
import numpy as np

# Hold time in each state, from a fresh cloud and from a PRECONDITIONED cloud (2026-11-25; user's idea after 96980 /
# 96986: put the atoms in |1,0>, wait out the dark-time drop, bring them back, and start from there).
#   precondition: pi, T_EQ dark in |1,0>, pi back; Raman shutter closed; T_SETTLE in |1,-1>; prep_raman again.
#   fresh: the same delays with no Raman pulses (same timeline).
#   then the step under test: |1,0> cells: pi, 5 us + wait + 5 us, pi back (96980's shot, finer waits);
#                             |1,-1> cells: 10 us, then a hold in the trap.
# Plan (predictions and reading rules, written before data):
#   C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\precond_plan.md
WAITS_DOWN = [0., 10.e-6, 20.e-6, 35.e-6, 50.e-6, 75.e-6, 100.e-6, 150.e-6, 200.e-6, 300.e-6, 450.e-6, 700.e-6,
              1.2e-3, 2.0e-3]
HOLDS_UP = [0., 0.3e-3, 2.e-3, 10.e-3, 30.e-3, 100.e-3]
N_DOWN = 8
N_UP = 6
T_EQ = 0.6e-3          # past 96980's fast drop (R 0.31 at 0.3 ms, 0.27 at 0.6 ms) while keeping some signal
T_SETTLE = 25.e-3      # in |1,-1> after the precondition (96986: no recovery at 25 / 35 ms), plus prep_raman (~6-23 ms)
T_HOLD = 0.300
N_FAR = 40
# cells: (start 0 fresh / 1 preconditioned, state 0 |1,-1> / 1 |1,0> and back / 2 |1,0> no return, wait s, hold s, shots)
CELLS = []
for _start in (0, 1):
    for _w in WAITS_DOWN:
        CELLS.append((_start, 1, _w, 0., N_DOWN))
    for _h in HOLDS_UP:
        CELLS.append((_start, 0, 0., _h, N_UP))
# state 2: pi, wait, NO return; the after reads run with the atoms still in |1,0> (label: 96986's no-wait cell read
# 0.45 of |1,-1>, against ~0.29 from 96980's time course averaged over the read)
for _w in (0., 300.e-6):
    CELLS.append((0, 2, _w, 0., N_DOWN))


class precond_state_hold_apd(EnvExperiment, Base, HoldPostEvap):
    """Far-read signal vs hold time in |1,0> (fine waits, 0 to 2 ms) and in |1,-1> (0 to 100 ms), from a fresh cloud
    and from a cloud preconditioned by pi, 0.6 ms in |1,0>, pi back (2026-11-25; follow-up to 96980 / 96986).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (midpoint - 1.5 GHz) + far set point 2.0 V;
    HF tweezer BEC + 300 ms hold; prep_raman; N_FAR far reads -> data.apd_far_r0 (fresh, all |1,-1>); 30 us slack;
    precondition (pi, T_EQ, pi) or the same delays without pulses; raman shutter off; T_SETTLE; prep_raman;
    N_FAR far reads -> data.apd_far_r1 (start of the test, all |1,-1>); 30 us slack; the cell's step (|1,0>: pi,
    5 us + wait + 5 us, pi; |1,-1>: 10 us; two fresh cells with no return pulse, read in |1,0>); raman shutter off;
    the cell's hold (dark, tweezer on); to_far (same detuning); N_FAR far reads -> data.apd_far_r2; 30 us slack;
    resonant blast (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref; dark read;
    tweezer off.
    42 cells, 312 shots + 3 warm-ups, ~25 min.
    End state: tweezer off and imaging off in the kernel; cleanup_scan_kernel per shot / RTIOUnderflow; any other
    exception: run()'s handler resets the coils, tweezer, imaging and the raman shutter off, re-raises.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=3)
        self.p.t_hold_post_evap = T_HOLD
        self.p.N_far = N_FAR
        self.p.t_pci_pulse = 5.e-6
        self.p.t_read_gap = 20.e-6
        self.p.t_blast = 1.e-3
        self.p.t_atoms_gone = 8.e-3
        self.p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block (96969 underflowed with 20 us)
        self.p.t_eq = T_EQ
        self.p.t_settle = T_SETTLE
        for det in [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far]:
            N = self.imaging._N_beatref_mult
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        self.start_cells = [int(c[0]) for c in CELLS]
        self.state_cells = [int(c[1]) for c in CELLS]
        self.wait_cells = [float(c[2]) for c in CELLS]
        self.hold_cells = [float(c[3]) for c in CELLS]
        vals = np.concatenate([np.full(int(c[4]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_r0 = self.data.add_data_container(N_FAR)
        self.data.apd_far_r1 = self.data.add_data_container(N_FAR)
        self.data.apd_far_r2 = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(5)   # [cell, start, state, wait us, hold ms]
        self.finish_prepare(shuffle=True)

    @kernel
    def far_reads(self, container):
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        for i in range(self.p.N_far):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += step
            at_mu(t)

    @kernel
    def to_far(self, margin):
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, margin)

    @kernel
    def precondition(self, start):
        if start == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)      # to |1,0>
            delay(self.p.t_eq)                               # dark
            self.raman.pulse(self.p.t_raman_pi_applied)      # back to |1,-1>
        else:
            delay(2. * self.p.t_raman_pi_applied + self.p.t_eq)
        self.ttl.raman_shutter.off()
        delay(self.p.t_settle)
        self.prep_raman()

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        start = self.start_cells[cell]
        state = self.state_cells[cell]
        t_wait = self.wait_cells[cell]
        t_hold = self.hold_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(start), 1)
        self.data.cell_applied.put_data(float(state), 2)
        self.data.cell_applied.put_data(t_wait * 1.e6, 3)
        self.data.cell_applied.put_data(t_hold * 1.e3, 4)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        self.prep_raman()                                # before the reads (96969)
        self.far_reads(self.data.apd_far_r0)             # fresh cloud, all |1,-1>
        delay(self.p.t_slack_before_switch)
        self.precondition(start)
        self.far_reads(self.data.apd_far_r1)             # start of the test, all |1,-1>
        delay(self.p.t_slack_before_switch)
        if state >= 1:
            self.raman.pulse(self.p.t_raman_pi_applied)  # to |1,0>
            delay(5.e-6)
            if t_wait > 0.:
                delay(t_wait)                            # dark: no imaging light, no detuning change
            delay(5.e-6)
            if state == 1:
                self.raman.pulse(self.p.t_raman_pi_applied)  # back to |1,-1> (state 2: stays in |1,0>)
        else:
            delay(10.e-6)
        self.ttl.raman_shutter.off()
        if t_hold > 0.:
            delay(t_hold)                                # dark hold in |1,-1>

        self.to_far(50.e-6)
        self.far_reads(self.data.apd_far_r2)

        # fast reference: resonant blast (tweezer on), then far reads with no atoms
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 25.e-6)
        self.imaging.pulse(self.p.t_blast)
        delay(10.e-6)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 25.e-6)
        self.far_reads(self.data.apd_far_fastref)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
