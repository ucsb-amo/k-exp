from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

STATES = np.array([0., 1., 2.])   # 0 up (no pulse), 1 down (pi), 2 mid (pi/2)
N_REP = 50              # shots per state (repeats written into the xvar values, N_repeats = 1)
T_HOLD = 0.300          # s after evaporation, painting ramp-off included
N_FAR = 20              # far-detuned number reads per read block (run 96824: 5 reads too noisy; 20 minimum, 40 allowed)
N_MID = 5               # midpoint reads after the state-preparation pulse
BG_TRAP_ON = 1          # 1: tweezer back on at the evaporation end point for the background reads; 0: off


class number_norm_histogram(EnvExperiment, Base):
    """Per-shot far-detuned number read F (20 reads), then a state-preparation Raman pulse
    (up / down / mid), then 5 midpoint spin reads, then the same reads with no atoms:
    histograms of the midpoint read for each prepared state, with and without
    normalisation by F (user request 2026-11-24).

    Per shot, in order (as number_updown_rabi.py):
      1. no atoms: detuning to the HF midpoint (1 ms wait), then the imaging servo at
         p.imaging_lightshift_servo_hz; its set point -> data.imaging_servo_setpoint, kept for 5.
      2. detuning to p.frequency_detuned_imaging_hf_far, PID set point p.amp_imaging_hf_far.
      3. SLM phase spot, prepare_hf_tweezers(), 2 ms, painting ramp-off (45 ms), plain hold
         to T_HOLD, warmup_imaging(), prep_raman().
      4. N_FAR = 20 reads of 5 us, 25 us start to start -> data.apd_far (all atoms in |1,-1>).
      5. set point back to the servo's value, step_detuning to the midpoint (calibrated settle
         + 25 us); the wait -> data.t_wait_to_mid[0].
      6. ONE Raman pulse of the shot's prepared state, 0.1 us, then N_MID = 5 midpoint reads,
         30.672 us start to start -> data.apd_mid (read 1 is the primary observable; reads 1..5
         are kept separately).
      7. tweezer off, t_atoms_gone, (BG_TRAP_ON) tweezer back on at the evaporation end point,
         then the same reads with no atoms: far (1 ms margin) -> data.apd_far_empty, midpoint
         with the same Raman pulse -> data.apd_mid_empty, one dark read -> data.apd_dark;
         tweezer off.  The second far block of number_updown_rabi is NOT taken.

    State preparation, in the pulse convention of number_and_contrast_per_shot.py (programmed
    length = fraction * t_raman_pi_pulse + t_raman_pulse_offset, the 127 ns turn-on, so the
    coherent area is fraction * pi):
      prep_state 0 (up):   no pulse (pulse(0.), as the t = 0 shots of number_updown_rabi)
      prep_state 1 (down): fraction 1   : t_raman_pi_pulse + t_raman_pulse_offset
      prep_state 2 (mid):  fraction 1/2 : t_raman_pi_pulse / 2 + t_raman_pulse_offset
    The programmed length of each shot -> data.t_raman_applied.

    xvar prep_state in {0, 1, 2}, 50 repeats each (written into the values, N_repeats = 1),
    shuffled: 150 shots + 3 warm-ups, ~4.6 s each, ~12 min.

    Analysis: C:/lab/skynet_log/outputs/2026-11-23_22-02_apd_total_n/number_norm.py e1 <run id>.

    End state: as number_updown_rabi.py: tweezer, imaging and Raman RF off in the kernel;
    cleanup_scan_kernel (after every shot and after an RTIOUnderflow) closes the Raman shutter,
    resets the coils, turns the 1064 and the imaging and Raman RF off. Any other exception:
    cleanup_abort_kernel (Base's safe state plus imaging and Raman RF off), then run()'s handler
    resets the coils and turns the tweezer, imaging, Raman RF and the Raman shutter off before
    re-raising.
    """
    # Audit notes (written offline; never run when this was written): hardware as number_updown_rabi.py
    # (imaging DDS + PID set point + beat ref DDS + feed-forward DAC; Raman DDS pair and shutter; tweezer
    # AWG / PID1 / PID2 / painting DAC with a short re-enable at the evaporation end point and no atoms;
    # coils as prepare_hf_tweezers; SLM phase spot; APD stage IN via cameras.apd; no camera frames).
    # Differences from number_updown_rabi.py: 20 far reads (not 5), the xvar is the prepared state (not
    # the pulse length), the second far block is gone.
    #  The background midpoint block keeps the Raman pulse of the same length, so the RF switching and any
    #  pickup into the integrator window are the same as with atoms and subtract with them.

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

        # state preparation: programmed pulse = fraction * t_pi + offset (0 for no pulse)
        self.p.t_raman_state_down = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        self.p.t_raman_state_mid = 0.5 * self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        self.p.t_raman_pi_pulse_at_start = float(self.p.t_raman_pi_pulse)

        # background: tweezer back on at the evaporation end point
        self.p.bg_trap_on = BG_TRAP_ON
        self.p.t_bg_pid1_ramp = 20.e-3                       # 0 -> PID1 evap-1 end (0.16 V)
        self.p.t_bg_pid2_ramp = 20.e-3                       # PID2 from the library's evap-2 start to its end
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3   # fixed, both settings

        # scan: the prepared state; repeats written into the values (N_repeats = 1)
        self.p.prep_state = 0.
        self.xvar('prep_state', np.repeat(STATES, N_REP))
        self.p.N_repeats = 1

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        # data
        self.data.apd_far = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid = self.data.add_data_container(self.p.N_mid)
        self.data.apd_far_empty = self.data.add_data_container(self.p.N_far)
        self.data.apd_mid_empty = self.data.add_data_container(self.p.N_mid)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.t_raman_applied = self.data.add_data_container(1)       # programmed pulse of the shot (s)
        # step_detuning waits (s): [0] atoms far -> midpoint, [1] background far -> midpoint
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_bg = self.data.add_data_container(1)      # background shot start -> far
        self.data.t_switch_total = self.data.add_data_container(2)        # set point change -> first Raman pulse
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
        print(f"[number-norm e1] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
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
    def record_tweezer_pds(self, container):
        pd1, pd2 = self.tweezer.read_pds()
        delay(50.e-6)
        container.put_data(pd1, 0)
        container.put_data(pd2, 1)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        # the prepared state's programmed pulse (0 = up, no pulse)
        t_prep = 0.
        if self.p.prep_state > 1.5:
            t_prep = self.p.t_raman_state_mid
        elif self.p.prep_state > 0.5:
            t_prep = self.p.t_raman_state_down
        self.data.t_raman_applied.put_data(t_prep)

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
        self.far_reads(self.data.apd_far_empty)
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
            aprint("[number-norm e1] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
