from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
from kexp.util.artiq.async_print import aprint
import numpy as np

# Step 3 of the |1,-1> <-> |2,-2> series (2026-11-25): Rabi oscillation at the Ramsey-corrected line f2, far read with NO blast.
# Design: f2m2_design.md ("Step 3" + "STEP 2 UPDATE" kernel conventions) under GATE_F2M2_STEP2_READ.md R1-R4/W1-W4. Plan: f2m2_plan.md
# ("Step 3 plan (before data)"). Reader: f2m2_step3_read.py. Same kernel as step 2 (f2m2_ramsey_apd.py 0716bcbae9a515ae): park, 2 ms hold (the
# line-trigger phase of the operation is unchanged, R3), blast code 0, the 0.5 ms settle, the D2 blast before the fast reference, PSHOT, the
# run() handler with raman.off() after reset_coils(). Only the operation changes: pulse lengths.
# User's request: "attempt to find the 1,-1 to 2,-2 line (maybe with sweeps first) then Ramsey on the existing line number from expt params,
# then check pi time with rabi oscillations on that line, then do the same high resolution hold time experiment on the 2,-2 state hold".
# --- run-specific numbers (all Hz / s / V) ---
F_C = 147.2593e6                 # frequency_raman_transition_1m1_2m2 in expt_params.py (#76037 2026-08-20), Hz; checked against the param in prepare()
F2 = F_C + 17.62e3               # step 2 (run 97036, ACCEPTED): dark line F_C + 17.62 +/- 0.37 kHz = 147.27692 MHz (sign assumed from the step-1 candidate)
F_MIRROR = F_C - 17.62e3         # R1 sign test: the mirror frequency
F_PARK = F_C - 1.5e6             # Raman frequency during the pre-operation hold (>= 1 MHz from every cell's frequency), RF switch off
DET_F2M2 = -704.5e6              # |2,-2> imaging setpoint (kamo); the step to it and back runs with NO light in every cell
AMP_BLAST = 0.20                 # set point (V) of the (unused, blast code 0) blast path; the step runs at this set point
T_D1 = 20.e-6
T_D2 = 100.e-6
T_BEFORE_OP = 2.e-3              # fixed pre-operation hold, common to all cells (parked); operation about 7.7 ms after the line trigger as in steps 1-2
T_SETTLE_AFTER_BLAST = 0.5e-3
T_PI_MODEL = 8.9e-6              # model pi time at fraction 0.25 (NOT measured on this line; step 1's fit width was a label only)
FRAC_RABI = 0.25
FRAC_SIGN = 0.05                 # R1 sign test: Omega scales linearly with fraction (both beams), so the model pi time at 0.05 is 8.9 us / 0.2
T_PI_SIGN = T_PI_MODEL * FRAC_RABI / FRAC_SIGN   # = 44.5 us (model; the coherent pulse length of the sign-test cells)
T_BLANK = 20.e-6                 # blank: parked, no pulses, this delay in place of the operation (about the mean Rabi operation)
T_GAP = 5.e-6                    # gap of the pi-and-back cell
RABI_T = [1.e-6 * k for k in range(41)]          # programmed pulse length 0 .. 40 us in 1 us (0 = no pulse, set() only)
N_RABI, N_BLANK, N_SIGN, N_BACK = 3, 8, 8, 8
T_HOLD = 0.300
N_FAR = 40
SEARCH_HALF = 120.e3             # every Raman frequency within F_C +/- 120 kHz
# cells: (kind 0 blank / 1 Rabi pulse / 2 pi and back / 3 sign test, Raman frequency Hz, pulse 1 s, pulse 2 s, fraction, shots). Pulse lengths are
# PROGRAMMED lengths (the coherent length is programmed - t_raman_pulse_offset); the reader fits a free time offset.
CELLS = []
for _t in RABI_T:
    CELLS.append((1, F2, _t, 0., FRAC_RABI, N_RABI))
CELLS.append((0, F_C, 0., 0., FRAC_RABI, N_BLANK))
CELLS.append((2, F2, T_PI_MODEL + 127.e-9, T_PI_MODEL + 127.e-9, FRAC_RABI, N_BACK))        # two pulses of the model pi time (the offset is set in prepare())
for _f in (F2, F_MIRROR):
    CELLS.append((3, _f, T_PI_SIGN + 127.e-9, 0., FRAC_SIGN, N_SIGN))


class f2m2_rabi_apd(EnvExperiment, Base, HoldPostEvap):
    """Step 3: Rabi oscillation on the |1,-1> -> |2,-2> line at f2 = 147.27692 MHz (the step-2 Ramsey line); far read, NO blast (2026-11-25).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (-2019.5 MHz) + far set point 2.0 V; HF tweezer BEC + 300 ms
    hold; prep_raman PARKED at F_C - 1.5 MHz (RF switch off, power = the cell's fraction); N_FAR far reads -> data.apd_far_before (all |1,-1>);
    30 us slack + 2 ms hold; the cell's operation: one raman.set(frequency) then raman.pulse / delay (tracking phase mode, no sweeps, no phase writes):
    Rabi cells one pulse of length t (0..40 us, 1 us; t = 0 is set() only) at f2, fraction 0.25; pi-and-back: two pulses of 8.9 us (+ offset) with a 5 us
    gap at f2; R1 sign-test cells: one pulse of 44.5 us (+ offset; the model pi time at fraction 0.05) at fraction 0.05, at f2 and at the mirror F_C - 17.62 kHz;
    blank: nothing (20 us delay). Then raman shutter off; 30 us; the step to -704.5 MHz and back with the light off, 0.5 ms settle (blast code 0: no
    blast); to_far (settled); N_FAR far reads -> data.apd_far_after; 30 us; D2 blast at -704.5 MHz (every shot); resonant blast at the |1,-1> setpoint
    (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref; dark read; tweezer off; 10 ms.
    Cells: 41 Rabi lengths x 3 = 123; blank x 8; pi and back x 8; sign test x 8 each at f2 and the mirror. 155 shots + 3 warm-ups, ~12.5 min.
    Record per shot: data.cell_applied = [cell, kind, f - F_C (kHz), blast code (0), fraction, pulse 1 (us), pulse 2 (us), 0, MEASURED operation duration (us)];
    PSHOT prints (reference - before, reference - after) in mV. The Raman-lock value per shot is recorded by the base class (data.frequency_detuned_raman).
    End state: tweezer off, imaging off and the raman shutter off in the kernel; cleanup_scan_kernel per shot / RTIOUnderflow; any other exception:
    run()'s handler resets the coils, then turns the Raman RF off, then the tweezer, imaging and the raman shutter, and re-raises. Nothing hard to reverse is
    touched; no ExptParams write, no calibrates (t_raman_pi_pulse is the |1,0> line's and is never touched).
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
        self.p.t_raman_pi_f2m2 = T_PI_MODEL + self.p.t_raman_pulse_offset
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
        for c in CELLS:
            if c[0] != 0 and abs(c[1] - F_C) > SEARCH_HALF + 1.:
                raise ValueError(f"cell {c}: Raman frequency outside F_C +/- {SEARCH_HALF:.0f} Hz")
            if c[0] != 0 and not (1.e8 < c[1] < 2.e8):
                raise ValueError(f"cell {c}: Raman frequency {c[1]} Hz is not a two-photon frequency in Hz near 147 MHz")
            if c[0] != 0 and abs(F_PARK - c[1]) < 1.e6:
                raise ValueError("park frequency must be >= 1 MHz from every cell's frequency")
            if not (0. < c[4] <= 0.25):
                raise ValueError(f"cell {c}: fraction outside (0, 0.25]")
            if c[2] > 60.e-6 or c[3] > 60.e-6:
                raise ValueError(f"cell {c}: pulse longer than 60 us")
        self.p.frequency_f2m2_park = F_PARK
        if abs(F_C - self.p.frequency_raman_transition_1m1_2m2) > 1.:
            raise ValueError(f"F_C {F_C} differs from frequency_raman_transition_1m1_2m2 {self.p.frequency_raman_transition_1m1_2m2}: update the in-file value on purpose")
        self.p.t_blank_f2m2 = T_BLANK
        self.p.t_gap_f2m2 = T_GAP
        self.p.frequency_f2m2_line = F2
        # pulse lengths: the model-pi cells carry the programmed offset the file's own parameter gives
        off = self.p.t_raman_pulse_offset
        cells = []
        for c in CELLS:
            c = list(c)
            if c[0] == 2:
                c[2] = c[3] = T_PI_MODEL + off
            if c[0] == 3:
                c[2] = T_PI_SIGN + off
            cells.append(tuple(c))
        self.kind_cells = [int(c[0]) for c in cells]
        self.f_cells = [float(c[1]) for c in cells]
        self.p1_cells = [float(c[2]) for c in cells]
        self.p2_cells = [float(c[3]) for c in cells]
        self.frac_cells = [float(c[4]) for c in cells]
        self.blast_cells = [0 for c in cells]
        vals = np.concatenate([np.full(int(c[5]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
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
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        kind = self.kind_cells[cell]
        f_op = self.f_cells[cell]
        t_p1 = self.p1_cells[cell]
        t_p2 = self.p2_cells[cell]
        frac = self.frac_cells[cell]
        blast = self.blast_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(kind), 1)
        self.data.cell_applied.put_data((f_op - self.p.frequency_f2m2_search_center) * 1.e-3, 2)
        self.data.cell_applied.put_data(float(blast), 3)
        self.data.cell_applied.put_data(frac, 4)
        self.data.cell_applied.put_data(t_p1 * 1.e6, 5)
        self.data.cell_applied.put_data(t_p2 * 1.e6, 6)
        self.data.cell_applied.put_data(0., 7)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        # parked (>= 1 MHz from every cell's frequency) with the RF switch off until the operation; before the reads (96969)
        self.prep_raman(frequency_transition=self.p.frequency_f2m2_park, fraction_power=frac)
        vb = self.far_reads(self.data.apd_far_before)         # all |1,-1>
        delay(self.p.t_slack_before_switch)
        delay(self.p.t_before_op)                             # fixed pre-operation hold, common to every cell (parked)
        t_op0 = now_mu()
        if kind != 0:
            self.raman.set(frequency_transition=f_op)         # one write after the parked hold
            if t_p1 > 0.:
                self.raman.pulse(t_p1)
            if t_p2 > 0.:
                delay(self.p.t_gap_f2m2)
                self.raman.pulse(t_p2)
        else:
            delay(self.p.t_blank_f2m2)                        # blank: parked, no Raman light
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
        va = self.far_reads(self.data.apd_far_after)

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
        aprint("PSHOT", cell, kind, blast, (vr - vb) * 1.e3, (vr - va) * 1.e3)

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
