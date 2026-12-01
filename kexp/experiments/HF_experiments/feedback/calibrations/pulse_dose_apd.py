from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
from kexp.calibrations.beatlock import beatlock_settle_time
from kexp.util.artiq.async_print import aprint
import numpy as np

# Imaging-pulse loss spectrum, each state, FRESH cloud, short time in |1,0> (2026-11-25; user's request: more
# resolution around a possible molecular-association line red of the |1,-1> line, and the scan extended blue).
# The light's power and detuning are set while the atoms are still in |1,-1>; then (|1,0> cells) pi, the pulses packed
# into a fixed slot, pi back. So |1,0> atoms spend only ~0.1 ms in |1,0>, identical in every cell and in the no-light
# control, and the dark-time drop (96980) is common to all |1,0> cells.
# Plan (predictions and reading rules, written before data):
#   C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\pulse_spectrum_plan.md
# --- run-specific cells -------------------------------------------------------------------------------------------
# DOSE scan: loss per pulse at the far counting read (-2019.5 MHz, 2.0 V), at -1019.5 MHz and at the midpoint
# (-519.5 MHz), both 0.20 V. Pulses 15 us apart. |1,-1> slot = the pulses; |1,0> cells share one fixed 0.3 ms slot.
# cells: (detuning Hz, set point V, pulses, pulse spacing s, slot s, state 0 |1,-1> / 1 |1,0>, shots)
SPACING = 15.e-6
SLOT_DOWN = 20 * SPACING
N_PER = 8
N_CONTROL = 16
CELLS = [(-2019.5e6, 0.20, 0, SPACING, 0., 0, N_CONTROL),                 # |1,-1> no-light control
         (-2019.5e6, 0.20, 0, SPACING, SLOT_DOWN, 1, N_CONTROL)]          # |1,0> no-light control, same slot
for _d, _a, _ns in ((-2019.5e6, 2.00, (10, 20, 40, 80)), (-1019.5e6, 0.20, (10, 20, 40, 80)), (-519.5e6, 0.20, (2, 5, 10, 20))):
    for _n in _ns:
        CELLS.append((_d, _a, _n, SPACING, _n * SPACING, 0, N_PER))
for _d, _a in ((-2019.5e6, 2.00), (-519.5e6, 0.20)):
    for _n in (2, 5, 10, 20):
        CELLS.append((_d, _a, _n, SPACING, SLOT_DOWN, 1, N_PER))
# ------------------------------------------------------------------------------------------------------------------
T_HOLD = 0.300
N_FAR = 40


class pulse_dose_apd(EnvExperiment, Base, HoldPostEvap):
    """DOSE: far-read signal after imaging-light pulses, atoms in |1,-1> or |1,0> during the pulses, fresh cloud,
    short fixed |1,0> window (2026-11-25).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (midpoint - 1.5 GHz) + far set point 2.0 V;
    HF tweezer BEC + 300 ms hold; prep_raman; N_FAR far reads -> data.apd_far_before (all |1,-1>); 30 us slack; the
    cell's set point and detuning step (settled, atoms still in |1,-1>); |1,0> cells: pi; 2 us; the cell's pulses
    (5 us each, at the cell's spacing) inside the cell's fixed slot; 2 us; |1,0> cells: pi back; raman shutter off;
    to_far (settled); N_FAR far reads -> data.apd_far_after; 30 us slack; resonant blast (1 ms, tweezer on) and N_FAR
    far reads with no atoms -> data.apd_far_fastref; dark read; tweezer off.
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
        self.p.t_img_pulse_loss = 5.e-6
        self.p.t_blast = 1.e-3
        self.p.t_atoms_gone = 8.e-3
        self.p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block (96969 underflowed with 20 us)
        self.det_cells = [float(c[0]) for c in CELLS]
        self.amp_cells = [float(c[1]) for c in CELLS]
        self.n_cells = [int(c[2]) for c in CELLS]
        self.space_cells_mu = [self.core.seconds_to_mu(c[3]) for c in CELLS]
        self.slot_cells_mu = [self.core.seconds_to_mu(c[4]) for c in CELLS]
        self.state_cells = [int(c[5]) for c in CELLS]
        N = self.imaging._N_beatref_mult
        f_far = self.imaging.imaging_detuning_to_beat_ref(self.p.frequency_detuned_imaging_hf_far) * N
        margins = []
        for c in CELLS:
            if c[2] * c[3] > c[4] + 1.e-9:
                raise ValueError(f"cell {c}: pulses do not fit the slot")
            f_off = self.imaging.imaging_detuning_to_beat_ref(c[0]) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {c[0]/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
            # steps beyond the settle calibration's range (96794/96797 to ~1.5 GHz) get extra margin
            margins.append(100.e-6 if abs(f_off - f_far) <= 1.5e9 else 200.e-6)
        for det in [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.margin_cells = margins
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        vals = np.concatenate([np.full(int(c[6]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(6)   # [cell, state, detuning MHz, set point V, pulses, slot us]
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
        det = self.det_cells[cell]
        amp = self.amp_cells[cell]
        npul = self.n_cells[cell]
        t_space = self.space_cells_mu[cell]
        t_slot = self.slot_cells_mu[cell]
        state = self.state_cells[cell]
        margin = self.margin_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(state), 1)
        self.data.cell_applied.put_data(det * 1.e-6, 2)
        self.data.cell_applied.put_data(amp, 3)
        self.data.cell_applied.put_data(float(npul), 4)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_slot) * 1.e6, 5)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        self.prep_raman()                                # before the reads (96969)
        vb = self.far_reads(self.data.apd_far_before)         # all |1,-1>
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(amp)                      # light off; atoms still in |1,-1>
        self.imaging.step_detuning(det, margin)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)  # to |1,0>
        delay(2.e-6)
        t1 = now_mu()
        t = t1
        for i in range(npul):
            self.imaging.pulse(self.p.t_img_pulse_loss)
            t += t_space
            at_mu(t)
        at_mu(t1 + t_slot)                               # fixed slot, whatever the number of pulses
        delay(2.e-6)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)  # back to |1,-1>
        self.ttl.raman_shutter.off()

        self.to_far(margin)
        va = self.far_reads(self.data.apd_far_after)

        # fast reference: resonant blast (tweezer on), then far reads with no atoms
        delay(self.p.t_slack_before_switch)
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
        aprint("PSHOT", cell, state, (vr - vb) * 1.e3, (vr - va) * 1.e3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.raman.off()
            self.reset_coils()
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
