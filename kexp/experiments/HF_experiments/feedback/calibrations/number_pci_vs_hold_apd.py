from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap


class number_pci_vs_hold_apd(EnvExperiment, Base, HoldPostEvap):
    """Far-detuned APD "number PCI" signal vs the post-evaporation hold
    (2026-11-23, user request): the APD half of the calibration against Andor
    atom number; the partner is number_pci_vs_hold_andor.py (same hold array
    and hold kernel, from number_pci_hold.py). The APD pickoff blinds the Andor,
    so the two are separate runs.

    From apd_total_n_far_detuned.py (run 96808). Changes:
      - detuning p.frequency_detuned_imaging_hf_far (-2019.5 MHz, midpoint
        - 1.5 GHz) and set point p.amp_imaging_hf_far (2.0 V), both fixed.
      - xvar t_hold_post_evap (0 .. 600 ms, number_pci_hold.HOLDS) instead of
        amp_imaging; the hold is the shared kernel hold_post_evap.
      - 8 repeats (64 shots), 3 warm-ups.
    Reads as the template: N_reads 10 of 5 us, 20 us gap, tweezer off,
    t_atoms_gone, 10 empty reads, one dark.

    Per shot: data.apd_atoms[0..9], data.apd_empty[0..9], data.apd_dark.
    Signal_k = apd_atoms[k] - apd_empty[k].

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

        # read detuning and set point (p.frequency_detuned_imaging_hf_far / amp_imaging_hf_far,
        # expt_params.py): fixed, the same for every shot
        self.check_beatlock_reachable(self.p.frequency_detuned_imaging_hf_far)

        # post-evaporation hold, shared with the Andor run
        self.add_hold_xvar()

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

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_imaging_hf_far)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask,
                                         dimension=self.p.dimension_slm_mask)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        self.prepare_hf_tweezers()
        self.hold_post_evap()                  # shared hold, ends with the common 1 ms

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
