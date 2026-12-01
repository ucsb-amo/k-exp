from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
import numpy as np

# Same cells as imaging_pulse_state_loss.py (run 96943, whose Andor counts are INVALID: the pulse light reached the
# Andor sensor before the image). Here the atom number is counted on the APD by the far read, before and after the
# pulses in the same shot, so each shot gives its own survival ratio (N fluctuations cancel).
CELLS = [(-2019.5e6, 0.20, 0),          # 0 control: no pulses
         (-2019.5e6, 2.00, 20),         # 1 far read as used in the per-shot runs
         (-2019.5e6, 0.20, 20),
         (-1019.5e6, 0.20, 20),
         (-720.e6, 0.20, 20),
         (-620.e6, 0.20, 20),
         (-519.5e6, 0.20, 20),          # midpoint (the spin read)
         (-400.e6, 0.20, 20),
         (-300.e6, 0.20, 20),
         (-219.5e6, 0.20, 20)]
STATES = [0, 1]           # 0 up |1,-1> (no Raman pulse), 1 down |1,0> (pi, pulses, pi back)
N_REP = 6
T_HOLD = 0.300
N_FAR = 40


class imaging_pulse_state_loss_apd(EnvExperiment, Base, HoldPostEvap):
    """Loss of |1,0> ("down") vs |1,-1> ("up") atoms from imaging-light pulses vs the pulses' detuning, counted on
    the APD with the far-detuned number read before and after the pulses in every shot (2026-11-24; replaces the
    Andor version, run 96943, whose counts are invalid: pulse light exposed the Andor before its image).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (midpoint - 1.5 GHz) + far set point 2.0 V;
    HF tweezer BEC + 300 ms hold; prep_raman; N_FAR far reads -> data.apd_far_before (all atoms |1,-1>); state:
    up = no pulse, down = pi (t_raman_pi_pulse + t_raman_pulse_offset); the cell's pulses (5 us, 30.672 us apart) at
    the cell's detuning and set point; down: pi back to |1,-1>; far detuning + far set point (settled), N_FAR far reads
    -> data.apd_far_after; resonant blast (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref
    (the reference for both blocks; ~3-5 ms after the first block, see 96830); tweezer off, dark read.
    Survival per shot = (after - ref) / (before - ref). 10 cells x 2 states x 6 = 120 shots + 3 warm-ups, ~11 min.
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
        self.p.t_step_pulses_mu = 30672
        self.p.t_blast = 1.e-3
        self.p.t_atoms_gone = 8.e-3
        self.p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block, before DAC/DDS writes (B1's value)
        self.det_cells = [float(c[0]) for c in CELLS]
        self.amp_cells = [float(c[1]) for c in CELLS]
        self.n_cells = [int(c[2]) for c in CELLS]
        for det in sorted(set(self.det_cells)) + [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far]:
            N = self.imaging._N_beatref_mult
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        vals = np.repeat(np.array([2 * c + s for c in range(len(CELLS)) for s in STATES], dtype=float), N_REP)
        self.p.cell_state = 0.
        self.xvar('cell_state', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(4)   # [cell, state, n pulses, detuning MHz]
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
        cs = int(self.p.cell_state + 0.5)
        cell = cs // 2
        state = cs - 2 * cell
        det = self.det_cells[cell]
        amp = self.amp_cells[cell]
        npul = self.n_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(state), 1)
        self.data.cell_applied.put_data(float(npul), 2)
        self.data.cell_applied.put_data(det * 1.e-6, 3)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        # prep_raman BEFORE the reads, as in number_and_contrast_per_shot (96823): after it the blocking APD reads
        # leave little RTIO slack, and prep_raman's DDS writes underflowed there (run 96969, -1.7 us).
        self.prep_raman()
        self.far_reads(self.data.apd_far_before)         # number before (all |1,-1>)
        delay(self.p.t_slack_before_switch)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)
        delay(5.e-6)

        self.imaging.set_power(amp)
        self.imaging.step_detuning(det, 50.e-6)
        t = now_mu()
        for i in range(npul):
            self.imaging.pulse(self.p.t_img_pulse_loss)
            t += self.p.t_step_pulses_mu
            at_mu(t)
        delay(5.e-6)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)  # back to |1,-1>
        self.ttl.raman_shutter.off()

        self.to_far(50.e-6)
        self.far_reads(self.data.apd_far_after)          # number after (all |1,-1> again)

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
