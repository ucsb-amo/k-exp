from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

N_REPEATS = 20          # x 2 arms = 40 shots (~3-4 min + 3 warm-ups)
T_HOLD = 0.300          # as number_and_contrast_per_shot.py
N_FAR = 5               # as number_and_contrast_per_shot.py
N_MID = 20              # midpoint reads, at that file's train spacing


class apd_background_trap_on_off(EnvExperiment, Base):
    """No-atom APD background with the tweezer off vs back on at the
    evaporation end point (user request 2026-11-23: "run a quick experiment in
    a gap to see if this matters to APD background signal with no atoms"), for
    the background reads of number_and_contrast_per_shot.py.

    Per shot (atoms prepared as there, so the tweezer and imaging history is the
    same; no Raman):
      1. no atoms: midpoint, imaging servo (p.imaging_lightshift_servo_hz); its
         set point is used for the midpoint reads.
      2. far detuning p.frequency_detuned_imaging_hf_far, set point p.amp_imaging_hf_far.
      3. SLM phase spot, prepare_hf_tweezers(), 2 ms, painting ramp-off,
         plain hold to T_HOLD, warmup_imaging().
      4. tweezer off, t_atoms_gone (8 ms).
      5. block A, tweezer OFF in both arms: N_FAR far reads (25 us apart),
         set point + step to the midpoint (+25 us), N_MID midpoint reads
         (30.672 us apart), one dark read.
      6. arm bg_trap_on = 1: tweezer back on at the evaporation end point
         (PID1 to 0.16 V, PID2 from its evap-2 start to 0.85 V, painting at
         the level of the reads); arm 0: nothing. A fixed window in both arms.
      7. block B: set point + step to far (+1 ms), the same reads as block A.
      8. tweezer off, imaging off.
    The effect of the trap is (B - A) in arm 1 minus (B - A) in arm 0, per read.
    Containers: apd_far_a/b, apd_mid_a/b, apd_dark_a/b; tweezer PDs
    pd_tweezer_atoms (before tweezer off), pd_tweezer_a, pd_tweezer_b.

    End state: tweezer and imaging off in the kernel; cleanup_scan_kernel (after
    every shot and after an RTIOUnderflow) resets the coils and turns the 1064,
    imaging and Raman RF off and the Raman shutter. Any other exception:
    cleanup_abort_kernel (Base's safe state plus imaging and Raman RF off), then
    run()'s handler resets the coils and turns the tweezer, imaging, Raman RF and
    the Raman shutter off before re-raising.
    """
    # Audit notes (2026-11-23, written offline; never run when this was written):
    #  Midpoint reads at the servo's set point (the servo costs ~4 ms a shot), not a fixed 0.257 V, so the
    #  light level is the one number_and_contrast_per_shot.py reads at.
    #  No Raman pulses (no prep_raman): this checks the tweezer only. The midpoint reads keep that file's
    #  30.672 us spacing with the pulse time left empty.
    #  Block A is the in-shot trap-off reference; arm 0's B - A measures what the second block changes
    #  without the trap (read count, the far set point set ms before vs. seconds before, drift).
    #  Hardware: imaging DDS + PID set point + beat ref + feed-forward DAC; tweezer AWG / PID1 / PID2 /
    #  painting DAC (library evaporation, then with no atoms PID1 0.16 V and PID2 0.85 V, levels of every
    #  shot); coils as prepare_hf_tweezers; SLM phase spot; APD stage IN (cameras.apd); no camera frames.

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      save_on_underflow=True,
                      warmup_shots=3)

        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("imaging_lightshift_servo_hz must be > 0: the midpoint reads use the servo's set point")
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor

        # reads (as number_and_contrast_per_shot.py)
        self.p.t_pci_pulse = 5.e-6
        self.p.t_read_gap = 20.e-6
        self.p.N_far = N_FAR
        self.p.N_mid = N_MID
        self.p.t_step_train_mu = int64(30672)
        self.p.t_detuning_switch_margin = 25.e-6
        self.p.t_bg_far_switch_margin = 1.e-3
        self.p.t_slack_before_switch = 30.e-6
        self.p.t_atoms_gone = 8.e-3

        # hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # trap re-enable (as number_and_contrast_per_shot.py)
        self.p.t_bg_pid1_ramp = 20.e-3
        self.p.t_bg_pid2_ramp = 20.e-3
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3

        self.p.bg_trap_on = 0
        self.xvar('bg_trap_on', np.array([0, 1]))
        self.p.N_repeats = N_REPEATS

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        self.data.apd_far_a = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid_a = self.data.add_data_container(self.p.N_mid)
        self.data.apd_dark_a = self.data.add_data_container(1)
        self.data.apd_far_b = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid_b = self.data.add_data_container(self.p.N_mid)
        self.data.apd_dark_b = self.data.add_data_container(1)
        # step_detuning waits (s): [0] block A far -> midpoint, [1] block B far -> midpoint
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_b = self.data.add_data_container(1)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        self.data.paint_v_at_reads = self.data.add_data_container(1)
        self.data.pd_tweezer_atoms = self.data.add_data_container(2)   # (PID1 PD, PID2 PD) before tweezer off
        self.data.pd_tweezer_a = self.data.add_data_container(2)
        self.data.pd_tweezer_b = self.data.add_data_container(2)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as apd_total_n_far_detuned.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[apd background] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

    @kernel
    def far_reads(self, container):
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        for i in range(self.p.N_far):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += step
            at_mu(t)

    @kernel
    def mid_reads(self, container):
        t = now_mu()
        for k in range(self.p.N_mid):
            at_mu(t)
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=k)
            t += self.p.t_step_train_mu
        at_mu(t)

    @kernel
    def switch_to_mid(self, v_servo, idx):
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(v_servo)
        t_wait = self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint,
                                            self.p.t_detuning_switch_margin)
        self.data.t_wait_to_mid.put_data(t_wait, idx)

    @kernel
    def record_tweezer_pds(self, container):
        pd1, pd2 = self.tweezer.read_pds()
        delay(50.e-6)
        container.put_data(pd1, 0)
        container.put_data(pd2, 1)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        # 1. servo at the midpoint, no atoms
        self.core.break_realtime()
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, 1.e-3)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.imaging_lightshift_servo_hz)
        self.core.break_realtime()
        v_servo = self.imaging.dac_pid.v
        self.data.imaging_servo_frac_err.put_data(frac_err)
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_t_integration.put_data(t_int)
        self.core.break_realtime()

        # 2. far detuning and set point
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        # 3. atoms, as number_and_contrast_per_shot.py (no Raman)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
        delay(2.e-3)
        self.ramp_down_painting()                 # 45 ms
        delay(self.p.t_hold_plain)
        self.warmup_imaging()
        delay(1.e-3)
        v_paint = self.tweezer.paint_amp_dac.v
        self.record_tweezer_pds(self.data.pd_tweezer_atoms)

        # 4. atoms gone
        self.tweezer.off()
        delay(self.p.t_atoms_gone)

        # 5. block A: tweezer off
        self.record_tweezer_pds(self.data.pd_tweezer_a)
        self.far_reads(self.data.apd_far_a)
        self.switch_to_mid(v_servo, 0)
        self.mid_reads(self.data.apd_mid_a)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark_a, t=self.p.t_pci_pulse, idx=0, dark=True)
        delay(50.e-6)

        # 6. the arm: tweezer back on at the evaporation end point, or not; same window
        t0 = now_mu()
        if self.p.bg_trap_on:
            self.tweezer.on(paint=True, v_awg_am=v_paint)
            self.tweezer.ramp(t=self.p.t_bg_pid1_ramp, v_start=0.,
                              v_end=self.p.v_pd_hf_tweezer_1064_rampdown_end,
                              paint=True, keep_trap_frequency_constant=False, v_awg_am_max=v_paint)
            self.tweezer.ramp(t=self.p.t_bg_pid2_ramp, v_start=self.p.v_pd2_bg_trap_start,
                              v_end=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
                              paint=True, keep_trap_frequency_constant=False, v_awg_am_max=v_paint,
                              low_power=True)
        at_mu(t0 + self.core.seconds_to_mu(self.p.t_bg_trap_window))

        # 7. block B
        self.record_tweezer_pds(self.data.pd_tweezer_b)
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        t_wait_far = self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far,
                                                self.p.t_bg_far_switch_margin)
        self.data.t_wait_to_far_b.put_data(t_wait_far)
        self.far_reads(self.data.apd_far_b)
        self.switch_to_mid(v_servo, 1)
        self.mid_reads(self.data.apd_mid_b)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark_b, t=self.p.t_pci_pulse, idx=0, dark=True)

        # 8. off
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        self.data.paint_v_at_reads.put_data(v_paint)
        delay(10.e-3)

    @kernel
    def cleanup_abort_kernel(self):
        """Base's safe state, then the imaging and Raman RF off (as FeedbackExpt)."""
        Base.cleanup_abort_kernel(self)
        try:
            self.core.break_realtime()
            self.raman.off()
            self.imaging.off()
        except:
            aprint("[apd background] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
            self.raman.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
