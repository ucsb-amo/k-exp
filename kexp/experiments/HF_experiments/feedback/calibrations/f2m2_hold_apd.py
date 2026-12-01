from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
from kexp.util.artiq.async_print import aprint
import numpy as np

# Step 4 (the last) of the |1,-1> <-> |2,-2> series (2026-11-25): hold time in |2,-2>, read after the return to |1,-1>; far read, NO blast.
# User's request: "attempt to find the 1,-1 to 2,-2 line (maybe with sweeps first) then Ramsey on the existing line number from expt params,
# then check pi time with rabi oscillations on that line, then do the same high resolution hold time experiment on the 2,-2 state hold".
# Gate: GATE_F2M2_STEP3_READ.md G1-G8. Plan: f2m2_plan.md ("Step 4 plan (before data)"). Template: experiment A (precond_state_hold_apd.py, fresh and
# preconditioned arms; plan precond_plan.md incl. Amendment 1). Reader: f2m2_step4_read.py. Kernel = step 3's (f2m2_rabi_apd.py 5ebf20652eb02e1f): park,
# 2 ms hold (the operation's line-trigger phase unchanged), blast code 0, the 0.5 ms settle, the D2 blast before the fast reference, PSHOT, handler order;
# plus A's r0 / precondition / r1 structure and a dark wait between the two pi pulses.
# --- run-specific numbers (all Hz / s / V) ---
F_C = 147.2593e6                 # frequency_raman_transition_1m1_2m2 in expt_params.py (#76037 2026-08-20), Hz; checked against the param in prepare()
F2 = F_C + 17.62e3               # step 2 (run 97036): dark line F_C + 17.62 +/- 0.37 kHz = 147.27692 MHz (sign confirmed in step 3, run 97047)
F_PARK = F_C - 1.5e6             # Raman frequency outside the operations (>= 1 MHz from F2), RF switch off
DET_F2M2 = -704.5e6              # |2,-2> imaging setpoint (kamo); the step to it and back runs with NO light in every cell
AMP_BLAST = 0.20
T_D1 = 20.e-6
T_D2 = 100.e-6
T_BEFORE_OP = 2.e-3              # pre-operation hold (parked), before the stint's set() and before the cell's operation (slack after a read block)
T_SETTLE_AFTER_BLAST = 0.5e-3
T_PI_F2M2 = 8.229e-6             # step 3 (run 97047): t_pi = 8.229 +/- 0.164 us at fraction 0.25 (coherent); programmed = this + t_raman_pulse_offset (0.127 us, the param)
FRAC = 0.25
T_GAP = 5.e-6                    # A's convention: pi, 5 us + wait + 5 us, pi back
T_EQ = 1.e-3                     # preconditioning stint in |2,-2>: S4 (97036) measured a 0.45 +/- 0.06 return after ~1 ms; see the plan for why
T_SETTLE = 25.e-3                # in |1,-1> after the stint (A), plus prep_raman (~6-23 ms)
WAITS_MAIN = [0., 10.e-6, 20.e-6, 35.e-6, 50.e-6, 75.e-6, 100.e-6, 150.e-6, 200.e-6, 300.e-6, 450.e-6, 700.e-6, 1.2e-3, 2.0e-3]   # A's grid (G2)
WAITS_LABEL = [3.5e-3, 5.0e-3]   # pre-declared label cells (G2)
HOLDS_1M1 = [0., 0.3e-3, 2.e-3, 5.e-3]           # |1,-1> arm: the same waits, no pulses (pool = 0, 0.3, 2 ms)
LEAK_HOLDS = [2.e-3, 5.e-3]                      # F1 leak test: |1,-1>, Raman SET to f2 (RF off, no pulses), same timeline as the parked holds
WAITS_NR = [0.1e-3, 1.e-3, 3.e-3]                # G4: no return, read in |2,-2>
WAITS_PRE = [(0., 8), (100.e-6, 8), (300.e-6, 12), (450.e-6, 12), (700.e-6, 12), (1.2e-3, 12), (2.0e-3, 12)]
N_FRESH, N_1M1_PRE = 8, 12
N_NR = 10
T_HOLD = 0.300
N_FAR = 40
SEARCH_HALF = 120.e3
# cells: (start 0 fresh / 1 preconditioned, state 0 |1,-1> parked, no pulses / 1 |2,-2> pi-wait-pi / 2 |2,-2> no return / 3 |1,-1> with the Raman SET to f2, RF off, no pulses (leak test), wait s, shots)
CELLS = []
for _h in HOLDS_1M1:
    CELLS.append((0, 0, _h, N_FRESH))
for _h in LEAK_HOLDS:
    CELLS.append((0, 3, _h, N_FRESH))
for _w in WAITS_MAIN + WAITS_LABEL:
    CELLS.append((0, 1, _w, N_FRESH))
for _w in WAITS_NR:
    CELLS.append((0, 2, _w, N_NR))
for _h in (0., 0.3e-3, 2.e-3):
    CELLS.append((1, 0, _h, N_1M1_PRE))
for _w, _n in WAITS_PRE:
    CELLS.append((1, 1, _w, _n))


class f2m2_hold_apd(EnvExperiment, Base, HoldPostEvap):
    """Step 4: hold time in |2,-2> (pi - dark wait - pi back, read as |1,-1>) at f2 = 147.27692 MHz, fresh and preconditioned arms; far read, NO blast (2026-11-25).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (-2019.5 MHz) + far set point 2.0 V; HF tweezer BEC + 300 ms hold; prep_raman
    PARKED at F_C - 1.5 MHz (RF off, fraction 0.25); N_FAR far reads -> data.apd_far_r0 (fresh, all |1,-1>); 30 us slack + 2 ms hold; the stint: start 1 (preconditioned):
    set(f2), pi, T_EQ = 1 ms dark in |2,-2>, pi back; start 0 (fresh): the same delays with no pulses; Raman shutter off; T_SETTLE = 25 ms in |1,-1>; prep_raman again
    (parked; the line-trigger wait); N_FAR far reads -> data.apd_far_r1 (the start of the test, all |1,-1>); 30 us + 2 ms hold (the operation's line-trigger phase as in
    steps 1-3); the cell's operation: state 1: set(f2), pi (8.229 us + t_raman_pulse_offset), 5 us + wait + 5 us dark, pi back; state 0 (|1,-1> arm, and the blank at wait 0):
    the same delays, no pulses; state 2: pi, 5 us + wait + 5 us, NO return pulse (the after reads run with the atoms in |2,-2>); Raman shutter off; 30 us; the step to
    -704.5 MHz and back with the light off, 0.5 ms settle (no blast); to_far; N_FAR far reads -> data.apd_far_r2; 30 us; D2 blast at -704.5 MHz (every shot); resonant blast at
    the |1,-1> setpoint (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref; dark read; tweezer off; 10 ms.
    Cells: fresh |1,-1> holds 0, 0.3, 2, 5 ms x 8; fresh |1,-1> with the Raman set to f2 (RF off, no pulses; F1 leak test) holds 2, 5 ms x 8; fresh |2,-2> waits 0..2 ms (A's 14) and 3.5, 5 ms x 8; fresh no-return 0.1, 1, 3 ms x 10; preconditioned |1,-1> 0, 0.3, 2 ms x 12;
    preconditioned |2,-2> 0, 100 us x 8 and 300, 450, 700, 1200, 2000 us x 12. 318 shots + 3 warm-ups, ~25 min.
    Record per shot: data.cell_applied = [cell, start, state, wait (us), 0, pi (us), T_EQ (us), 0, MEASURED operation duration (us)]; PSHOT prints (reference - r1, reference - r2) in mV.
    The Raman-lock value per shot is recorded by the base class (data.frequency_detuned_raman).
    End state: tweezer off, imaging off and the raman shutter off in the kernel; cleanup_scan_kernel per shot / RTIOUnderflow; any other exception: run()'s handler resets the coils,
    then turns the Raman RF off, then the tweezer, imaging and the raman shutter, and re-raises. Nothing hard to reverse is touched; no ExptParams write, no calibrates.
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
        self.p.t_before_op = T_BEFORE_OP
        self.p.frequency_f2m2_search_center = F_C
        self.p.amp_blast_f2m2 = AMP_BLAST
        self.p.t_blast_d1 = T_D1
        self.p.t_blast_d2 = T_D2
        self.p.t_settle_after_blast = T_SETTLE_AFTER_BLAST
        self.p.frequency_detuned_f2m2_used = DET_F2M2
        self.p.t_raman_pi_f2m2 = T_PI_F2M2 + self.p.t_raman_pulse_offset      # programmed = coherent + the param offset (the fitted t0 +0.16 +/- 0.43 us cannot tell them apart)
        self.p.t_eq_f2m2 = T_EQ
        self.p.t_settle_f2m2 = T_SETTLE
        self.p.t_gap_f2m2 = T_GAP
        # --- range checks: imaging detunings (beat offset) ---
        N = self.imaging._N_beatref_mult
        f_far = self.imaging.imaging_detuning_to_beat_ref(self.p.frequency_detuned_imaging_hf_far) * N
        for det in [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far, DET_F2M2]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        f_blast = self.imaging.imaging_detuning_to_beat_ref(DET_F2M2) * N
        # steps beyond the settle calibration's range (96794/96797 to ~1.5 GHz) get extra margin
        self.p.t_margin_blast = 100.e-6 if abs(f_blast - f_far) <= 1.5e9 else 200.e-6
        # --- range checks: every Raman frequency within F_C +/- 120 kHz, the park >= 1 MHz from all of them, F_C = the param ---
        if abs(F2 - F_C) > SEARCH_HALF + 1. or not (1.e8 < F2 < 2.e8) or abs(F_PARK - F2) < 1.e6:
            raise ValueError("Raman frequency / park out of range")
        self.p.frequency_f2m2_park = F_PARK
        if abs(F_C - self.p.frequency_raman_transition_1m1_2m2) > 1.:
            raise ValueError(f"F_C {F_C} differs from frequency_raman_transition_1m1_2m2 {self.p.frequency_raman_transition_1m1_2m2}: update the in-file value on purpose")
        self.p.frequency_f2m2_line = F2
        self.p.fraction_f2m2 = FRAC
        self.start_cells = [int(c[0]) for c in CELLS]
        self.state_cells = [int(c[1]) for c in CELLS]
        self.wait_cells = [float(c[2]) for c in CELLS]
        self.blast_cells = [0 for c in CELLS]
        vals = np.concatenate([np.full(int(c[3]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_r0 = self.data.add_data_container(N_FAR)
        self.data.apd_far_r1 = self.data.add_data_container(N_FAR)
        self.data.apd_far_r2 = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(9)
        self.finish_prepare(shuffle=True)

    @kernel
    def far_reads(self, container) -> TFloat:
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        s = 0.
        for i in range(self.p.N_far):
            v = self.imaging._integrated_pulse_v(self.p.t_pci_pulse, False)
            container.put_data(v, i)
            s += v
            t += step
            at_mu(t)
        return s / self.p.N_far

    @kernel
    def to_far(self, margin):
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, margin)

    @kernel
    def precondition(self, start):
        """A's stint: start 1: pi to |2,-2>, T_EQ dark, pi back; start 0: the same delays with no pulses. Then Raman shutter off, T_SETTLE in |1,-1>, prep_raman (parked)."""
        if start == 1:
            self.raman.set(frequency_transition=self.p.frequency_f2m2_line)   # one write, after the 2 ms parked hold
            self.raman.pulse(self.p.t_raman_pi_f2m2)
            delay(self.p.t_eq_f2m2)
            self.raman.pulse(self.p.t_raman_pi_f2m2)
        else:
            delay(2. * self.p.t_raman_pi_f2m2 + self.p.t_eq_f2m2)
        self.ttl.raman_shutter.off()
        delay(self.p.t_settle_f2m2)
        self.prep_raman(frequency_transition=self.p.frequency_f2m2_park, fraction_power=self.p.fraction_f2m2)

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        start = self.start_cells[cell]
        state = self.state_cells[cell]
        t_wait = self.wait_cells[cell]
        blast = self.blast_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(start), 1)
        self.data.cell_applied.put_data(float(state), 2)
        self.data.cell_applied.put_data(t_wait * 1.e6, 3)
        self.data.cell_applied.put_data(0., 4)
        self.data.cell_applied.put_data(self.p.t_raman_pi_f2m2 * 1.e6, 5)
        self.data.cell_applied.put_data(self.p.t_eq_f2m2 * 1.e6, 6)
        self.data.cell_applied.put_data(0., 7)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        self.prep_raman(frequency_transition=self.p.frequency_f2m2_park, fraction_power=self.p.fraction_f2m2)   # parked, before the reads (96969)
        v0 = self.far_reads(self.data.apd_far_r0)                # fresh cloud, all |1,-1>
        delay(self.p.t_slack_before_switch)
        delay(self.p.t_before_op)                                 # parked hold: slack for the stint's set()
        self.precondition(start)                                  # ends with prep_raman (parked) after the settle
        vb = self.far_reads(self.data.apd_far_r1)                # the start of the test, all |1,-1>
        delay(self.p.t_slack_before_switch)
        delay(self.p.t_before_op)                                 # fixed pre-operation hold, common to every cell (parked)
        t_op0 = now_mu()
        if state == 3:
            self.raman.set(frequency_transition=self.p.frequency_f2m2_line)   # F1 leak test: the Raman DDS at f2, RF switch off, no pulses
            delay(2. * self.p.t_raman_pi_f2m2 + 2. * self.p.t_gap_f2m2 + t_wait)
        elif state >= 1:
            self.raman.set(frequency_transition=self.p.frequency_f2m2_line)   # one write after the parked hold
            self.raman.pulse(self.p.t_raman_pi_f2m2)              # to |2,-2>
            delay(self.p.t_gap_f2m2)
            delay(t_wait)                                         # dark wait in |2,-2>
            delay(self.p.t_gap_f2m2)
            if state == 1:
                self.raman.pulse(self.p.t_raman_pi_f2m2)          # back to |1,-1> (state 2: stays in |2,-2>)
        else:
            delay(2. * self.p.t_raman_pi_f2m2 + 2. * self.p.t_gap_f2m2 + t_wait)   # |1,-1>: the same timeline, no pulses (parked, RF off)
        t_op1 = now_mu()
        self.ttl.raman_shutter.off()
        delay(self.p.t_slack_before_switch)

        # the step to -704.5 MHz and back with the light off (blast code 0: no blast), as step 1
        self.imaging.set_power(self.p.amp_blast_f2m2)
        self.imaging.step_detuning(self.p.frequency_detuned_f2m2_used, self.p.t_margin_blast)
        if blast == 1:
            self.imaging.pulse(self.p.t_blast_d1)
        elif blast == 2:
            self.imaging.pulse(self.p.t_blast_d2)
        delay(self.p.t_settle_after_blast)
        self.to_far(self.p.t_margin_blast)
        va = self.far_reads(self.data.apd_far_r2)

        # every shot: D2 blast at the |2,-2> setpoint, then the fast reference (resonant blast, far reads with no atoms)
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(self.p.amp_blast_f2m2)
        self.imaging.step_detuning(self.p.frequency_detuned_f2m2_used, self.p.t_margin_blast)
        self.imaging.pulse(self.p.t_blast_d2)
        delay(10.e-6)
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 25.e-6)
        self.imaging.pulse(self.p.t_blast)
        delay(10.e-6)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 25.e-6)
        vr = self.far_reads(self.data.apd_far_fastref)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_op1 - t_op0) * 1.e6, 8)
        aprint("PSHOT", cell, start, state, (vr - vb) * 1.e3, (vr - va) * 1.e3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.raman.off()                      # the Raman RF switch (neither cleanup path closes it); after the coils
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
