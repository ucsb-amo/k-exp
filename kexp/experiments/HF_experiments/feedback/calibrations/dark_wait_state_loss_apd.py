from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
import numpy as np

# Follow-up to run 96971 (imaging_pulse_state_loss_apd): there down/up far-read survival was ~0.4 at every far
# detuning, including -2 GHz at 0.20 V where the pulses scatter almost nothing. This test has NO imaging light
# between the two pi pulses: only a dark wait, so it separates "time in |1,0>" from a light effect.
# Plan (predictions and reading rule, written before data):
#   C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\dark_wait_plan.md
WAITS = [0., 0.1e-3, 0.3e-3, 0.6e-3, 1.2e-3]   # dark wait between the pi pulses (s), on top of a fixed 10 us
STATES = [0, 1]           # 0 up |1,-1> (no Raman pulse, same wait), 1 down |1,0> (pi, wait, pi back)
N_REP = 10
T_HOLD = 0.300
N_FAR = 40


class dark_wait_state_loss_apd(EnvExperiment, Base, HoldPostEvap):
    """Far-read signal survival of |1,0> ("down") vs |1,-1> ("up") after a DARK wait in the state, counted on the
    APD with the far-detuned number read before and after in every shot (2026-11-25; follow-up to 96971).

    Per shot (APD stage in, SLM phase spot as the APD runs): far detuning (midpoint - 1.5 GHz) + far set point 2.0 V;
    HF tweezer BEC + 300 ms hold; prep_raman; N_FAR far reads -> data.apd_far_before (all atoms |1,-1>); 30 us slack;
    state: up = no Raman pulse, down = pi (t_raman_pi_pulse + t_raman_pulse_offset); 5 us + the cell's dark wait
    + 5 us with no imaging light and no detuning change; down: pi back to |1,-1>; raman shutter off; to_far (same
    detuning, as in 96971's post-pulse step); N_FAR far reads -> data.apd_far_after; 30 us slack; resonant blast
    (1 ms, tweezer on) and N_FAR far reads with no atoms -> data.apd_far_fastref; dark read; tweezer off.
    Survival per shot = (ref - after) / (ref - before). 5 waits x 2 states x 10 = 100 shots + 3 warm-ups, ~8.5 min.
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
        self.wait_cells = [float(w) for w in WAITS]
        for det in [self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far]:
            N = self.imaging._N_beatref_mult
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        vals = np.repeat(np.array([2 * c + s for c in range(len(WAITS)) for s in STATES], dtype=float), N_REP)
        self.p.cell_state = 0.
        self.xvar('cell_state', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.wait_applied = self.data.add_data_container(3)   # [cell, state, dark wait us]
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
        t_wait = self.wait_cells[cell]
        self.data.wait_applied.put_data(float(cell), 0)
        self.data.wait_applied.put_data(float(state), 1)
        self.data.wait_applied.put_data(t_wait * 1.e6, 2)

        self.integrator.init()
        self.core.break_realtime()
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_post_evap()
        self.prep_raman()
        self.far_reads(self.data.apd_far_before)         # number before (all |1,-1>)
        delay(self.p.t_slack_before_switch)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)
        delay(5.e-6)
        if t_wait > 0.:
            delay(t_wait)                                # dark: no imaging light, no detuning change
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
