from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

T_HOLD = 0.300          # s after evaporation, painting ramp-off included (0 = no hold)
DF_FAR = -1.e9          # Hz, read detuning relative to p.frequency_detuned_hf_midpoint (red)


class apd_total_n_far_detuned(EnvExperiment, Base):
    """Total atom number read on the APD far red of the HF midpoint, first
    pass: APD signal vs imaging PID set point (2026-11-23, user request).

    Idea (user, 2026-11-23): read the total atom number in every shot with the
    imaging light ~1 GHz red of the midpoint lock point, where both spin states
    shift the phase with the same sign (the midpoint read is the spin-resolved
    one), right after the atom preparation + settle hold. Later test, once this
    one has chosen a set point: after the far reads, step the detuning and the
    PID set point back to the midpoint values used for the phase-contrast
    spin-resolved reads (the servo's choice where the run uses the servo), wait
    the beat lock jump settle time + 25 us, and do the spin reads.

    This run: no Raman pulse (atoms as evaporated, |1,-1>), so it measures the
    far-detuned signal size and per-read decay vs set point, not yet its
    dependence on N or on spin.

    From apd_red_detuned_readout.py (run 90241). Changes:
      - detuning fixed at frequency_detuned_hf_midpoint + DF_FAR (-1 GHz), set
        at the start of the shot (seconds before the reads, so the lock and the
        power PID have settled); the 96794 atom-jump run parked here.
      - optional settle hold after evaporation (T_HOLD, default 300 ms as the
        11-23 APD runs, e.g. 96802: 2 ms, the painting ramp-off, plain hold).
      - N_reads 10, reads t_pci_pulse + t_read_gap apart (as apd_red_detuned_loss).
      - feedback ExptParams (as the APD feedback runs).

    Per shot:
        N_reads reads with atoms      -> data.apd_atoms[0..N-1]
        tweezer off, t_atoms_gone
        N_reads reads without atoms   -> data.apd_empty[0..N-1]
        one read with no light        -> data.apd_dark
    Signal_k = apd_atoms[k] - apd_empty[k]. Its decline with k is a damage
    proxy only (lost, heated and pumped atoms all lower it); there is no camera
    (the Andor is blind with the APD stage in).

    End state: tweezer off in the kernel; cleanup_scan_kernel resets the coils
    after each shot and after an RTIOUnderflow. On any other exception run()'s
    handler resets the coils and turns the tweezer and imaging off before
    re-raising.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=3)

        self.p.t_pci_pulse = 5.e-6              # as the other APD readouts
        self.p.t_read_gap = 20.e-6              # end of one read to the start of the next
        self.p.t_atoms_gone = 8.e-3             # tweezer off -> no-atom reads
        self.p.N_reads = 10

        # settle hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if T_HOLD > 0. and self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # read detuning
        self.p.frequency_detuned_apd_far = self.p.frequency_detuned_hf_midpoint + DF_FAR
        self.check_beatlock_reachable(self.p.frequency_detuned_apd_far)

        # imaging PID set point (V). 90241 (10-30, 0.323 pi, 14 um spot) at -1000 MHz from the |1,-1> line, read 0
        # atoms - empty, read off its plot: ~ -2 / -6 / -33 / -43 mV at 0.2 / 0.4 / 0.8 / 1.6; 1.6 is the highest
        # run on record, 2.0 the user's 10-30 "~2 V PID" figure (the PID may rail below it: apd_empty shows the light)
        self.xvar('amp_imaging', np.array([0.4, 0.8, 1.2, 1.6, 2.0]))
        self.p.N_repeats = 12

        self.data.apd_atoms = self.data.add_data_container(self.p.N_reads)
        self.data.apd_empty = self.data.add_data_container(self.p.N_reads)
        self.data.apd_dark = self.data.add_data_container(1)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as beatlock_feed_forward_atom_jump.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[far read] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

    @kernel
    def read_block(self, container):
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        for i in range(self.p.N_reads):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += step
            at_mu(t)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_apd_far)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask,
                                         dimension=self.p.dimension_slm_mask)
        self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers()
        if self.p.t_hold_post_evap > 0.:
            delay(2.e-3)
            self.ramp_down_painting()          # 45 ms
            delay(self.p.t_hold_plain)
        delay(1.e-3)

        self.read_block(self.data.apd_atoms)
        delay(10.e-6)

        self.tweezer.off()
        delay(self.p.t_atoms_gone)

        self.read_block(self.data.apd_empty)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)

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
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
