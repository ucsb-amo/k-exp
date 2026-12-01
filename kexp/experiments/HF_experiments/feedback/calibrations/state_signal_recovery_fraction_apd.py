from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
import numpy as np

# Follow-up to the dark-wait run 96980 (gate GATE_DARK_WAIT_READ.md, tests (a) and (b)):
#   (a) does the |1,0> far-read signal deficit after a 0.3 ms dark wait recover after a 30 ms hold back in |1,-1>?
#   (b) how does the deficit after 0.3 ms scale with the |1,0> fraction p = sin^2(theta/2) (no return pulse)?
# Plan (predictions and reading rule, written before data):
#   C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\recovery_fraction_plan.md
# cells: (pulse area as a fraction of the pi pulse, dark wait s, return pulse 0/1, hold after return s, shots)
CELLS = [(0.,    0.3e-3, 0, 0.,     14),   # 0 up, no hold        (also p = 0 for (b))
         (0.,    0.3e-3, 0, 25.e-3,  7),   # 1 up, 25 ms hold
         (0.,    0.3e-3, 0, 35.e-3,  7),   # 2 up, 35 ms hold
         (1.,    0.3e-3, 1, 0.,     14),   # 3 down: pi, 0.3 ms, pi; no hold   (repeats 96980's 0.3 ms point)
         (1.,    0.3e-3, 1, 25.e-3,  7),   # 4 down: pi, 0.3 ms, pi; 25 ms hold
         (1.,    0.3e-3, 1, 35.e-3,  7),   # 5 down: pi, 0.3 ms, pi; 35 ms hold
         (1./3., 0.3e-3, 0, 0.,     14),   # 6 p = 0.25, no return
         (1./2., 0.3e-3, 0, 0.,     28),   # 7 p = 0.50, no return (double weight: the deciding cell)
         (2./3., 0.3e-3, 0, 0.,     14),   # 8 p = 0.75, no return
         (1.,    0.3e-3, 0, 0.,     14),   # 9 p = 1, no return
         (1.,    0.,     0, 0.,     14)]   # 10 p = 1, no return, no wait (label: extra 0.3 ms vs cell 9)
# gate GATE_RECOVERY_FRACTION.md C3: the hold cells are split 25 / 35 ms (7 + 7) so a recovery can be checked at two
# hold times (an undamped motion is sampled at one fixed phase per hold time).
T_HOLD = 0.300
N_FAR = 40


class state_signal_recovery_fraction_apd(EnvExperiment, Base, HoldPostEvap):
    """Far-read signal of atoms put in |1,0> for a 0.3 ms dark wait: (a) recovery after a 25 / 35 ms hold back in |1,-1>,
    (b) scaling with the |1,0> fraction (theta pulse, no return). Counted on the APD with the far-detuned read before
    and after in every shot (2026-11-25; follow-up to 96980).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (midpoint - 1.5 GHz) + far set point 2.0 V;
    HF tweezer BEC + 300 ms hold; prep_raman; N_FAR far reads -> data.apd_far_before (all |1,-1>); 30 us slack;
    the cell's Raman pulse (area frac x pi: t = frac * t_raman_pi_pulse + t_raman_pulse_offset; none for frac 0);
    5 us + the cell's dark wait + 5 us, no imaging light; return cells: the same pulse again (pi back to |1,-1>);
    raman shutter off; the cell's hold (tweezer on, dark); to_far (same detuning); N_FAR far reads ->
    data.apd_far_after; 30 us slack; resonant blast (1 ms, tweezer on) and N_FAR far reads with no atoms ->
    data.apd_far_fastref; dark read; tweezer off. Survival per shot = (ref - after) / (ref - before).
    11 cells, 140 shots + 3 warm-ups, ~11.5 min.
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
        self.p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block, before DAC/DDS writes (B1's value)
        for det in [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far]:
            N = self.imaging._N_beatref_mult
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.frac_cells = [float(c[0]) for c in CELLS]
        self.t_pulse_cells = [float(c[0] * self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset) if c[0] > 0. else 0.
                              for c in CELLS]
        self.wait_cells = [float(c[1]) for c in CELLS]
        self.ret_cells = [int(c[2]) for c in CELLS]
        self.hold_cells = [float(c[3]) for c in CELLS]
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        vals = np.concatenate([np.full(int(c[4]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(5)   # [cell, area frac, wait us, return, hold ms]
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
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        frac = self.frac_cells[cell]
        t_pulse = self.t_pulse_cells[cell]
        t_wait = self.wait_cells[cell]
        ret = self.ret_cells[cell]
        t_hold = self.hold_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(frac, 1)
        self.data.cell_applied.put_data(t_wait * 1.e6, 2)
        self.data.cell_applied.put_data(float(ret), 3)
        self.data.cell_applied.put_data(t_hold * 1.e3, 4)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        self.prep_raman()
        self.far_reads(self.data.apd_far_before)         # number before (all |1,-1>)
        delay(self.p.t_slack_before_switch)
        if t_pulse > 0.:
            self.raman.pulse(t_pulse)
        delay(5.e-6)
        if t_wait > 0.:
            delay(t_wait)                                # dark: no imaging light, no detuning change
        delay(5.e-6)
        if ret == 1:
            self.raman.pulse(t_pulse)                    # back to |1,-1>
        self.ttl.raman_shutter.off()
        if t_hold > 0.:
            delay(t_hold)                                # dark hold in the trap

        self.to_far(50.e-6)
        self.far_reads(self.data.apd_far_after)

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
