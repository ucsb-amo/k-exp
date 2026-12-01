from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
from kexp.util.artiq.async_print import aprint
from artiq.coredevice import ad9910
import numpy as np

# Step 1 of the |1,-1> <-> |2,-2> series (2026-11-25): find the Raman line by ARP sweeps and a pulsed scan, read with
# a state-selective removal of |2,-2> (R2). Design: C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\f2m2_design.md
# Plan (predictions and rules, written before data): ...\f2m2_plan.md.   Reader: ...\f2m2_step1_read.py
# User's request: "attempt to find the 1,-1 to 2,-2 line (maybe with sweeps first) then Ramsey on the existing line
# number from expt params, then check pi time with rabi oscillations on that line, then do the same high resolution
# hold time experiment on the 2,-2 state hold". This file is step 1 only.
# --- run-specific numbers (all Hz / s / V) -------------------------------------------------------------------------
F_C = 147.2593e6                 # frequency_raman_transition_1m1_2m2 in expt_params.py (#76037 2026-08-20), in Hz;
                                 # kept as an in-file value so this file never depends on the param being edited
DET_F2M2 = -704.5e6              # |2,-2> imaging setpoint from kamo (design Q2); expt_params has -710e6 (provenance
                                 # unknown, 5.5 MHz away). The param file is NOT edited; this value is used here only.
SEARCH_HALF = 345.e3             # search window half-width about F_C (+/- 5 G at 68.7 kHz/G)
PULSE_HALF = 120.e3              # pulsed scan half-width
AMP_BLAST = 0.20                 # set point (V) for both blasts
T_D1 = 20.e-6                    # blast dose D1: 0.20 V x 20 us
T_D2 = 100.e-6                   # blast dose D2: 0.20 V x 100 us
T_BEFORE_OP = 2.e-3              # fixed delay before the Raman operation. A longer one buys nothing (the RTIO FIFO depth caps the head start;
                                 # gate GATE_F2M2_BENCH2); the sweep's cost is cut by the cheap write path (sweep_ftw), not by this delay.
F_PARK = F_C - 1.5e6             # Raman frequency during the pre-operation delay: >= 1 MHz from F_C and outside every segment (P1), RF switch off
T_SETTLE_AFTER_BLAST = 0.5e-3    # after the cell's blast, before to_far
T_PI_MODEL = 8.9e-6              # model pi time at 0.25 (design); pulse length = this + t_raman_pulse_offset
FRAC_SWEEP = 0.05
FRAC_PULSE = 0.25
T_BLANK = 1.3e-3                 # blank cells: no Raman light, this delay in place of the operation
USE_FALLBACK_STEPS = False       # risk-2 fallback: True halves the step count (segments 65 x 20 us, 2 kHz steps; the
                                 # wide sweep 160 x 40 us, 4 kHz steps = 0.36 Omega: my extension, design names only the segments)
FALLBACK_N_STEPS = 65            # steps of a 1.3 ms segment in the fallback (design)
SEG_OFFSETS = [-280.e3, -200.e3, -120.e3, -40.e3, 40.e3, 120.e3, 200.e3, 280.e3]
SEG_WIDTH = 130.e3
SEG_T = 1.3e-3
SEG_STEPS = 130
WIDE_HALF = 320.e3
WIDE_T = 6.4e-3
WIDE_STEPS = 320
N_SEG, N_WIDE, N_BLANK, N_PULSE = 6, 8, 8, 5
T_HOLD = 0.300
N_FAR = 40


def _steps(n_default, fallback_n):
    return fallback_n if USE_FALLBACK_STEPS else n_default


# BENCH cell list (>= 3 shots of every cell kind): segments -280 / +280 kHz edges, wide sweep x 3 blasts, blanks x 3 blasts, pulses k = -8, 0, 8
CELLS = []
for _o in (SEG_OFFSETS[0], SEG_OFFSETS[-1]):
    CELLS.append((1, F_C + _o, SEG_WIDTH, SEG_T, _steps(SEG_STEPS, FALLBACK_N_STEPS), FRAC_SWEEP, 1, 3))
for _b in (0, 1, 2):
    CELLS.append((1, F_C, 2. * WIDE_HALF, WIDE_T, _steps(WIDE_STEPS, WIDE_STEPS // 2), FRAC_SWEEP, _b, 3))
for _b in (0, 1, 2):
    CELLS.append((0, F_C, 0., T_BLANK, 0, FRAC_SWEEP, _b, 3))
for _k in (-8, 0, 8):
    CELLS.append((2, F_C + 15.e3 * _k, 0., 0., 0, FRAC_PULSE, 1, 3))


class f2m2_line_search_apd_BENCH(EnvExperiment, Base, HoldPostEvap):
    """BENCH, NOT DATA. Timing bench of f2m2_line_search_apd (same kernel incl. the run() handler line), save_data=False, short cell list
    (>= 3 shots of each cell kind), plus aprint of OPDUR and SLACK_AFTER_WIDE / SLACK_AFTER_SEG (RTIO slack in us right after a sweep).
    The text below describes the final file.

    Step 1: find the |1,-1> -> |2,-2> Raman line at 182 A by sweeps and pulses; far-read signal after a
    state-selective |2,-2> blast (2026-11-25).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (-2019.5 MHz) + far set point 2.0 V; HF tweezer
    BEC + 300 ms hold; prep_raman at the cell's start frequency and power (before the reads, 96969); N_FAR far reads ->
    data.apd_far_before (all |1,-1>); 30 us slack + T_BEFORE_OP (2 ms pre-operation hold, Raman parked at F_C - 1.5 MHz, RF off); the cell's
    operation: ARP sweep upward (local sweep_ftw: host FTWs, dds0 only, one set_mu per step),  one pi pulse (8.9 us + t_raman_pulse_offset, 0.25), or nothing for a
    blank (1.3 ms delay); raman shutter off; 30 us; set point 0.20 V (light off) and step to -704.5 MHz (margin 100 us);
    the cell's blast (none / D1 0.20 V x 20 us / D2 0.20 V x 100 us); 0.5 ms; to_far (settled); N_FAR far reads ->
    data.apd_far_after; 30 us slack; D2 blast at -704.5 MHz (every shot); resonant blast at the |1,-1> setpoint
    (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref; dark read; tweezer off; 10 ms.
    Cells: 8 ARP segments (centres F_C +/- 40..280 kHz, 130 kHz wide, 1.3 ms, 130 steps, D1) x 6; wide ARP
    (F_C +/- 320 kHz, 6.4 ms, 320 steps) x 3 blasts x 8; blank (no Raman) x 3 blasts x 8; pulsed scan 17 frequencies
    (F_C + 15 kHz k, k -8..8, D1) x 5. 181 shots + 3 warm-ups, ~15 min.
    Record per shot: data.cell_applied = [cell, kind, f_center - F_C (kHz), blast code, fraction, width (kHz),
    nominal operation time (us), n_steps, MEASURED operation duration (us; sweeps run longer than nominal because each step's DDS writes advance the timeline)]; PSHOT prints (reference - before, reference - after) in mV per shot.
    End state: tweezer off, imaging off and the raman shutter off in the kernel (raman.sweep ends with the switch off);
    cleanup_scan_kernel per shot / RTIOUnderflow; any other exception: run()'s handler turns the Raman RF off, resets the coils, tweezer,
    imaging and the raman shutter, re-raises. Nothing hard to reverse is touched; no ExptParams write, no calibrates.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=False,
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
        self.p.t_raman_pulse_f2m2 = T_PI_MODEL + self.p.t_raman_pulse_offset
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
        # --- range checks: every Raman frequency and sweep segment where the design says ---
        for c in CELLS:
            kind, fc, wid, top, nst, frac, blast, shots = c
            if kind == 0:
                continue
            if not (1.e8 < fc < 2.e8):
                raise ValueError(f"cell {c}: Raman frequency {fc} Hz is not a two-photon frequency in Hz near 147 MHz")
            lo, hi = fc - wid / 2., fc + wid / 2.
            lim = PULSE_HALF if kind == 2 else SEARCH_HALF
            if lo < F_C - lim - 1. or hi > F_C + lim + 1.:
                raise ValueError(f"cell {c}: [{lo:.0f}, {hi:.0f}] Hz outside F_C +/- {lim:.0f} Hz")
            if kind == 1:
                if nst < 2:
                    raise ValueError(f"cell {c}: sweep needs >= 2 steps")
                if wid / (nst - 1) > 4.1e3 or top / nst < 9.9e-6:
                    raise ValueError(f"cell {c}: step {wid/(nst-1):.0f} Hz / {top/nst*1e6:.1f} us outside the design (<= 4 kHz, >= 10 us)")
        if abs(F_PARK - F_C) < 1.e6 or any(abs(F_PARK - (c[1] + sg * c[2] / 2.)) < 1.e6 for c in CELLS if c[0] != 0 for sg in (-1., 1.)):
            raise ValueError("park frequency must be >= 1 MHz from F_C and from every cell's frequencies / segment edges")
        self.p.frequency_f2m2_park = F_PARK
        # host-precomputed FTWs of the swept DDS (dds0 = raman_150_plus, the larger centre frequency; the pair's own split gives its value
        # and dds1's at the start; dds1 is then held). Two-photon frequency delta = 2 sgn (f0 - f1) (double-pass AOs), so a step df of dds0
        # moves delta by 2 df: f0_i = f0_start + sgn (delta_i - delta_start)/2, which is RAMAN_AO_SINGLE's own relation.
        r = self.raman
        if r.dds0.aom_order * r.dds1.aom_order <= 0:
            raise ValueError("the one-DDS sweep assumes equal AO orders on the pair")
        sgn = float(r._frequency_diff_sign)
        ftw_flat, ftw_off = [], []
        for c in CELLS:
            kind, fc, wid, top, nst = c[0], c[1], c[2], c[3], c[4]
            ftw_off.append(len(ftw_flat))
            if kind != 1:
                continue
            f_a = fc - wid / 2.
            f0a, f1a = [float(v) for v in r.ao_frequencies(f_a)]
            for k in range(nst):
                d_k = f_a + k * (wid / (nst - 1))
                f0k = f0a + sgn * (d_k - f_a) / 2.
                if abs(2. * sgn * (f0k - f1a) - d_k) > 1.:
                    raise ValueError(f"one-DDS sweep frequency mismatch at step {k} of cell {c}")
                if not (1.e8 < f0k < 2.e8):
                    raise ValueError(f"dds0 frequency {f0k} out of range")
                ftw_flat.append(int(r.dds0.dds_device.frequency_to_ftw(f0k)))
        self.ftw_flat = ftw_flat
        self.ftw_off_cells = ftw_off
        for nm, f in (("F_C", F_C), ):
            if abs(f - self.p.frequency_raman_transition_1m1_2m2) > 1.:
                raise ValueError(f"{nm} {f} differs from frequency_raman_transition_1m1_2m2 {self.p.frequency_raman_transition_1m1_2m2}: update the in-file value on purpose")
        self.kind_cells = [int(c[0]) for c in CELLS]
        self.fcenter_cells = [float(c[1]) for c in CELLS]
        self.fstart_cells = [float(c[1] - c[2] / 2.) for c in CELLS]
        self.width_cells = [float(c[2]) for c in CELLS]
        self.top_cells = [float(c[3]) for c in CELLS]
        self.nsteps_cells = [int(c[4]) for c in CELLS]
        self.frac_cells = [float(c[5]) for c in CELLS]
        self.blast_cells = [int(c[6]) for c in CELLS]
        vals = np.concatenate([np.full(int(c[7]), float(i)) for i, c in enumerate(CELLS)])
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
    def sweep_ftw(self, t, f_start, f_end, n_steps, off):
        """Upward sweep of the two-photon frequency by stepping ONE DDS (dds0) with host-precomputed FTWs. Per step ONE call,
        dds0.dds_device.set_mu(ftw, pow, asf, PHASE_MODE_CONTINUOUS) (AD9910 write64 + IO update), then delay(dt). The RF switch goes on once and off
        once. pow and asf are the ones RamanBeamPair.set left on dds0 (sqrt-scale 1 for the PID pair: the same asf at every frequency)."""
        self.raman.set(phase_mode=0)                           # continuous phase, as RamanBeamPair.sweep
        self.raman.set(frequency_transition=f_start)           # normal path: both DDS at the sweep's start (dds1 stays there)
        asf0 = self.raman.dds0._asf
        pow0 = self.raman.dds0._pow
        dt = t / n_steps
        self.raman.on()
        for i in range(n_steps):
            self.raman.dds0.dds_device.set_mu(ftw=self.ftw_flat[off + i], pow_=pow0, asf=asf0,
                                              phase_mode=ad9910.PHASE_MODE_CONTINUOUS)
            delay(dt)
        self.raman.off()
        # the host-side caches follow the hardware (prep_raman re-inits next shot anyway)
        self.raman.frequency_transition = f_end
        self.raman.dds0._ftw = self.ftw_flat[off + n_steps - 1]
        self.raman.dds0.frequency = self.raman.dds0.dds_device.ftw_to_frequency(self.ftw_flat[off + n_steps - 1])

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        kind = self.kind_cells[cell]
        f_center = self.fcenter_cells[cell]
        f_start = self.fstart_cells[cell]
        width = self.width_cells[cell]
        t_op = self.top_cells[cell]
        n_steps = self.nsteps_cells[cell]
        frac = self.frac_cells[cell]
        blast = self.blast_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(kind), 1)
        self.data.cell_applied.put_data((f_center - self.p.frequency_f2m2_search_center) * 1.e-3, 2)
        self.data.cell_applied.put_data(float(blast), 3)
        self.data.cell_applied.put_data(frac, 4)
        self.data.cell_applied.put_data(width * 1.e-3, 5)
        self.data.cell_applied.put_data(t_op * 1.e6, 6)
        self.data.cell_applied.put_data(float(n_steps), 7)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        # parked (>= 1 MHz from every cell's frequencies) with the RF switch off until the operation (P1); power as the cell's; before the reads (96969)
        self.prep_raman(frequency_transition=self.p.frequency_f2m2_park, fraction_power=frac)
        vb = self.far_reads(self.data.apd_far_before)         # all |1,-1>
        delay(self.p.t_slack_before_switch)
        delay(self.p.t_before_op)                             # fixed pre-operation hold, common to every cell (parked)
        t_op0 = now_mu()
        if kind == 1:
            self.sweep_ftw(t_op, f_start, f_center + width / 2., n_steps, self.ftw_off_cells[cell])   # upward; ends with the Raman switch off
        elif kind == 2:
            self.raman.set(frequency_transition=f_center)     # one write after the parked delay
            self.raman.pulse(self.p.t_raman_pulse_f2m2)
        else:
            delay(t_op)                                       # blank: no Raman light
        t_op1 = now_mu()                                      # measured duration of the operation (R1)
        if kind == 1:
            if width > 400.e3:
                aprint("SLACK_AFTER_WIDE", self.core.mu_to_seconds(now_mu() - self.core.get_rtio_counter_mu()) * 1.e6)
            else:
                aprint("SLACK_AFTER_SEG", self.core.mu_to_seconds(now_mu() - self.core.get_rtio_counter_mu()) * 1.e6)
        aprint("OPDUR_US", cell, kind, self.core.mu_to_seconds(t_op1 - t_op0) * 1.e6)
        self.ttl.raman_shutter.off()
        delay(self.p.t_slack_before_switch)

        # state-selective removal of |2,-2>, light off while the set point and detuning are set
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
            self.raman.off()                      # the Raman RF switch (neither cleanup path closes it)
            self.reset_coils()
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
