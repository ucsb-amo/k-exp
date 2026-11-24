from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

T_GRID = np.arange(0., 40.5, 1.) * 1.e-6    # Rabi grid, 41 points, as rabi_apd_hold300.py
N_REP_GRID = 3          # repeats of every grid point
N_EXTRA_ZERO = 6        # extra shots at t = 0 (all up: sets b_up = M / F) -> 9 in all
N_EXTRA_PI = 9          # shots at the params file's t_raman_pi_pulse (nearly all down: sets b_down)
T_HOLD = 0.300          # s after evaporation, painting ramp-off included
N_FAR = 5               # far-detuned number reads per read block
N_MID = 5               # midpoint reads after the one Raman pulse
FAR2_ON = 1             # 1: a second far read block after the midpoint reads (spin-weighted total check)
BG_TRAP_ON = 1          # 1: tweezer back on at the evaporation end point for the background reads; 0: off


class number_updown_rabi(EnvExperiment, Base):
    """One Raman pulse of length t_raman_pulse (scanned), read by the far-detuned
    total-number read (before the pulse) and the midpoint spin read (after it), to
    split the atoms into N_up and N_down (user request 2026-11-23).

    Per shot, in order (as number_and_contrast_per_shot.py up to step 5):
      1. no atoms: detuning to the HF midpoint (1 ms wait), then the imaging servo at
         p.imaging_lightshift_servo_hz; its set point -> data.imaging_servo_setpoint, kept for 5.
      2. detuning to p.frequency_detuned_imaging_hf_far, PID set point p.amp_imaging_hf_far.
      3. SLM phase spot, prepare_hf_tweezers(), 2 ms, painting ramp-off (45 ms), plain hold
         to T_HOLD, warmup_imaging(), prep_raman().
      4. N_FAR reads of 5 us, 25 us start to start -> data.apd_far (all atoms in |1,-1>).
      5. set point back to the servo's value, step_detuning to the midpoint (calibrated settle +
         25 us); the wait -> data.t_wait_to_mid[0].
      6. ONE Raman pulse of t_raman_pulse, 0.1 us, then N_MID midpoint reads, 30.672 us
         start to start -> data.apd_mid (as rabi_apd_hold300.py).
      7. (FAR2_ON) set point to the far value, step_detuning to the far detuning (calibrated
         settle + 25 us), N_FAR reads -> data.apd_far2 (the atoms are now spin mixed: a
         spin-weighted total; waits -> data.t_wait_to_far2[0]).
      8. tweezer off, t_atoms_gone, (BG_TRAP_ON) tweezer back on at the evaporation end point,
         then the same reads with no atoms: far (1 ms margin) -> data.apd_far_empty, midpoint
         with the same Raman pulse -> data.apd_mid_empty, (FAR2_ON) far -> data.apd_far2_empty,
         one dark read -> data.apd_dark; tweezer off.

    xvar t_raman_pulse: 0-40 us in 1 us steps, 3 repeats each, plus 6 extra shots at 0 and 9 at
    the params file's t_raman_pi_pulse (the extra shots set the two spin calibrations, see the
    analysis): 138 shots + 3 warm-ups, ~4.6 s each, ~11 min. All repeats are written out in the
    xvar values (N_repeats = 1) and shuffled, so the row -> t mapping is the xvar array itself.

    Analysis: C:/lab/skynet_log/outputs/2026-11-23_22-02_apd_total_n/updown_rabi.py <run id>.

    End state: as number_and_contrast_per_shot.py: tweezer, imaging and Raman RF off in the
    kernel; cleanup_scan_kernel (after every shot and after an RTIOUnderflow) closes the Raman
    shutter, resets the coils, turns the 1064 and the imaging and Raman RF off. Any other
    exception: cleanup_abort_kernel (Base's safe state plus imaging and Raman RF off), then
    run()'s handler resets the coils and turns the tweezer, imaging, Raman RF and the Raman
    shutter off before re-raising.
    """
    # Audit notes (2026-11-23, written offline; never run when this was written): hardware as
    # number_and_contrast_per_shot.py (imaging DDS + PID set point + beat ref DDS + feed-forward DAC;
    # Raman DDS pair and shutter; tweezer AWG / PID1 / PID2 / painting DAC with a short re-enable at the
    # evaporation end point and no atoms; coils as prepare_hf_tweezers; SLM phase spot; APD stage IN via
    # cameras.apd; no camera frames). The only sequence changes: one pulse + 5 midpoint reads replace the
    # 20-pulse train, and a second far block (FAR2_ON) follows the midpoint reads.
    #  The Raman pulse is the programmed length t_raman_pulse itself (as rabi_apd_hold300.py, no offset);
    #  the Rabi fit's dead time takes up the turn-on.
    #  The background midpoint block keeps the Raman pulse of the same length, so the RF switching and any
    #  pickup into the integrator window are the same as with atoms and subtract with them.
    #  Second far block: set_power then step_detuning, as switch_to_mid (same bus, no going back on the
    #  timeline). Between the last midpoint read and the first far2 read the atoms see no light.

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      save_on_underflow=True,
                      warmup_shots=3)

        # servo (expt_params_feedback: imaging_lightshift_servo_hz 30 kHz, frac_err_threshold_imaging_pid 0.02)
        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("imaging_lightshift_servo_hz must be > 0: this run uses the servo's set point")
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor   # record of what Base set

        # reads
        self.p.t_pci_pulse = 5.e-6
        self.p.t_read_gap = 20.e-6                  # far reads: end of one to the start of the next (25 us)
        self.p.N_far = N_FAR
        self.p.N_mid = N_MID
        self.p.far2_on = FAR2_ON
        self.p.t_step_mid_mu = int64(30672)         # midpoint reads, start to start (8 ns grid)
        self.p.t_read_after_raman = 0.1e-6          # Raman pulse end -> first read
        self.p.t_detuning_switch_margin = 25.e-6    # on top of the calibrated beat lock settle (user)
        self.p.t_bg_far_switch_margin = 1.e-3       # background: midpoint -> far, no atoms, settled fully
        self.p.t_slack_before_switch = 30.e-6       # RTIO slack after a blocking read, before the DAC/DDS writes
        self.p.t_atoms_gone = 8.e-3

        # hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # background: tweezer back on at the evaporation end point
        self.p.bg_trap_on = BG_TRAP_ON
        self.p.t_bg_pid1_ramp = 20.e-3                       # 0 -> PID1 evap-1 end (0.16 V)
        self.p.t_bg_pid2_ramp = 20.e-3                       # PID2 from the library's evap-2 start to its end
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3   # fixed, both settings

        # scan: the one Raman pulse length; repeats written into the values (N_repeats = 1)
        t_pi_cfg = float(self.p.t_raman_pi_pulse)
        vals = np.concatenate([np.repeat(T_GRID, N_REP_GRID), np.zeros(N_EXTRA_ZERO),
                               np.full(N_EXTRA_PI, t_pi_cfg)])
        self.p.t_raman_pulse = 0.
        self.p.t_raman_pi_pulse_at_start = t_pi_cfg     # the value the extra pi shots used
        self.xvar('t_raman_pulse', vals)
        self.p.N_repeats = 1

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        # data
        self.data.apd_far = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid = self.data.add_data_container(self.p.N_mid)
        self.data.apd_far2 = self.data.add_data_container(self.p.N_far)
        self.data.apd_far_empty = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid_empty = self.data.add_data_container(self.p.N_mid)
        self.data.apd_far2_empty = self.data.add_data_container(self.p.N_far)
        self.data.apd_dark = self.data.add_data_container(1)
        # step_detuning waits (s): [0] atoms far -> midpoint, [1] background far -> midpoint
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_bg = self.data.add_data_container(1)      # background shot start -> far
        self.data.t_wait_to_far2 = self.data.add_data_container(2)        # [0] atoms, [1] background: midpoint -> far
        self.data.t_switch_total = self.data.add_data_container(2)        # set point change -> first Raman pulse
        self.data.t_switch_far2 = self.data.add_data_container(2)         # set point change -> first far2 read
        # servo record (the set point itself is data.imaging_servo_setpoint, written by the servo)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        # tweezer state: painting DAC at the atom reads; (PID1 PD, PID2 PD) at the atom and background reads
        self.data.paint_v_at_reads = self.data.add_data_container(1)
        self.data.pd_tweezer_atoms = self.data.add_data_container(2)
        self.data.pd_tweezer_bg = self.data.add_data_container(2)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as apd_total_n_far_detuned.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[number+updown] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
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
        """The one Raman pulse, then N_mid midpoint reads 30.672 us apart (as rabi_apd_hold300.py)."""
        self.raman.pulse(self.p.t_raman_pulse)
        delay(self.p.t_read_after_raman)
        t = now_mu()
        for i in range(self.p.N_mid):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += self.p.t_step_mid_mu
            at_mu(t)

    @kernel
    def switch_to_mid(self, v_servo, idx):
        """Set point back to the servo's value, then the detuning to the
        midpoint with the calibrated settle + margin; records the waits."""
        delay(self.p.t_slack_before_switch)
        t0 = now_mu()
        self.imaging.set_power(v_servo)
        t_wait = self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint,
                                            self.p.t_detuning_switch_margin)
        self.data.t_wait_to_mid.put_data(t_wait, idx)
        self.data.t_switch_total.put_data(self.core.mu_to_seconds(now_mu() - t0), idx)

    @kernel
    def switch_to_far(self, idx):
        """Far set point, then the detuning to the far value with the calibrated settle + margin."""
        delay(self.p.t_slack_before_switch)
        t0 = now_mu()
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        t_wait = self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far,
                                            self.p.t_detuning_switch_margin)
        self.data.t_wait_to_far2.put_data(t_wait, idx)
        self.data.t_switch_far2.put_data(self.core.mu_to_seconds(now_mu() - t0), idx)

    @kernel
    def record_tweezer_pds(self, container):
        pd1, pd2 = self.tweezer.read_pds()
        delay(50.e-6)
        container.put_data(pd1, 0)
        container.put_data(pd2, 1)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        # 1. servo at the midpoint, no atoms (as lightshift_ramsey_apd_servo.py)
        self.core.break_realtime()
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, 1.e-3)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.imaging_lightshift_servo_hz)
        self.core.break_realtime()
        v_servo = self.imaging.dac_pid.v          # the set point the servo left (= data.imaging_servo_setpoint)
        self.data.imaging_servo_frac_err.put_data(frac_err)
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_t_integration.put_data(t_int)
        self.core.break_realtime()

        # 2. far detuning and set point, seconds before the reads
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        # 3. atoms (SLM after the servo, so its light is not the mask's first use)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
        delay(2.e-3)
        self.ramp_down_painting()                 # 45 ms
        delay(self.p.t_hold_plain)                # plain hold, total T_HOLD
        self.warmup_imaging()
        self.prep_raman()
        v_paint = self.tweezer.paint_amp_dac.v
        self.record_tweezer_pds(self.data.pd_tweezer_atoms)

        # 4. number read (all atoms in |1,-1>)
        self.far_reads(self.data.apd_far)

        # 5. back to the midpoint and the servo's set point
        self.switch_to_mid(v_servo, 0)

        # 6. the Raman pulse and the midpoint reads
        self.mid_reads(self.data.apd_mid)

        # 7. second far block (spin-weighted total)
        if self.p.far2_on:
            self.switch_to_far(0)
            self.far_reads(self.data.apd_far2)

        # 8. background: same reads, no atoms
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
        self.far_reads(self.data.apd_far_empty)
        self.switch_to_mid(v_servo, 1)
        self.mid_reads(self.data.apd_mid_empty)
        if self.p.far2_on:
            self.switch_to_far(1)
            self.far_reads(self.data.apd_far2_empty)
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
            aprint("[number+updown] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
