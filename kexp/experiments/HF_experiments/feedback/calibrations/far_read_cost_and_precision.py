from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

# far-read arms: (number of reads, read length in s, light on). Arm 0 keeps the read loop, the
# integrator windows and the timing of arm 1 but integrates with no imaging light (dark=True).
FAR_ARMS = [(10, 5.e-6, False),     # 0: far reads OFF (no light), timing as arm 1
            (10, 5.e-6, True),      # 1: 10 x 5 us
            (40, 5.e-6, True),      # 2: 40 x 5 us
            (10, 20.e-6, True),     # 3: 10 x 20 us
            (10, 5.e-6, True)]      # 4: 10 x 5 us RIGHT AFTER the state pulse, no midpoint reads (run 96824: far response
                                    #    after the midpoint reads was 38 mV up vs 12 mV down; the first far read 49 mV up)
ARM_AFTER = [0, 0, 0, 0, 1]         # 1: far block after the Raman pulse instead of before it
N_FAR_MAX = 40          # container size
T_FAR_WINDOW = 1.0e-3   # every arm's far block lasts this long (reads, then waiting), start of block to end
STATES = [0, 1]         # 0 up (no pulse), 1 down (pi)
N_REP = 16              # shots per (arm, state) cell (written into the xvar values, N_repeats = 1)
T_HOLD = 0.300          # s after evaporation, painting ramp-off included
N_MID = 5               # midpoint reads after the state-preparation pulse
BG_TRAP_ON = 1          # 1: tweezer back on at the evaporation end point for the background reads; 0: off


class far_read_cost_and_precision(EnvExperiment, Base):
    """Does the far-detuned number read cost APD contrast, and how precise is it? (user request 2026-11-24)

    As number_norm_histogram.py (same frame, same background), with one xvar, cell = 2 * far_arm +
    state, 10 cells x 16 repeats (written into the values, N_repeats = 1, shuffled): 160 shots +
    3 warm-ups, ~4.6 s each, ~13 min.
      far_arm 0: far reads OFF: same loop, same integrator windows, same timing, but no imaging
                 light (dark reads); the switch-back to the midpoint and the waits are unchanged
      far_arm 1: 10 reads x 5 us    (25 us start to start)
      far_arm 2: 40 reads x 5 us    (25 us start to start)
      far_arm 3: 10 reads x 20 us   (40 us start to start)
      far_arm 4: 10 reads x 5 us RIGHT AFTER the state's Raman pulse (0.1 us after it), NO midpoint
                 reads at all (apd_mid / apd_mid_empty keep their fill values), then the switch to the
                 midpoint as the other arms. Up (no pulse) vs down (pi) gives the far response per down
                 atom against per up atom; arm 1's far reads (before the pulse, all atoms |1,-1>) give the
                 reference. The background of this arm has the same pulse and far block, no atoms.
      state 0: up (no pulse), state 1: down (pi pulse, fraction 1 * t_raman_pi_pulse +
      t_raman_pulse_offset, the convention of number_and_contrast_per_shot.py).
    Every arm's far block is padded with waiting to the same T_FAR_WINDOW (1 ms from the first
    read), so the arms differ in the light only, not in the time from the far block to the
    midpoint reads. The far block of the background (no atoms) uses the shot's arm settings.
    The cell, its far-read settings and the programmed pulse -> data.cell_applied
    [arm, n reads, read length (s), light on (1/0), state, programmed pulse (s)]. Far reads beyond
    the arm's count in the 40-slot containers keep the container's fill value (not data).

    Per shot, in order: as number_norm_histogram.py steps 1-3; far block (arm settings) ->
    data.apd_far; set point back to the servo's value + step_detuning to the midpoint; the state's
    Raman pulse and N_MID = 5 midpoint reads -> data.apd_mid; tweezer off, t_atoms_gone, the
    tweezer back on at the evaporation end point (BG_TRAP_ON), the same far block / midpoint
    reads / one dark read with no atoms -> data.apd_far_empty, apd_mid_empty, apd_dark.

    Analysis: C:/lab/skynet_log/outputs/2026-11-23_22-02_apd_total_n/number_norm.py e2 <run id>.

    End state: as number_updown_rabi.py: tweezer, imaging and Raman RF off in the kernel;
    cleanup_scan_kernel (after every shot and after an RTIOUnderflow) closes the Raman shutter,
    resets the coils, turns the 1064 and the imaging and Raman RF off. Any other exception:
    cleanup_abort_kernel (Base's safe state plus imaging and Raman RF off), then run()'s handler
    resets the coils and turns the tweezer, imaging, Raman RF and the Raman shutter off before
    re-raising.
    """
    # Audit notes (written offline; never run when this was written): hardware as number_updown_rabi.py.
    # The only light the far block can add is the imaging DDS at the far detuning and p.amp_imaging_hf_far
    # inside integrated_imaging_pulse; arm 0 calls it with dark=True (the integration window runs with no
    # imaging pulse), so the far detuning and set point are still switched to and from as in the other arms.

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      save_on_underflow=True,
                      warmup_shots=3)

        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("imaging_lightshift_servo_hz must be > 0: this run uses the servo's set point")
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor   # record of what Base set

        # reads
        self.p.t_read_gap = 20.e-6                  # far reads: end of one to the start of the next
        self.p.t_far_window = T_FAR_WINDOW
        self.p.N_far_max = N_FAR_MAX
        self.p.N_mid = N_MID
        self.p.t_pci_pulse = 5.e-6                  # midpoint read length
        self.p.t_step_mid_mu = int64(30672)         # midpoint reads, start to start (8 ns grid)
        self.p.t_read_after_raman = 0.1e-6          # Raman pulse end -> first read
        self.p.t_detuning_switch_margin = 25.e-6    # on top of the calibrated beat lock settle (user)
        self.p.t_bg_far_switch_margin = 1.e-3       # background: midpoint -> far, no atoms, settled fully
        self.p.t_slack_before_switch = 30.e-6       # RTIO slack after a blocking read, before the DAC/DDS writes
        self.p.t_atoms_gone = 8.e-3

        # far-read arms (lists of floats / ints on the experiment, indexed in the kernel by the cell)
        self.arm_n = [int(a[0]) for a in FAR_ARMS]
        self.arm_t = [float(a[1]) for a in FAR_ARMS]
        self.arm_light = [1 if a[2] else 0 for a in FAR_ARMS]
        self.arm_after = list(ARM_AFTER)
        for k, a in enumerate(FAR_ARMS):
            n, t_read, _ = a
            if n > N_FAR_MAX:
                raise ValueError(f"far arm {k}: {n} reads exceed the {N_FAR_MAX}-slot container")
            if n * (t_read + self.p.t_read_gap) > T_FAR_WINDOW + 1.e-12:
                raise ValueError(f"far arm {k}: {n} reads of {t_read * 1e6:.0f} us do not fit {T_FAR_WINDOW * 1e3:.2f} ms")

        # hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # state preparation: up = no pulse, down = pi (fraction * t_pi + offset)
        self.p.t_raman_state_down = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        self.p.t_raman_pi_pulse_at_start = float(self.p.t_raman_pi_pulse)

        # background: tweezer back on at the evaporation end point
        self.p.bg_trap_on = BG_TRAP_ON
        self.p.t_bg_pid1_ramp = 20.e-3                       # 0 -> PID1 evap-1 end (0.16 V)
        self.p.t_bg_pid2_ramp = 20.e-3                       # PID2 from the library's evap-2 start to its end
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3   # fixed, both settings

        # scan: one cell index, cell = 2 * far_arm + state; repeats written into the values
        n_arms = len(FAR_ARMS)
        cells = np.arange(n_arms * len(STATES), dtype=float)
        self.p.cell = 0.
        self.xvar('cell', np.repeat(cells, N_REP))
        self.p.N_repeats = 1

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        # data
        self.data.apd_far = self.data.add_data_container(N_FAR_MAX)
        self.data.apd_mid = self.data.add_data_container(self.p.N_mid)
        self.data.apd_far_empty = self.data.add_data_container(N_FAR_MAX)
        self.data.apd_mid_empty = self.data.add_data_container(self.p.N_mid)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(7)
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_bg = self.data.add_data_container(1)
        self.data.t_switch_total = self.data.add_data_container(2)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        self.data.paint_v_at_reads = self.data.add_data_container(1)
        self.data.pd_tweezer_atoms = self.data.add_data_container(2)
        self.data.pd_tweezer_bg = self.data.add_data_container(2)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as apd_total_n_far_detuned.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[far-read cost] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

    @kernel
    def far_block(self, container, n, t_read, dark):
        """n reads of t_read, (t_read + gap) start to start, then wait to the common window."""
        t_start = now_mu()
        step = self.core.seconds_to_mu(t_read + self.p.t_read_gap)
        t = t_start
        for i in range(n):
            self.integrated_imaging_pulse(container, t=t_read, idx=i, dark=dark)
            t += step
            at_mu(t)
        at_mu(t_start + self.core.seconds_to_mu(self.p.t_far_window))

    @kernel
    def mid_reads(self, container, t_pulse):
        """The state-preparation pulse, then N_mid midpoint reads 30.672 us apart."""
        self.raman.pulse(t_pulse)
        delay(self.p.t_read_after_raman)
        t = now_mu()
        for i in range(self.p.N_mid):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += self.p.t_step_mid_mu
            at_mu(t)

    @kernel
    def switch_to_mid(self, v_servo, idx):
        delay(self.p.t_slack_before_switch)
        t0 = now_mu()
        self.imaging.set_power(v_servo)
        t_wait = self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint,
                                            self.p.t_detuning_switch_margin)
        self.data.t_wait_to_mid.put_data(t_wait, idx)
        self.data.t_switch_total.put_data(self.core.mu_to_seconds(now_mu() - t0), idx)

    @kernel
    def record_tweezer_pds(self, container):
        pd1, pd2 = self.tweezer.read_pds()
        delay(50.e-6)
        container.put_data(pd1, 0)
        container.put_data(pd2, 1)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        # the cell: far arm and prepared state
        cell = int(self.p.cell)
        arm = cell // 2
        state = cell - 2 * arm
        n_far = self.arm_n[arm]
        t_far = self.arm_t[arm]
        dark_far = self.arm_light[arm] == 0
        after = self.arm_after[arm]
        t_prep = 0.
        if state == 1:
            t_prep = self.p.t_raman_state_down
        self.data.cell_applied.put_data(float(arm), 0)
        self.data.cell_applied.put_data(float(n_far), 1)
        self.data.cell_applied.put_data(t_far, 2)
        self.data.cell_applied.put_data(float(self.arm_light[arm]), 3)
        self.data.cell_applied.put_data(float(state), 4)
        self.data.cell_applied.put_data(t_prep, 5)
        self.data.cell_applied.put_data(float(after), 6)

        # 1. servo at the midpoint, no atoms (as lightshift_ramsey_apd_servo.py)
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

        # 2. far detuning and set point, seconds before the reads (also in the no-light arm)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        # 3. atoms
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
        delay(2.e-3)
        self.ramp_down_painting()                 # 45 ms
        delay(self.p.t_hold_plain)                # plain hold, total T_HOLD
        self.warmup_imaging()
        self.prep_raman()
        v_paint = self.tweezer.paint_amp_dac.v
        self.record_tweezer_pds(self.data.pd_tweezer_atoms)

        if after == 1:
            # 4-6 (far-after arm): the state pulse, the far reads, then the midpoint setting; no midpoint reads
            self.raman.pulse(t_prep)
            delay(self.p.t_read_after_raman)
            self.far_block(self.data.apd_far, n_far, t_far, dark_far)
            self.switch_to_mid(v_servo, 0)
        else:
            # 4. far block (the arm's reads, or the same reads with no light)
            self.far_block(self.data.apd_far, n_far, t_far, dark_far)

            # 5. back to the midpoint and the servo's set point
            self.switch_to_mid(v_servo, 0)

            # 6. state preparation and the midpoint reads
            self.mid_reads(self.data.apd_mid, t_prep)

        # 7. background: same reads, no atoms
        delay(50.e-6)
        self.tweezer.off()
        delay(self.p.t_atoms_gone)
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
        self.record_tweezer_pds(self.data.pd_tweezer_bg)

        self.imaging.set_power(self.p.amp_imaging_hf_far)
        t_wait_far = self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far,
                                                self.p.t_bg_far_switch_margin)
        self.data.t_wait_to_far_bg.put_data(t_wait_far)
        if after == 1:
            self.raman.pulse(t_prep)
            delay(self.p.t_read_after_raman)
            self.far_block(self.data.apd_far_empty, n_far, t_far, dark_far)
            self.switch_to_mid(v_servo, 1)
        else:
            self.far_block(self.data.apd_far_empty, n_far, t_far, dark_far)
            self.switch_to_mid(v_servo, 1)
            self.mid_reads(self.data.apd_mid_empty, t_prep)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)

        delay(50.e-6)
        self.ttl.raman_shutter.off()
        self.tweezer.off()
        self.imaging.off()
        self.raman.off()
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
            aprint("[far-read cost] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
